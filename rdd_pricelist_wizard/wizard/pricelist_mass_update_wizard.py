import json
import math

from odoo import api, fields, models, Command, _
from odoo.exceptions import UserError
from odoo.tools import float_round


class MassPriceUpdate(models.TransientModel):
    _name = 'rdd.pricelist.mass.update.wizard'
    _description = 'Actualizar tramos por lote'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    scope = fields.Selection([('products', 'Productos seleccionados'), ('category', 'Categoría'), ('brand', 'Marca')], default='products', required=True)
    product_ids = fields.Many2many('product.template', string='Productos')
    categ_id = fields.Many2one('product.category', string='Categoría (incluye subcategorías)')
    brand_id = fields.Many2one('rdd.product.brand', string='Marca')
    pricelist_ids = fields.Many2many('product.pricelist', string='Listas de efectivo', help='Vacío incluye todas las listas de los tramos seleccionados.')
    percent = fields.Float(string='Cambio (%)', required=True)
    rounding = fields.Selection([('cent', 'Centavos'), ('half', 'Múltiplos de $0.50'), ('unit', 'Enteros')], default='cent', required=True)
    line_ids = fields.One2many('rdd.pricelist.mass.update.line', 'wizard_id', readonly=True)
    state = fields.Selection([('draft', 'Borrador'), ('preview', 'Vista previa'), ('done', 'Aplicado')], default='draft', readonly=True)
    preview_signature = fields.Text(readonly=True)
    preview_tier_ids = fields.Json(readonly=True)

    def _signature(self):
        self.ensure_one()
        return json.dumps([self.company_id.id, self.scope, sorted(self.product_ids.ids), self.categ_id.id, self.brand_id.id, sorted(self.pricelist_ids.ids), self.percent, self.rounding])

    def _selected_tiers(self):
        self.ensure_one()
        if self.company_id not in self.env.companies:
            raise UserError(_('Active la compañía seleccionada antes de actualizar precios.'))
        if not math.isfinite(self.percent) or self.percent <= -100:
            raise UserError(_('El porcentaje debe ser finito y mayor que -100.'))
        domain = [('company_id', '=', self.company_id.id)]
        if self.scope == 'products':
            if not self.product_ids:
                raise UserError(_('Seleccione al menos un producto.'))
            domain += [('product_tmpl_id', 'in', self.product_ids.ids)]
        elif self.scope == 'category':
            if not self.categ_id:
                raise UserError(_('Seleccione una categoría.'))
            domain += [('product_tmpl_id.categ_id', 'child_of', self.categ_id.id)]
        elif self.scope == 'brand':
            if not self.brand_id:
                raise UserError(_('Seleccione una marca.'))
            domain += [('product_tmpl_id.rdd_brand_id', '=', self.brand_id.id)]
        if self.pricelist_ids:
            domain += [('pricelist_id', 'in', self.pricelist_ids.ids)]
        return self.env['rdd.product.price.tier'].search(domain, order='id')

    def _new_price(self, price):
        unit = {'cent': .01, 'half': .5, 'unit': 1}[self.rounding]
        return float_round(price * (1 + self.percent / 100), precision_rounding=unit)

    def action_preview(self):
        self.ensure_one()
        tiers = self._selected_tiers()
        if not tiers:
            raise UserError(_('No hay tramos para los filtros seleccionados.'))
        self.write({
            'line_ids': [Command.clear()] + [Command.create({'tier_id': t.id, 'old_price': t.current_price, 'new_price': self._new_price(t.current_price), 'tier_write_date': t.write_date, 'product_tmpl_id': t.product_tmpl_id.id, 'pricelist_id': t.pricelist_id.id, 'min_quantity': t.min_quantity, 'currency_id': t.currency_id.id}) for t in tiers],
            'preview_signature': self._signature(), 'preview_tier_ids': tiers.ids, 'state': 'preview',
        })
        return self._reopen()

    def action_apply(self):
        self.ensure_one()
        if self.state != 'preview' or self.preview_signature != self._signature() or not self.line_ids:
            raise UserError(_('Genere y revise una vista previa antes de aplicar.'))
        tiers = self._selected_tiers()
        if set(tiers.ids) != set(self.preview_tier_ids or []) or set(tiers.ids) != set(self.line_ids.tier_id.ids):
            raise UserError(_('Los tramos cambiaron. Genere otra vista previa.'))
        # Lock in a stable order and discard cached values before checking the
        # preview. This prevents overwriting a concurrent price edit.
        self.env.cr.execute('SELECT id FROM rdd_product_price_tier WHERE id IN %s ORDER BY id FOR UPDATE', [tuple(tiers.ids)])
        tiers.invalidate_recordset(['price', 'current_price', 'cost_price', 'write_date'])
        for line in self.line_ids:
            if (line.tier_id.current_price != line.old_price or line.tier_id.write_date != line.tier_write_date
                    or line.tier_id.product_tmpl_id != line.product_tmpl_id
                    or line.tier_id.pricelist_id != line.pricelist_id
                    or line.tier_id.min_quantity != line.min_quantity
                    or line.tier_id.currency_id != line.currency_id):
                raise UserError(_('Un precio cambió después de la vista previa. Vuelva a generarla.'))
            if line.new_price != self._new_price(line.old_price):
                raise UserError(_('La vista previa no coincide con el aumento solicitado. Vuelva a generarla.'))
        for line in self.line_ids:
            line.tier_id.write({'price': line.new_price})
        self.state = 'done'
        return self._reopen()

    def _reopen(self):
        return {'type': 'ir.actions.act_window', 'name': _('Actualizar tramos por lote'), 'res_model': self._name, 'res_id': self.id, 'view_mode': 'form', 'target': 'new'}


class MassPriceUpdateLine(models.TransientModel):
    _name = 'rdd.pricelist.mass.update.line'
    _description = 'Vista previa de actualización de tramo'

    wizard_id = fields.Many2one('rdd.pricelist.mass.update.wizard', required=True, ondelete='cascade')
    tier_id = fields.Many2one('rdd.product.price.tier', required=True, ondelete='cascade')
    product_tmpl_id = fields.Many2one('product.template', required=True)
    pricelist_id = fields.Many2one('product.pricelist', required=True)
    min_quantity = fields.Float(required=True, digits=(16, 3))
    currency_id = fields.Many2one('res.currency', required=True)
    old_price = fields.Float(digits=False, required=True)
    new_price = fields.Float(digits='Product Price', required=True)
    tier_write_date = fields.Datetime(required=True)

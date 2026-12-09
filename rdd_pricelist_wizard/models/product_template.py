# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
import math

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    pricelist_rule_count = fields.Integer(
        string='Listas de Precios',
        compute='_compute_pricelist_rule_count',
    )

    def _compute_pricelist_rule_count(self):
        for template in self:
            variant_ids = template.product_variant_ids.ids
            count = self.env['product.pricelist.item'].search_count([
                '|',
                ('product_tmpl_id', '=', template.id),
                ('product_id', 'in', variant_ids),
            ])
            template.pricelist_rule_count = count

    def action_open_pricelist_assign_wizard(self):
        self.ensure_one()
        return {
            'name': _('Asignar Precios: %s', self.name),
            'type': 'ir.actions.act_window',
            'res_model': 'rdd.pricelist.assign.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_product_tmpl_id': self.id,
            },
        }

    rdd_brand_id = fields.Many2one('rdd.product.brand', string='Marca', ondelete='restrict')
    price_tier_ids = fields.One2many('rdd.product.price.tier', 'product_tmpl_id', string='Tramos de precios', copy=True)
    tier_regular_pricelist_id = fields.Many2one(
        'product.pricelist', string='Lista Regular de referencia',
        default=lambda self: self.env['product.pricelist'].search([('name', '=', 'PILOTO - REGULAR SAN JUAN')], limit=1),
        help='Su tramo de cantidad 1 actualiza el precio de venta de la ficha.',
    )

    def _update_tier_list_price(self):
        for product in self:
            tier = product.price_tier_ids.filtered(lambda t: t.pricelist_id == product.tier_regular_pricelist_id and t.min_quantity == 1)
            if tier:
                currency = product.with_company(tier.company_id).currency_id
                price = tier.currency_id._convert(tier.current_price, currency, tier.company_id, fields.Date.context_today(product), round=False)
                if not math.isclose(product.list_price, price, rel_tol=0, abs_tol=1e-9):
                    product.list_price = price

    def _sync_price_tiers_to_pricelists(self):
        self.price_tier_ids._sync_rules()

    def action_sync_price_tiers(self):
        self._sync_price_tiers_to_pricelists()
        return True

    def action_import_price_tiers(self):
        from odoo.exceptions import UserError
        Item = self.env['product.pricelist.item']
        Tier = self.env['rdd.product.price.tier']
        # Import is explicit, preserving original rule IDs and full precision.
        lists = self.env['product.pricelist'].search([('name', 'in', [
            'PILOTO - REGULAR SAN JUAN', 'PILOTO - MAYOREO SAN JUAN', 'PILOTO - L1 PDVS SAN JUAN',
        ])])
        for product in self:
            rules = Item.search([
                ('product_tmpl_id', '=', product.id), ('pricelist_id', 'in', lists.ids),
                ('applied_on', '=', '1_product'), ('product_id', '=', False),
                ('compute_price', '=', 'fixed'), ('date_start', '=', False),
                ('date_end', '=', False), ('uom_id', '=', False),
            ])
            keys = [(r.pricelist_id.id, r.min_quantity) for r in rules]
            if len(keys) != len(set(keys)):
                raise UserError(_('Existen reglas duplicadas; la importación no puede decidir cuál conservar.'))
            for rule in rules.filtered(lambda r: not r.rdd_price_tier_id):
                Tier.create({
                    'product_tmpl_id': product.id, 'company_id': product.company_id.id or self.env.company.id,
                    'pricelist_id': rule.pricelist_id.id, 'min_quantity': rule.min_quantity, 'price': rule.fixed_price,
                })
        return True

    def action_open_mass_price_update(self):
        return {
            'type': 'ir.actions.act_window', 'name': _('Actualizar tramos por lote'),
            'res_model': 'rdd.pricelist.mass.update.wizard', 'view_mode': 'form', 'target': 'new',
            'context': dict(self.env.context, default_product_ids=[(6, 0, self.ids)], default_scope='products'),
        }

    def write(self, vals):
        result = super().write(vals)
        if 'tier_regular_pricelist_id' in vals:
            self._update_tier_list_price()
        return result

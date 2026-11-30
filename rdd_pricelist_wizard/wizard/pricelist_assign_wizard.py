# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)


class RddPricelistAssignWizard(models.TransientModel):
    _name = 'rdd.pricelist.assign.wizard'
    _description = 'Asistente de Asignación Rápida de Precios'

    product_tmpl_id = fields.Many2one(
        'product.template',
        string='Producto',
        required=True,
    )
    product_uom_id = fields.Many2one(
        'uom.uom',
        string='Unidad de Medida',
        compute='_compute_product_info',
        readonly=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Moneda',
        compute='_compute_product_info',
        readonly=True,
    )
    cost_price = fields.Float(
        string='Costo estándar / AVCO',
        compute='_compute_product_info',
        digits='Product Price',
        readonly=True,
    )
    current_sale_price = fields.Float(
        string='Precio Venta Actual',
        compute='_compute_product_info',
        digits='Product Price',
        readonly=True,
    )

    # Precios a configurar
    regular_price = fields.Float(
        string='Precio Regular / Menudeo ($)',
        digits='Product Price',
        required=True,
        help='Precio normal que aplicará en menudeo (1 unidad o 1 kg).',
    )
    regular_margin = fields.Float(
        string='Margen Regular (%)',
        compute='_compute_margins',
        readonly=True,
    )

    # Mayoreo
    apply_wholesale = fields.Boolean(
        string='¿Asignar Precio Mayoreo?',
        default=True,
        help='Habilita un precio preferencial por volumen.',
    )
    wholesale_price = fields.Float(
        string='Precio Mayoreo ($)',
        digits='Product Price',
    )
    wholesale_min_qty = fields.Float(
        string='Cant. Mínima Mayoreo',
        default=3.0,
        help='Cantidad mínima a partir de la cual aplica el precio de mayoreo.',
    )
    wholesale_margin = fields.Float(
        string='Margen Mayoreo (%)',
        compute='_compute_margins',
        readonly=True,
    )

    # Promoción / Día especial
    apply_promo = fields.Boolean(
        string='¿Asignar Precio Promoción (Miércoles)?',
        default=False,
        help='Habilita una excepción de precio para listas de promoción o días específicos.',
    )
    promo_price = fields.Float(
        string='Precio Promoción ($)',
        digits='Product Price',
    )
    promo_margin = fields.Float(
        string='Margen Promoción (%)',
        compute='_compute_margins',
        readonly=True,
    )
    promo_pricelist_ids = fields.Many2many(
        'product.pricelist',
        'rdd_wizard_promo_pl_rel',
        'wizard_id',
        'pricelist_id',
        string='Listas de Promoción',
        help='Listas especiales donde se registrará el precio de promoción.',
    )

    # Listas Base / Destino
    target_pricelist_ids = fields.Many2many(
        'product.pricelist',
        'rdd_wizard_base_pl_rel',
        'wizard_id',
        'pricelist_id',
        string='Listas Base / Destino',
        required=True,
        help='Listas principales donde se guardarán los precios regulares y de mayoreo.',
    )

    # Visualizador de reglas existentes
    existing_rules_html = fields.Html(
        string='Estado Actual en Listas',
        compute='_compute_existing_rules',
        sanitize=False,
    )

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        product_tmpl_id = res.get('product_tmpl_id')
        if not product_tmpl_id and self.env.context.get('default_product_tmpl_id'):
            product_tmpl_id = self.env.context.get('default_product_tmpl_id')
        elif not product_tmpl_id and self.env.context.get('active_id'):
            product_tmpl_id = self.env.context.get('active_id')

        if product_tmpl_id:
            tmpl = self.env['product.template'].browse(product_tmpl_id)
            res['product_tmpl_id'] = tmpl.id
            res['regular_price'] = tmpl.list_price or 0.0

            # Buscar listas base recomendadas (Base común, Regular, o multi-company principales)
            base_pls = self.env['product.pricelist'].search([
                '|',
                ('name', 'ilike', 'BASE COMUN'),
                ('name', 'ilike', 'PILOTO - BASE COMUN'),
            ])
            if not base_pls:
                base_pls = self.env['product.pricelist'].search([
                    ('name', 'in', ['PILOTO - BASE COMUN SAN JUAN', 'PILOTO - REGULAR SAN JUAN', 'L1 PDVS'])
                ])
            res['target_pricelist_ids'] = [(6, 0, base_pls.ids)]

            # Buscar listas de promocion (ej. mayoreo san juan o miercoles)
            promo_pls = self.env['product.pricelist'].search([
                ('name', 'ilike', 'PILOTO - MAYOREO SAN JUAN')
            ])
            if not promo_pls:
                promo_pls = self.env['product.pricelist'].search([
                    ('days_apply_m2m.day', 'in', ['miercoles'])
                ])
            res['promo_pricelist_ids'] = [(6, 0, promo_pls.filtered(lambda p: not getattr(p, 'is_special_td', False)).ids)]

        return res

    @api.depends('product_tmpl_id', 'product_tmpl_id.standard_price')
    @api.depends_context('company')
    def _compute_product_info(self):
        for rec in self:
            if rec.product_tmpl_id:
                rec.product_uom_id = rec.product_tmpl_id.uom_id
                rec.currency_id = rec.product_tmpl_id.currency_id
                cost = rec.product_tmpl_id.with_company(rec.product_tmpl_id.company_id or rec.env.company).standard_price
                rec.cost_price = cost
                rec.current_sale_price = rec.product_tmpl_id.list_price or 0.0
            else:
                rec.product_uom_id = False
                rec.currency_id = self.env.company.currency_id
                rec.cost_price = 0.0
                rec.current_sale_price = 0.0

    @api.depends('cost_price', 'regular_price', 'wholesale_price', 'promo_price')
    def _compute_margins(self):
        for rec in self:
            cost = rec.cost_price or 0.0
            rec.regular_margin = ((rec.regular_price - cost) / rec.regular_price * 100.0) if rec.regular_price > 0 else 0.0
            rec.wholesale_margin = ((rec.wholesale_price - cost) / rec.wholesale_price * 100.0) if rec.wholesale_price > 0 else 0.0
            rec.promo_margin = ((rec.promo_price - cost) / rec.promo_price * 100.0) if rec.promo_price > 0 else 0.0

    @api.depends('product_tmpl_id')
    def _compute_existing_rules(self):
        for rec in self:
            if not rec.product_tmpl_id:
                rec.existing_rules_html = '<p class="text-muted">Seleccione un producto para ver sus reglas.</p>'
                continue

            variant_ids = rec.product_tmpl_id.product_variant_ids.ids
            items = self.env['product.pricelist.item'].search([
                '|',
                ('product_tmpl_id', '=', rec.product_tmpl_id.id),
                ('product_id', 'in', variant_ids),
            ], order='pricelist_id, min_quantity asc')

            if not items:
                rec.existing_rules_html = """
                <div class="alert alert-warning p-2 mb-2" role="alert">
                    <i class="fa fa-exclamation-triangle"></i> 
                    <strong>Sin reglas registradas:</strong> Este producto aún no tiene precios configurados en ninguna lista de precios.
                </div>
                """
                continue

            rows = []
            for it in items:
                comp = it.compute_price
                if comp == 'fixed':
                    price_str = f"${it.fixed_price:,.2f}"
                elif comp == 'discount':
                    price_str = f"-{it.price_discount}% (Dto)"
                elif comp == 'markup':
                    price_str = f"+{abs(it.price_discount)}% (Margen)"
                else:
                    price_str = str(comp)

                pl_name = it.pricelist_id.name or 'Sin Nombre'
                uom_name = it.product_tmpl_id.uom_id.name or rec.product_uom_id.name or 'u'
                min_q = f"{it.min_quantity:g} {uom_name}"
                dates = ""
                if it.date_start or it.date_end:
                    d_from = str(it.date_start)[:10] if it.date_start else "Inicio"
                    d_to = str(it.date_end)[:10] if it.date_end else "Fin"
                    dates = f"<small class='text-muted'>({d_from} a {d_to})</small>"

                rows.append(f"""
                <tr>
                    <td><strong>{pl_name}</strong></td>
                    <td class="text-center">{min_q}</td>
                    <td class="text-end font-weight-bold text-primary">{price_str}</td>
                    <td class="text-center">{dates or '<span class="badge bg-success">Permanente</span>'}</td>
                </tr>
                """)

            table_html = f"""
            <div class="table-responsive" style="max-height: 200px; overflow-y: auto;">
                <table class="table table-sm table-striped table-bordered mb-0">
                    <thead class="table-light">
                        <tr>
                            <th>Lista de Precios</th>
                            <th class="text-center">Cant. Mínima</th>
                            <th class="text-end">Precio / Regla</th>
                            <th class="text-center">Vigencia</th>
                        </tr>
                    </thead>
                    <tbody>
                        {''.join(rows)}
                    </tbody>
                </table>
            </div>
            """
            rec.existing_rules_html = table_html

    def action_apply_prices(self):
        self.ensure_one()
        if not self.product_tmpl_id:
            raise UserError(_('Por favor seleccione un producto.'))
        if self.regular_price <= 0:
            raise UserError(_('El precio regular debe ser mayor a 0.'))

        Tier = self.env['rdd.product.price.tier']
        company = self.product_tmpl_id.company_id or self.env.company

        def upsert(pricelist, quantity, price):
            tier = Tier.search([('product_tmpl_id', '=', self.product_tmpl_id.id), ('pricelist_id', '=', pricelist.id), ('min_quantity', '=', quantity)])
            if tier:
                tier.write({'price': price})
            else:
                Tier.create({'product_tmpl_id': self.product_tmpl_id.id, 'company_id': company.id, 'pricelist_id': pricelist.id, 'min_quantity': quantity, 'price': price})

        for pl in self.target_pricelist_ids:
            upsert(pl, 1, self.regular_price)
            if self.apply_wholesale:
                if self.wholesale_price <= 0 or self.wholesale_min_qty <= 1:
                    raise UserError(_('Mayoreo requiere precio positivo y cantidad mayor que 1.'))
                upsert(pl, self.wholesale_min_qty, self.wholesale_price)
        if self.apply_promo:
            if self.promo_price <= 0:
                raise UserError(_('El precio de promoción debe ser positivo.'))
            for pl in self.promo_pricelist_ids:
                upsert(pl, 1, self.promo_price)
        self.product_tmpl_id.list_price = self.regular_price
        return {'type': 'ir.actions.act_window_close'}

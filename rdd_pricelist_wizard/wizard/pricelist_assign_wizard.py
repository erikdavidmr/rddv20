# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import UserError
import logging
import math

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
    is_bulk_product = fields.Boolean(
        string='Es producto a granel',
        compute='_compute_is_bulk_product',
    )
    regular_min_qty = fields.Float(
        string='Cantidad mínima',
        default=1.0,
        digits=(16, 3),
        required=True,
        help='Para granel usa 0.01 (10g+), 0.25 (¼ kg), 0.50 (½ kg) o 1.0 (1 kg).',
    )

    @api.depends('product_tmpl_id', 'product_tmpl_id.to_weight', 'product_tmpl_id.uom_id')
    def _compute_is_bulk_product(self):
        for rec in self:
            p = rec.product_tmpl_id
            rec.is_bulk_product = bool(p and (p.to_weight or (p.uom_id and (p.uom_id.name or '').strip().lower() == 'kg')))

    @api.onchange('product_tmpl_id')
    def _onchange_product_bulk_defaults(self):
        for rec in self:
            if rec.is_bulk_product:
                rec.regular_min_qty = 0.01
                rec.wholesale_min_qty = 0.50
            else:
                rec.regular_min_qty = 1.0
                if rec.wholesale_min_qty < 1.0:
                    rec.wholesale_min_qty = 3.0

    product_categ_id = fields.Many2one(
        'product.category',
        string='Categoría',
        related='product_tmpl_id.categ_id',
        readonly=True,
    )
    regular_card_price = fields.Float(
        string='Precio Tarjeta (+2%)',
        compute='_compute_card_prices',
        digits='Product Price',
        readonly=True,
    )
    wholesale_card_price = fields.Float(
        string='Mayoreo Tarjeta (+2%)',
        compute='_compute_card_prices',
        digits='Product Price',
        readonly=True,
    )
    promo_card_price = fields.Float(
        string='Promo Tarjeta (+2%)',
        compute='_compute_card_prices',
        digits='Product Price',
        readonly=True,
    )

    @api.depends('regular_price', 'wholesale_price', 'promo_price')
    def _compute_card_prices(self):
        for rec in self:
            rec.regular_card_price = round((rec.regular_price or 0.0) * 1.02, 2)
            rec.wholesale_card_price = round((rec.wholesale_price or 0.0) * 1.02, 2)
            rec.promo_card_price = round((rec.promo_price or 0.0) * 1.02, 2)

    current_sale_price = fields.Float(
        string='Precio Venta Actual',
        compute='_compute_product_info',
        digits='Product Price',
        readonly=True,
    )

    pricing_mode = fields.Selection([
        ('price', 'Capturar precio'), ('margin', 'Capturar margen (%)'),
    ], string='¿Cómo quieres calcular?', default='margin', required=True,
       help='Margen sobre venta: precio = costo / (1 - margen / 100). Escribe 20 para 20%.')

    # Precios a configurar
    regular_price = fields.Float(
        string='Precio Regular / Menudeo ($)',
        digits='Product Price',
        required=True,
        help='Precio normal que aplicará en menudeo (1 unidad o 1 kg).',
    )
    regular_margin = fields.Float(
        string='Margen Regular (%)',
        digits=(16, 2),
        help='Margen sobre venta: escribe 20 para 20%. No es incremento sobre costo.',
    )

    # Mayoreo
    apply_wholesale = fields.Boolean(
        string='Precio desde cierta cantidad',
        default=False,
        help='Agrega un tramo en las mismas listas base seleccionadas arriba. El precio se aplica a cada unidad desde esa cantidad; el margen usa la misma fórmula que el regular.',
    )
    wholesale_price = fields.Float(
        string='Precio por unidad desde esa cantidad ($)',
        digits='Product Price',
    )
    wholesale_min_qty = fields.Float(
        string='Desde esta cantidad',
        default=3.0,
        help='Cantidad mínima a partir de la cual aplica el precio de mayoreo.',
    )
    wholesale_margin = fields.Float(
        string='Margen sobre venta (%)',
        digits=(16, 2),
        help='Margen sobre venta: escribe 20 para 20%. No es incremento sobre costo.',
    )

    # Promoción / Día especial
    apply_promo = fields.Boolean(
        string='Precio especial en otra lista',
        default=False,
        help='Guarda otro precio en las listas que selecciones aquí. No programa fechas ni días; esos se configuran en la lista.',
    )
    promo_price = fields.Float(
        string='Precio especial por unidad ($)',
        digits='Product Price',
    )
    promo_margin = fields.Float(
        string='Margen sobre venta (%)',
        digits=(16, 2),
        help='Margen sobre venta: escribe 20 para 20%. No es incremento sobre costo.',
    )
    promo_pricelist_ids = fields.Many2many(
        'product.pricelist',
        'rdd_wizard_promo_pl_rel',
        'wizard_id',
        'pricelist_id',
        string='Listas para el precio especial',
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

    def _pricing_values(self, values):
        """Normalize UI and RPC values using O18 margin-on-sales semantics."""
        def value(name, default=False):
            return values.get(name, self[name] if self else default)

        mode = value('pricing_mode', 'price')
        product_id = value('product_tmpl_id')
        product = self.env['product.template'].browse(product_id.id if hasattr(product_id, 'id') else product_id)
        cost = product.with_company(product.company_id or self.env.company).standard_price if product else 0
        result = {}
        for prefix, enabled in [('regular', True), ('wholesale', value('apply_wholesale')),
                                ('promo', value('apply_promo'))]:
            if not enabled:
                continue
            price = value(prefix + '_price', 0) or 0
            margin = value(prefix + '_margin', 0) or 0
            if not math.isfinite(price) or not math.isfinite(margin):
                raise UserError(_('El precio y el margen deben ser números finitos.'))
            if mode == 'margin':
                if not math.isfinite(cost) or cost <= 0:
                    raise UserError(_('Para calcular por margen, configura primero un costo estándar mayor que cero en la compañía actual.'))
                if margin >= 100:
                    raise UserError(_('El margen sobre venta debe ser menor que 100%. Escribe 20 para 20%.'))
                result[prefix + '_price'] = cost / (1 - margin / 100)
            else:
                result[prefix + '_margin'] = (price - cost) / price * 100 if price > 0 else 0
        return result

    @api.model_create_multi
    def create(self, vals_list):
        normalized = []
        for vals in vals_list:
            vals = dict(vals)
            for name in ('product_tmpl_id', 'pricing_mode'):
                if name not in vals and 'default_' + name in self.env.context:
                    vals[name] = self.env.context['default_' + name]
            vals.update(self.browse()._pricing_values(vals))
            normalized.append(vals)
        return super().create(normalized)

    def write(self, vals):
        for rec in self:
            normalized = dict(vals)
            normalized.update(rec._pricing_values(normalized))
            super(RddPricelistAssignWizard, rec).write(normalized)
        return True

    @api.onchange('pricing_mode', 'product_tmpl_id', 'regular_price', 'regular_margin',
                  'wholesale_price', 'wholesale_margin', 'promo_price', 'promo_margin',
                  'apply_wholesale', 'apply_promo')
    def _onchange_pricing(self):
        for rec in self:
            vals = {name: rec[name] for name in (
                'pricing_mode', 'regular_price', 'regular_margin', 'wholesale_price',
                'wholesale_margin', 'promo_price', 'promo_margin', 'apply_wholesale', 'apply_promo')}
            vals['product_tmpl_id'] = rec.product_tmpl_id.id
            rec.update(rec._pricing_values(vals))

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
                    price_str = (f"{it.markup_rdd:.2f}% margen sobre venta (costo actual)" if it.rdd_price_tier_id else f"+{abs(it.price_discount):.2f}% sobre la base")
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
        self.write({})  # Server-side validation, independent of onchange.
        if not self.target_pricelist_ids:
            raise UserError(_('Selecciona al menos una lista base de destino.'))
        if self.apply_promo and not self.promo_pricelist_ids:
            raise UserError(_('Selecciona las listas donde aplicarás la promoción.'))
        if self.regular_price <= 0:
            raise UserError(_('El precio regular debe ser mayor a 0.'))
        if self.regular_min_qty <= 0:
            raise UserError(_('La cantidad mínima debe ser mayor a 0.'))

        Tier = self.env['rdd.product.price.tier']
        company = self.product_tmpl_id.company_id or self.env.company

        def upsert(pricelist, quantity, price, margin):
            tier = Tier.search([('product_tmpl_id', '=', self.product_tmpl_id.id), ('pricelist_id', '=', pricelist.id), ('min_quantity', '=', quantity)])
            values = {'price': price}
            if self.pricing_mode == 'margin':
                values.update({'margin_basis': margin, 'cost_based': True})
            if tier:
                tier.write(values)
            else:
                Tier.create(dict(values, product_tmpl_id=self.product_tmpl_id.id, company_id=company.id, pricelist_id=pricelist.id, min_quantity=quantity))

        for pl in self.target_pricelist_ids:
            upsert(pl, self.regular_min_qty, self.regular_price, self.regular_margin)
            if self.apply_wholesale:
                if self.wholesale_price <= 0 or self.wholesale_min_qty <= self.regular_min_qty:
                    raise UserError(_('El tramo de volumen requiere precio positivo y una cantidad mayor a la cantidad mínima regular.'))
                upsert(pl, self.wholesale_min_qty, self.wholesale_price, self.wholesale_margin)
        if self.apply_promo:
            if self.promo_price <= 0:
                raise UserError(_('El precio de promoción debe ser positivo.'))
            for pl in self.promo_pricelist_ids:
                upsert(pl, self.regular_min_qty, self.promo_price, self.promo_margin)
        self.product_tmpl_id.list_price = self.regular_price
        return {'type': 'ir.actions.act_window_close'}

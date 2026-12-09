import math

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class ProductBrand(models.Model):
    _name = 'rdd.product.brand'
    _description = 'Marca de producto RDD'
    _order = 'name'

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    _name_unique = models.Constraint('UNIQUE(name)', 'La marca ya existe.')


class ProductPriceTier(models.Model):
    _name = 'rdd.product.price.tier'
    _description = 'Tramo de precio de producto'
    _order = 'pricelist_id, min_quantity, id'

    product_tmpl_id = fields.Many2one('product.template', required=True, ondelete='cascade', index=True)
    pricelist_id = fields.Many2one('product.pricelist', required=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    min_quantity = fields.Float(string='Cantidad mínima', default=1, required=True, digits=(16, 3))
    price = fields.Float(string='Precio unitario', required=True, digits=False)
    cost_based = fields.Boolean(string='Calculado sobre costo', readonly=True, copy=True)
    margin_basis = fields.Float(string='Margen conservado (%)', digits=False, readonly=True, copy=True)
    current_price = fields.Float(string='Precio actual por unidad', compute='_compute_current_price',
                                 inverse='_inverse_current_price', readonly=False, digits=False)
    currency_id = fields.Many2one(related='pricelist_id.currency_id')
    cost_price = fields.Float(string='Costo estándar / AVCO', compute='_compute_margin', digits=False)
    margin = fields.Float(string='Margen (%)', compute='_compute_margin', digits=(16, 2))
    rule_ids = fields.One2many('product.pricelist.item', 'rdd_price_tier_id', copy=False)

    _product_list_qty_unique = models.Constraint(
        'UNIQUE(product_tmpl_id, pricelist_id, min_quantity)',
        'Ya existe un tramo para esa cantidad y lista en el producto.',
    )

    @api.depends('price', 'cost_based', 'margin_basis', 'company_id', 'pricelist_id.currency_id', 'product_tmpl_id.standard_price')
    @api.depends_context('company')
    def _compute_margin(self):
        for tier in self:
            product = tier.product_tmpl_id.with_company(tier.company_id)
            cost = product.standard_price
            if tier.currency_id and tier.company_id.currency_id != tier.currency_id:
                cost = tier.company_id.currency_id._convert(cost, tier.currency_id, tier.company_id, fields.Date.context_today(tier), round=False)
            tier.cost_price = cost
            tier.margin = tier.margin_basis if tier.cost_based else ((tier.price - cost) / tier.price * 100 if tier.price > 0 else 0)

    @api.depends('price', 'cost_based', 'margin_basis', 'cost_price')
    def _compute_current_price(self):
        for tier in self:
            tier.current_price = tier.cost_price / (1 - tier.margin_basis / 100) if tier.cost_based else tier.price

    def _inverse_current_price(self):
        for tier in self:
            tier.write({'price': tier.current_price})

    @api.constrains('product_tmpl_id', 'company_id', 'pricelist_id', 'min_quantity', 'price', 'cost_based', 'margin_basis')
    def _check_tier(self):
        for tier in self:
            if tier.cost_based and (not math.isfinite(tier.margin_basis) or tier.margin_basis >= 100):
                raise ValidationError(_('El margen debe ser finito y menor que 100%.'))
            if not math.isfinite(tier.price) or tier.price < 0 or not math.isfinite(tier.min_quantity) or tier.min_quantity < 0:
                raise ValidationError(_('Precio y cantidad deben ser números finitos mayores o iguales a cero.'))
            product_company = tier.product_tmpl_id.company_id
            if product_company and product_company != tier.company_id:
                raise ValidationError(_('El tramo debe pertenecer a la compañía del producto.'))
            if tier.pricelist_id.company_id and tier.pricelist_id.company_id not in tier.company_id.parent_ids:
                raise ValidationError(_('La lista no pertenece a la compañía del tramo.'))
            if getattr(tier.pricelist_id, 'is_special_td', False):
                raise ValidationError(_('Capture tramos en las listas de efectivo; tarjeta hereda automáticamente.'))

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [dict(v) for v in vals_list]
        for vals in vals_list:
            if 'current_price' in vals:
                vals['price'] = vals.pop('current_price')
        records = super().create(vals_list)
        for record in records:
            record._sync_rules(reprice=not record.cost_based)
        return records

    def write(self, vals):
        vals = dict(vals)
        if 'current_price' in vals:
            vals['price'] = vals.pop('current_price')
        old_products = self.product_tmpl_id
        result = super().write(vals)
        self._sync_rules(reprice=bool({'price', 'company_id', 'product_tmpl_id', 'pricelist_id'} & vals.keys()) and 'margin_basis' not in vals)
        (old_products | self.product_tmpl_id)._update_tier_list_price()
        return result

    def unlink(self):
        # Only rules explicitly owned by these tiers may be removed.
        products = self.product_tmpl_id
        self.rule_ids.unlink()
        result = super().unlink()
        products._update_tier_list_price()
        return result

    def _sync_rules(self, reprice=False):
        Item = self.env['product.pricelist.item']
        for tier in self:
            rule = tier.rule_ids
            if not rule:
                # Adopt one unambiguous, permanent product rule for this exact
                # tuple. Dated, variant, UoM and other quantity rules are untouched.
                candidates = Item.search([
                    ('product_tmpl_id', '=', tier.product_tmpl_id.id),
                    ('pricelist_id', '=', tier.pricelist_id.id),
                    ('min_quantity', '=', tier.min_quantity),
                    ('applied_on', '=', '1_product'), ('product_id', '=', False),
                    ('date_start', '=', False), ('date_end', '=', False),
                    ('uom_id', '=', False), ('rdd_price_tier_id', '=', False),
                ])
                if len(candidates) > 1:
                    raise UserError(_('Hay reglas duplicadas para el mismo producto, lista y cantidad; revíselas antes de sincronizar.'))
                rule = candidates
            if rule:
                conflicts = Item.search([
                    ('id', 'not in', rule.ids), ('product_tmpl_id', '=', tier.product_tmpl_id.id),
                    ('pricelist_id', '=', tier.pricelist_id.id), ('min_quantity', '=', tier.min_quantity),
                    ('applied_on', '=', '1_product'), ('product_id', '=', False),
                    ('date_start', '=', False), ('date_end', '=', False), ('uom_id', '=', False),
                ])
                if conflicts:
                    raise UserError(_('El destino ya contiene otra regla para esa cantidad. No se sobrescribirá.'))
            if reprice or not tier.cost_based:
                cost = tier.cost_price
                if not math.isfinite(cost) or cost <= 0 or tier.price <= 0:
                    raise UserError(_('Para calcular por margen, el tramo necesita costo y precio mayores que cero.'))
                margin = (1 - cost / tier.price) * 100
                if not math.isfinite(margin) or margin >= 100:
                    raise UserError(_('El margen debe ser finito y menor que 100%.'))
                super(ProductPriceTier, tier).write({'margin_basis': margin, 'cost_based': True})
            vals = {
                'rdd_price_tier_id': tier.id, 'product_tmpl_id': tier.product_tmpl_id.id,
                'pricelist_id': tier.pricelist_id.id, 'min_quantity': tier.min_quantity,
                'applied_on': '1_product', 'product_id': False, 'compute_price': 'markup',
                'base': 'standard_price', 'base_pricelist_id': False, 'markup_rdd': tier.margin_basis,
                'price_round': 0, 'price_surcharge': 0, 'price_min_margin': 0, 'price_max_margin': 0,
                'fixed_price': 0, 'date_start': False, 'date_end': False, 'uom_id': False,
            }
            if rule:
                changed = {k: v for k, v in vals.items() if (rule[k].id if rule._fields[k].type == 'many2one' else rule[k]) != v}
                if changed:
                    rule.write(changed)
            else:
                Item.create(vals)
        self.product_tmpl_id._update_tier_list_price()


class PricelistItem(models.Model):
    _inherit = 'product.pricelist.item'

    # Keep full formula precision: rounding the equivalent markup to two
    # decimals changes historical pilot prices and can introduce cents.
    price_discount = fields.Float(digits=False)
    price_markup = fields.Float(digits=False)

    def _compute_base_price(self, product, quantity, uom, date=None, currency=None, **kwargs):
        if self.rdd_price_tier_id and self.base == 'standard_price':
            # The legacy RDD product._price_compute substitutes PUC for cost.
            # Owned tiers explicitly use the actual cost in their own company.
            company = self.rdd_price_tier_id.company_id
            cost = product.sudo().with_company(company).standard_price
            if uom:
                cost = product.uom_id._compute_price(cost, uom)
            target = currency or self.currency_id
            return company.currency_id._convert(cost, target, company,
                date or fields.Date.context_today(self), round=False)
        return super()._compute_base_price(product, quantity, uom, date=date, currency=currency, **kwargs)

    # Price tiers must retain gram thresholds even if the global Product Unit
    # display precision is configured to two decimals.
    min_quantity = fields.Float(digits=(16, 3))
    rdd_price_tier_id = fields.Many2one('rdd.product.price.tier', ondelete='cascade', copy=False, index=True)
    _tier_unique = models.Constraint('UNIQUE(rdd_price_tier_id)', 'Un tramo solo puede generar una regla.')

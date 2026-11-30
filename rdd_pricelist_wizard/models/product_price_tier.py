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
    currency_id = fields.Many2one(related='pricelist_id.currency_id')
    cost_price = fields.Float(string='Costo estándar / AVCO', compute='_compute_margin', digits='Product Price')
    margin = fields.Float(string='Margen (%)', compute='_compute_margin', digits=(16, 2))
    rule_ids = fields.One2many('product.pricelist.item', 'rdd_price_tier_id', copy=False)

    _product_list_qty_unique = models.Constraint(
        'UNIQUE(product_tmpl_id, pricelist_id, min_quantity)',
        'Ya existe un tramo para esa cantidad y lista en el producto.',
    )

    @api.depends('price', 'company_id', 'pricelist_id.currency_id', 'product_tmpl_id.standard_price')
    @api.depends_context('company')
    def _compute_margin(self):
        for tier in self:
            product = tier.product_tmpl_id.with_company(tier.company_id)
            cost = product.standard_price
            if tier.currency_id and tier.company_id.currency_id != tier.currency_id:
                cost = tier.company_id.currency_id._convert(cost, tier.currency_id, tier.company_id, fields.Date.context_today(tier), round=False)
            tier.cost_price = cost
            tier.margin = (tier.price - cost) / tier.price * 100 if tier.price > 0 else 0

    @api.constrains('product_tmpl_id', 'company_id', 'pricelist_id', 'min_quantity', 'price')
    def _check_tier(self):
        for tier in self:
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
        records = super().create(vals_list)
        records._sync_rules()
        return records

    def write(self, vals):
        old_products = self.product_tmpl_id
        result = super().write(vals)
        self._sync_rules()
        (old_products | self.product_tmpl_id)._update_tier_list_price()
        return result

    def unlink(self):
        # Only rules explicitly owned by these tiers may be removed.
        products = self.product_tmpl_id
        self.rule_ids.unlink()
        result = super().unlink()
        products._update_tier_list_price()
        return result

    def _sync_rules(self):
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
            vals = {
                'rdd_price_tier_id': tier.id, 'product_tmpl_id': tier.product_tmpl_id.id,
                'pricelist_id': tier.pricelist_id.id, 'min_quantity': tier.min_quantity,
                'applied_on': '1_product', 'product_id': False, 'compute_price': 'fixed',
                'fixed_price': tier.price, 'date_start': False, 'date_end': False, 'uom_id': False,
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

    # Price tiers must retain gram thresholds even if the global Product Unit
    # display precision is configured to two decimals.
    min_quantity = fields.Float(digits=(16, 3))
    rdd_price_tier_id = fields.Many2one('rdd.product.price.tier', ondelete='cascade', copy=False, index=True)
    _tier_unique = models.Constraint('UNIQUE(rdd_price_tier_id)', 'Un tramo solo puede generar una regla.')

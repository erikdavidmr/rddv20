import json
import math

from odoo import api, fields, models, Command, _
from odoo.exceptions import UserError
from odoo.tools import float_round


class MassPriceUpdate(models.TransientModel):
    _name = "rdd.pricelist.mass.update.wizard"
    _description = "Actualización Masiva de Precios y Márgenes"

    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    target_mode = fields.Selection([
        ("category", "Reglas por Categoría (Recomendado)"),
        ("tiers", "Excepciones por Producto (Tramos)"),
    ], string="¿Qué deseas actualizar?", default="category", required=True)

    categ_ids = fields.Many2many("product.category", string="Categorías (incluye subcategorías)")
    cat_adjust_mode = fields.Selection([
        ("delta", "Sumar / Restar puntos de margen (ej. +2 o -1.5)"),
        ("set", "Fijar margen exacto (%)"),
    ], string="Tipo de ajuste", default="delta", required=True)
    margin_value = fields.Float(string="Valor de margen (%)", default=0.0)
    cat_line_ids = fields.One2many("rdd.pricelist.mass.update.cat.line", "wizard_id", readonly=True)

    scope = fields.Selection([
        ("products", "Productos seleccionados"),
        ("category", "Categoría"),
        ("brand", "Marca"),
    ], string="Alcance", default="products", required=True)
    product_ids = fields.Many2many("product.template", string="Productos")
    categ_id = fields.Many2one("product.category", string="Categoría (incluye subcategorías)")
    brand_id = fields.Many2one("rdd.product.brand", string="Marca")
    percent = fields.Float(string="Cambio en precio (%)", default=0.0)
    rounding = fields.Selection([
        ("cent", "Centavos ($0.01)"),
        ("half", "Múltiplos de $0.50"),
        ("unit", "Pesos enteros ($1.00)"),
    ], string="Redondeo", default="cent", required=True)
    line_ids = fields.One2many("rdd.pricelist.mass.update.line", "wizard_id", readonly=True)

    pricelist_ids = fields.Many2many(
        "product.pricelist",
        string="Listas base de efectivo",
        domain="[('is_special_td', '=', False), ('use_time_schedule', '=', False)]",
        help="Vacío aplica a todas las listas base de efectivo (las 2.0 heredan automáticamente).",
    )
    state = fields.Selection([
        ("draft", "1. Configurar"),
        ("preview", "2. Vista previa"),
        ("done", "3. Aplicado"),
    ], default="draft", readonly=True)
    preview_signature = fields.Text(readonly=True)
    preview_tier_ids = fields.Json(readonly=True)
    preview_count = fields.Integer(compute="_compute_preview_count")

    @api.depends("target_mode", "line_ids", "cat_line_ids")
    def _compute_preview_count(self):
        for w in self:
            w.preview_count = len(w.cat_line_ids) if w.target_mode == "category" else len(w.line_ids)

    def _signature(self):
        self.ensure_one()
        return json.dumps([
            self.company_id.id, self.target_mode, sorted(self.categ_ids.ids),
            self.cat_adjust_mode, self.margin_value, self.scope,
            sorted(self.product_ids.ids), self.categ_id.id, self.brand_id.id,
            sorted(self.pricelist_ids.ids), self.percent, self.rounding,
        ])

    def _selected_category_items(self):
        self.ensure_one()
        if not math.isfinite(self.margin_value):
            raise UserError(_("El valor de margen debe ser un número válido."))
        cat_ids = list(self.categ_ids.ids)
        if not cat_ids and self.categ_id:
            cat_ids = [self.categ_id.id]
        if not cat_ids:
            raise UserError(_("Selecciona al menos una categoría."))
        domain = [
            ("applied_on", "=", "2_product_category"),
            ("compute_price", "=", "markup"),
            ("base", "=", "standard_price"),
            ("categ_id", "child_of", cat_ids),
            ("pricelist_id.is_special_td", "=", False),
            ("pricelist_id.use_time_schedule", "=", False),
        ]
        if self.pricelist_ids:
            domain += [("pricelist_id", "in", self.pricelist_ids.ids)]
        return self.env["product.pricelist.item"].search(domain, order="pricelist_id, categ_id, min_quantity")

    def _new_margin(self, old_margin):
        val = self.margin_value if self.cat_adjust_mode == "set" else (old_margin + self.margin_value)
        val = round(val, 2)
        if val >= 99.0 or val < 0:
            raise UserError(_("El nuevo margen (%.2f%%) debe estar entre 0%% y 98.99%%.") % val)
        return val

    def _selected_tiers(self):
        self.ensure_one()
        if self.company_id not in self.env.companies:
            raise UserError(_("Active la compañía seleccionada antes de actualizar precios."))
        if not math.isfinite(self.percent) or self.percent <= -100:
            raise UserError(_("El porcentaje debe ser finito y mayor que -100."))
        domain = [("company_id", "=", self.company_id.id)]
        if self.scope == "products":
            if not self.product_ids:
                raise UserError(_("Seleccione al menos un producto."))
            domain += [("product_tmpl_id", "in", self.product_ids.ids)]
        elif self.scope == "category":
            if not self.categ_id:
                raise UserError(_("Seleccione una categoría."))
            domain += [("product_tmpl_id.categ_id", "child_of", self.categ_id.id)]
        elif self.scope == "brand":
            if not self.brand_id:
                raise UserError(_("Seleccione una marca."))
            domain += [("product_tmpl_id.rdd_brand_id", "=", self.brand_id.id)]
        if self.pricelist_ids:
            domain += [("pricelist_id", "in", self.pricelist_ids.ids)]
        return self.env["rdd.product.price.tier"].search(domain, order="id")

    def _new_price(self, price):
        unit = {"cent": 0.01, "half": 0.5, "unit": 1.0}[self.rounding]
        return float_round(price * (1 + self.percent / 100.0), precision_rounding=unit)

    def action_preview(self):
        self.ensure_one()
        if self.target_mode == "category":
            items = self._selected_category_items()
            if not items:
                raise UserError(_("No se encontraron reglas de categoría para los filtros seleccionados."))
            cat_lines = [Command.clear()] + [
                Command.create({
                    "item_id": it.id,
                    "categ_id": it.categ_id.id,
                    "pricelist_id": it.pricelist_id.id,
                    "min_quantity": it.min_quantity,
                    "old_margin": it.markup_rdd,
                    "new_margin": self._new_margin(it.markup_rdd),
                })
                for it in items
            ]
            self.write({
                "cat_line_ids": cat_lines,
                "line_ids": [Command.clear()],
                "preview_signature": self._signature(),
                "preview_tier_ids": items.ids,
                "state": "preview",
            })
        else:
            tiers = self._selected_tiers()
            if not tiers:
                raise UserError(_("No hay excepciones/tramos de producto para los filtros seleccionados."))
            self.write({
                "line_ids": [Command.clear()] + [
                    Command.create({
                        "tier_id": t.id,
                        "old_price": t.current_price,
                        "new_price": self._new_price(t.current_price),
                        "tier_write_date": t.write_date,
                        "product_tmpl_id": t.product_tmpl_id.id,
                        "pricelist_id": t.pricelist_id.id,
                        "min_quantity": t.min_quantity,
                        "currency_id": t.currency_id.id,
                    })
                    for t in tiers
                ],
                "cat_line_ids": [Command.clear()],
                "preview_signature": self._signature(),
                "preview_tier_ids": tiers.ids,
                "state": "preview",
            })
        return self._reopen()

    def action_back_to_draft(self):
        self.ensure_one()
        self.write({"state": "draft"})
        return self._reopen()

    def action_apply(self):
        self.ensure_one()
        if self.state != "preview" or self.preview_signature != self._signature():
            raise UserError(_("Genere y revise una vista previa antes de aplicar."))

        if self.target_mode == "category":
            if not self.cat_line_ids:
                raise UserError(_("No hay reglas de categoría en la vista previa."))
            for line in self.cat_line_ids:
                line.item_id.write({"markup_rdd": line.new_margin})
            self.state = "done"
            return self._reopen()

        if not self.line_ids:
            raise UserError(_("No hay tramos en la vista previa."))
        tiers = self._selected_tiers()
        if set(tiers.ids) != set(self.preview_tier_ids or []) or set(tiers.ids) != set(self.line_ids.tier_id.ids):
            raise UserError(_("Los tramos cambiaron. Genere otra vista previa."))
        self.env.cr.execute("SELECT id FROM rdd_product_price_tier WHERE id IN %s ORDER BY id FOR UPDATE", [tuple(tiers.ids)])
        tiers.invalidate_recordset(["price", "current_price", "cost_price", "write_date"])
        for line in self.line_ids:
            if (line.tier_id.current_price != line.old_price or line.tier_id.write_date != line.tier_write_date
                    or line.tier_id.product_tmpl_id != line.product_tmpl_id
                    or line.tier_id.pricelist_id != line.pricelist_id
                    or line.tier_id.min_quantity != line.min_quantity
                    or line.tier_id.currency_id != line.currency_id):
                raise UserError(_("Un precio cambió después de la vista previa. Vuelva a generarla."))
            if line.new_price != self._new_price(line.old_price):
                raise UserError(_("La vista previa no coincide con el aumento solicitado. Vuelva a generarla."))
        for line in self.line_ids:
            line.tier_id.write({"price": line.new_price})
        self.state = "done"
        return self._reopen()

    def _reopen(self):
        return {
            "type": "ir.actions.act_window",
            "name": _("Actualización Masiva de Precios y Márgenes"),
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }


class MassPriceUpdateCategoryLine(models.TransientModel):
    _name = "rdd.pricelist.mass.update.cat.line"
    _description = "Vista previa de actualización de regla de categoría"

    wizard_id = fields.Many2one("rdd.pricelist.mass.update.wizard", required=True, ondelete="cascade")
    item_id = fields.Many2one("product.pricelist.item", required=True, ondelete="cascade")
    categ_id = fields.Many2one("product.category", string="Categoría", required=True)
    pricelist_id = fields.Many2one("product.pricelist", string="Lista", required=True)
    min_quantity = fields.Float(string="Cant. mín.", required=True, digits=(16, 3))
    old_margin = fields.Float(string="Margen actual (%)", digits=(16, 2), required=True)
    new_margin = fields.Float(string="Margen nuevo (%)", digits=(16, 2), required=True)


class MassPriceUpdateLine(models.TransientModel):
    _name = "rdd.pricelist.mass.update.line"
    _description = "Vista previa de actualización de tramo"

    wizard_id = fields.Many2one("rdd.pricelist.mass.update.wizard", required=True, ondelete="cascade")
    tier_id = fields.Many2one("rdd.product.price.tier", required=True, ondelete="cascade")
    product_tmpl_id = fields.Many2one("product.template", required=True)
    pricelist_id = fields.Many2one("product.pricelist", required=True)
    min_quantity = fields.Float(required=True, digits=(16, 3))
    currency_id = fields.Many2one("res.currency", required=True)
    old_price = fields.Float(digits=False, required=True)
    new_price = fields.Float(digits="Product Price", required=True)
    tier_write_date = fields.Datetime(required=True)

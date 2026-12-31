# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import UserError
from markupsafe import Markup, escape
import math


class ProductTemplate(models.Model):
    _inherit = "product.template"

    pricelist_rule_count = fields.Integer(
        string="Excepciones en Listas",
        compute="_compute_pricelist_rule_count",
    )

    rdd_brand_id = fields.Many2one("rdd.product.brand", string="Marca", ondelete="restrict")
    price_tier_ids = fields.One2many("rdd.product.price.tier", "product_tmpl_id", string="Excepciones de precio", copy=True)
    tier_regular_pricelist_id = fields.Many2one(
        "product.pricelist",
        string="Lista Regular de referencia",
        default=lambda self: (
            self.env["product.pricelist"].search([("name", "=", "L3"), ("is_special_td", "=", False)], limit=1)
            or self.env["product.pricelist"].search([("is_special_td", "=", False), ("use_time_schedule", "=", False)], limit=1)
        ),
        help="Su tramo de cantidad 1 actualiza el precio de venta de la ficha.",
    )
    effective_prices_html = fields.Html(
        string="Precios vigentes en listas",
        compute="_compute_effective_prices_html",
        sanitize=False,
    )

    def _compute_pricelist_rule_count(self):
        Item = self.env["product.pricelist.item"]
        for template in self:
            variant_ids = template.product_variant_ids.ids
            count = Item.search_count([
                "|",
                ("product_tmpl_id", "=", template.id),
                ("product_id", "in", variant_ids),
            ])
            template.pricelist_rule_count = count

    @api.depends("categ_id", "standard_price", "list_price", "price_tier_ids", "price_tier_ids.price", "price_tier_ids.margin_basis")
    @api.depends_context("company")
    def _compute_effective_prices_html(self):
        Pricelist = self.env["product.pricelist"]
        Item = self.env["product.pricelist.item"]
        main_names = ["L2", "L2 MAYOREO", "L3", "L3 MAYOREO", "L3 ITZ", "L3 ITZ MAYOREO", "L3 40", "L6 PARQUE", "L6 JURIQUILLA", "L1 PDVS"]
        pls = Pricelist.search([("name", "in", main_names), ("is_special_td", "=", False)], order="id")
        if not pls:
            pls = Pricelist.search([("is_special_td", "=", False), ("use_time_schedule", "=", False)], limit=10, order="id")

        for tmpl in self:
            variant = tmpl.product_variant_id
            if not variant or not pls:
                tmpl.effective_prices_html = Markup("<div class='text-muted'>Guarda el producto para consultar sus precios vigentes.</div>")
                continue
            cost = variant.standard_price
            uom_label = escape(tmpl.uom_id.name or "u")
            is_bulk = bool(tmpl.to_weight or (tmpl.uom_id and (tmpl.uom_id.name or "").strip().lower() == "kg"))
            cat_label = escape(tmpl.categ_id.complete_name or tmpl.categ_id.name or "Sin categoría")

            if is_bulk:
                rows = []
                for pl in pls:
                    p01 = pl._get_product_price(variant, 0.01)
                    p25 = pl._get_product_price(variant, 0.25)
                    p50 = pl._get_product_price(variant, 0.50)
                    p100 = pl._get_product_price(variant, 1.0)
                    has_exc = Item.search_count([
                        ("pricelist_id", "=", pl.id),
                        ("applied_on", "=", "1_product"),
                        ("product_tmpl_id", "=", tmpl.id),
                    ]) > 0
                    badge = (
                        "<span class='badge rounded-pill text-bg-primary'>Excepción</span>"
                        if has_exc
                        else "<span class='badge rounded-pill text-bg-success'>Categoría</span>"
                    )
                    rows.append(
                        f"<tr>"
                        f"<td><strong>{escape(pl.name)}</strong></td>"
                        f"<td class='text-center'>{badge}</td>"
                        f"<td class='text-end'>${p01:,.2f} <small class='text-primary'>(${p01*1.02:,.2f})</small></td>"
                        f"<td class='text-end'>${p25:,.2f} <small class='text-primary'>(${p25*1.02:,.2f})</small></td>"
                        f"<td class='text-end'>${p50:,.2f} <small class='text-primary'>(${p50*1.02:,.2f})</small></td>"
                        f"<td class='text-end fw-semibold'>${p100:,.2f} <small class='text-primary'>(${p100*1.02:,.2f})</small></td>"
                        f"</tr>"
                    )
                tmpl.effective_prices_html = Markup(
                    f"<div class='border rounded p-2 bg-light mb-3'>"
                    f"<div class='d-flex justify-content-between align-items-center mb-2'>"
                    f"<span><strong>⚖️ Granel (precios por kg · Efectivo <span class='text-primary'>(Tarjeta +2%)</span>)</strong> · Categoría: <span class='text-primary'>{cat_label}</span></span>"
                    f"<span class='text-muted small'>Costo AVCO: <strong>${cost:,.2f}</strong> / {uom_label}</span>"
                    f"</div>"
                    f"<div class='table-responsive' style='max-height: 260px; overflow-y: auto;'>"
                    f"<table class='table table-sm table-hover mb-0 bg-white'>"
                    f"<thead class='table-light'><tr>"
                    f"<th>Lista</th><th class='text-center'>Origen</th>"
                    f"<th class='text-end'>10g+ (0.01)</th><th class='text-end'>¼ kg (0.25)</th>"
                    f"<th class='text-end'>½ kg (0.50)</th><th class='text-end'>1 kg+ (1.0)</th>"
                    f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div></div>"
                )
            else:
                rows = []
                for pl in pls:
                    price_cash = pl._get_product_price(variant, 1.0)
                    price_card = price_cash * 1.02
                    has_exc = Item.search_count([
                        ("pricelist_id", "=", pl.id),
                        ("applied_on", "=", "1_product"),
                        ("product_tmpl_id", "=", tmpl.id),
                    ]) > 0
                    badge = (
                        "<span class='badge rounded-pill text-bg-primary'>Excepción</span>"
                        if has_exc
                        else "<span class='badge rounded-pill text-bg-success'>Categoría</span>"
                    )
                    margin_pct = ((price_cash - cost) / price_cash * 100.0) if (price_cash > 0 and cost > 0) else 0.0
                    rows.append(
                        f"<tr>"
                        f"<td><strong>{escape(pl.name)}</strong></td>"
                        f"<td class='text-center'>{badge}</td>"
                        f"<td class='text-end text-muted'>{margin_pct:.1f}%</td>"
                        f"<td class='text-end fw-semibold'>${price_cash:,.2f}</td>"
                        f"<td class='text-end fw-semibold text-primary'>${price_card:,.2f}</td>"
                        f"</tr>"
                    )
                tmpl.effective_prices_html = Markup(
                    f"<div class='border rounded p-2 bg-light mb-3'>"
                    f"<div class='d-flex justify-content-between align-items-center mb-2'>"
                    f"<span><strong>Precios vigentes hoy</strong> · Categoría: <span class='text-primary'>{cat_label}</span></span>"
                    f"<span class='text-muted small'>Costo AVCO: <strong>${cost:,.2f}</strong> / {uom_label}</span>"
                    f"</div>"
                    f"<div class='table-responsive' style='max-height: 240px; overflow-y: auto;'>"
                    f"<table class='table table-sm table-hover mb-0 bg-white'>"
                    f"<thead class='table-light'><tr>"
                    f"<th>Lista</th><th class='text-center'>Origen</th>"
                    f"<th class='text-end'>Margen</th><th class='text-end'>Efectivo</th>"
                    f"<th class='text-end'>Tarjeta (+2%)</th>"
                    f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div></div>"
                )

    def action_open_pricelist_assign_wizard(self):
        self.ensure_one()
        return {
            "name": _("Excepción de Precio: %s", self.name),
            "type": "ir.actions.act_window",
            "res_model": "rdd.pricelist.assign.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_product_tmpl_id": self.id,
            },
        }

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

    def action_import_price_tiers(self):
        Tier = self.env["rdd.product.price.tier"]
        Item = self.env["product.pricelist.item"]
        for product in self:
            company = product.company_id or self.env.company
            rules = Item.search([
                ("product_tmpl_id", "=", product.id),
                ("applied_on", "=", "1_product"),
                ("product_id", "=", False),
                ("date_start", "=", False),
                ("date_end", "=", False),
                ("uom_id", "=", False),
                ("pricelist_id.is_special_td", "=", False),
            ])
            by_key = {}
            for r in rules:
                by_key.setdefault((r.pricelist_id.id, r.min_quantity), []).append(r)
            for (pl_id, qty), group in by_key.items():
                if len(group) > 1:
                    raise UserError(_("Hay reglas duplicadas para la misma lista y cantidad; revíselas antes de importar."))
                rule = group[0]
                if rule.rdd_price_tier_id:
                    continue
                pl = rule.pricelist_id
                price = pl._get_product_price(product.product_variant_id, qty or 1.0)
                vals = {
                    "product_tmpl_id": product.id,
                    "company_id": company.id,
                    "pricelist_id": pl_id,
                    "min_quantity": qty,
                    "price": price,
                }
                if rule.compute_price == "markup" and rule.base == "standard_price" and rule.markup_rdd:
                    vals.update({"cost_based": True, "margin_basis": rule.markup_rdd})
                tier = Tier.create(vals)
                rule.write({"rdd_price_tier_id": tier.id})

    def action_open_mass_price_update(self):
        return {
            "name": _("Actualización Masiva de Precios y Márgenes"),
            "type": "ir.actions.act_window",
            "res_model": "rdd.pricelist.mass.update.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_target_mode": "category",
                "default_categ_ids": [(6, 0, [self.categ_id.id])] if len(self) == 1 and self.categ_id else [],
                "default_product_ids": [(6, 0, self.ids)],
            },
        }

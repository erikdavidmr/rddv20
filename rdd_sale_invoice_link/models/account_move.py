from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AccountMove(models.Model):
    _inherit = "account.move"

    rdd_sale_order_ids = fields.Many2many(
        "sale.order",
        "rdd_account_move_sale_order_rel",
        "move_id",
        "sale_order_id",
        string="Órdenes de venta relacionadas",
        domain="[('company_id', '=', company_id), ('state', '!=', 'cancel')]",
        help="Vincula manualmente esta factura con una o más órdenes de venta cuando no se creó desde el pedido.",
    )
    rdd_all_sale_order_ids = fields.Many2many(
        "sale.order",
        compute="_compute_rdd_all_sale_order_ids",
        string="Todas las órdenes de venta",
    )

    @api.depends("rdd_sale_order_ids", "invoice_line_ids.sale_line_ids.order_id")
    def _compute_rdd_all_sale_order_ids(self):
        for move in self:
            move.rdd_all_sale_order_ids = move.rdd_sale_order_ids | move.invoice_line_ids.sale_line_ids.order_id

    def action_post(self):
        for move in self:
            if move.move_type == "out_invoice" and move.journal_id.rdd_require_sale_order:
                linked_orders = move.rdd_sale_order_ids | move.invoice_line_ids.sale_line_ids.order_id
                if not linked_orders:
                    raise UserError(
                        _(
                            "El diario %(journal)s exige relacionar la factura %(move)s con una orden de venta antes de publicarla.",
                            journal=move.journal_id.display_name,
                            move=move.name or _("en borrador"),
                        )
                    )
        return super().action_post()

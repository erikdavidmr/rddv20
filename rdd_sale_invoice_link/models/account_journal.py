from odoo import fields, models


class AccountJournal(models.Model):
    _inherit = "account.journal"

    rdd_require_sale_order = fields.Boolean(
        string="Exigir orden de venta en facturas",
        help="Impide publicar facturas de cliente en este diario si no están relacionadas con al menos una orden de venta.",
    )

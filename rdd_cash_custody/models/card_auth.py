from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    rdd_require_auth_code = fields.Boolean(
        string="Exigir número de autorización",
        help="Solicita el número de autorización o movimiento bancario en el PDV antes de validar el pago.",
    )

    def _load_pos_data_fields(self, config):
        return [*super()._load_pos_data_fields(config), "rdd_require_auth_code"]


class PosPayment(models.Model):
    _inherit = "pos.payment"

    @api.constrains("transaction_id", "payment_method_id", "amount")
    def _check_rdd_require_auth_code(self):
        for payment in self:
            if (
                payment.amount > 0
                and payment.payment_method_id.rdd_require_auth_code
                and not (payment.transaction_id or "").strip()
            ):
                raise ValidationError(
                    _("El método de pago %s requiere capturar el número de autorización bancaria.", payment.payment_method_id.name)
                )

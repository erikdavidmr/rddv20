from math import isfinite

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import format_amount


_CLOSE_TOKEN = object()
_CLOSE_FIELDS = {
    "rdd_close_snapshot", "rdd_close_requested_by_id", "rdd_close_approved_by_id", "rdd_close_approved_at",
}


class PosConfig(models.Model):
    _inherit = "pos.config"

    rdd_cash_close_control = fields.Boolean(
        string="Arqueo de cierre con autorización",
        help="Exige el desglose de efectivo y una autorización previa si hay diferencias de efectivo o banco.",
    )
    rdd_default_courier_id = fields.Many2one(
        "res.users",
        string="Mensajero predeterminado",
        help="Se propone automáticamente al preparar la entrega de efectivo de esta caja.",
    )
    rdd_branch_manager_id = fields.Many2one(
        "res.users",
        string="Responsable de sucursal",
        help="Recibe notificación automática cuando se registra un faltante o sobrante en esta caja.",
    )
    rdd_incident_notify_user_ids = fields.Many2many(
        "res.users",
        "rdd_pos_config_incident_notify_rel",
        "config_id",
        "user_id",
        string="Notificar incidencias a",
        help="Usuarios adicionales (por ejemplo RH o Tesorería) notificados al generarse una incidencia.",
    )

    @api.constrains("rdd_cash_close_control", "cash_control", "payment_method_ids")
    def _check_rdd_cash_close_control(self):
        for config in self:
            if config.rdd_cash_close_control and not (config.cash_control and config._get_cash_payment_method()):
                raise ValidationError(_("Activa el control de efectivo y asigna un método de pago en efectivo."))

    def _load_pos_data_fields(self, config):
        return [*super()._load_pos_data_fields(config), "rdd_cash_close_control"]


class PosSession(models.Model):
    _inherit = "pos.session"

    rdd_close_snapshot = fields.Json(readonly=True, copy=False)
    rdd_close_requested_by_id = fields.Many2one("res.users", string="Arqueo registrado por", readonly=True, copy=False)
    rdd_close_approved_by_id = fields.Many2one("res.users", string="Diferencia autorizada por", readonly=True, copy=False)
    rdd_close_approved_at = fields.Datetime(string="Fecha de autorización", readonly=True, copy=False)
    rdd_close_summary = fields.Text(string="Desglose del arqueo", compute="_compute_rdd_close_summary")
    rdd_close_pending = fields.Boolean(compute="_compute_rdd_close_summary")

    @api.depends("rdd_close_snapshot", "rdd_close_approved_by_id", "state")
    def _compute_rdd_close_summary(self):
        for session in self:
            snapshot = session.rdd_close_snapshot or {}
            session.rdd_close_pending = (
                session.state == "opened" and bool(snapshot.get("has_difference")) and not session.rdd_close_approved_by_id
            )
            session.rdd_close_summary = session._rdd_close_summary_text(snapshot) if snapshot else False

    def _rdd_close_summary_text(self, snapshot):
        def money(amount):
            return format_amount(self.env, amount, self.currency_id)

        rows = [
            _("%(method)s · teórico %(expected)s · contado %(counted)s · diferencia %(difference)s",
              method=row["name"], expected=money(row["expected"]), counted=money(row["counted"]),
              difference=money(row["counted"] - row["expected"]))
            for row in snapshot["payments"]
        ]
        rows.extend(_("Denominación %(value)s × %(qty)s = %(total)s", value=money(row["value"]),
                      qty=row["quantity"], total=money(row["subtotal"])) for row in snapshot["denominations"])
        rows.extend(_("Retiro %(reference)s · %(amount)s", reference=row["name"], amount=money(row["amount"]))
                    for row in snapshot["withdrawals"])
        if snapshot["reason"]:
            rows.append(_("Motivo: %s", snapshot["reason"]))
        return "\n".join(rows)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if _CLOSE_FIELDS.intersection(vals):
                raise AccessError(_("Registra el arqueo desde el cierre del punto de venta."))
            if vals.get("state") == "closed" and self.env["pos.config"].browse(
                vals.get("config_id") or self.env.context.get("default_config_id")
            ).rdd_cash_close_control:
                raise AccessError(_("Utiliza el proceso de cierre con arqueo."))
        if _CLOSE_FIELDS.intersection(key[8:] for key in self.env.context if key.startswith("default_")):
            raise AccessError(_("Registra el arqueo desde el cierre del punto de venta."))
        if self.env.context.get("default_state") == "closed":
            raise AccessError(_("Utiliza el proceso de cierre con arqueo."))
        return super().create(vals_list)

    def write(self, vals):
        if self.env.context.get("_rdd_cash_close_token") is not _CLOSE_TOKEN:
            if _CLOSE_FIELDS.intersection(vals):
                raise AccessError(_("Utiliza las acciones de registro y autorización del arqueo."))
            if vals.get("state") == "closed" and self.config_id.filtered("rdd_cash_close_control"):
                raise AccessError(_("Utiliza el proceso de cierre con arqueo."))
        return super().write(vals)

    @api.model
    def _rdd_close_number(self, value):
        if type(value) not in (int, float) or abs(value) > 10**12 or not isfinite(value):
            raise ValidationError(_("Comprueba los importes del arqueo."))
        return value

    def _rdd_close_snapshot(self, payment_counts, denomination_counts, reason):
        self.ensure_one()
        if not isinstance(payment_counts, dict) or not isinstance(denomination_counts, dict):
            raise ValidationError(_("Captura los importes y el desglose del arqueo."))
        if not isinstance(reason, str) or len(reason) > 2000:
            raise ValidationError(_("El motivo del arqueo debe tener hasta 2,000 caracteres."))
        control = self.sudo().get_closing_control_data()
        cash = control["default_cash_details"]
        if not cash:
            raise UserError(_("Esta caja necesita un método de pago en efectivo."))

        denominations = []
        Bill = self.env["pos.bill"].sudo()
        bills = Bill.search(Bill._load_pos_data_domain({"pos.config": self.config_id}))
        allowed = {bill.value for bill in bills}
        seen = set()
        for raw_value, quantity in denomination_counts.items():
            try:
                value = float(raw_value)
            except (ValueError, TypeError, OverflowError):
                raise ValidationError(_("Hay una denominación inválida en el arqueo.")) from None
            if value not in allowed or value in seen or type(quantity) is not int or not 0 <= quantity <= 10**7:
                raise ValidationError(_("Usa denominaciones de la caja y cantidades enteras no negativas."))
            seen.add(value)
            if quantity:
                denominations.append({"value": value, "quantity": quantity, "subtotal": value * quantity})
        denominations.sort(key=lambda row: row["value"], reverse=True)

        currency = self.currency_id
        counts = {str(key): value for key, value in payment_counts.items()}
        payments = []
        for method in [cash, *control["non_cash_payment_methods"]]:
            is_cash = method is cash
            compare = is_cash or method["type"] == "bank"
            key = str(method["id"])
            if compare and key not in counts:
                raise ValidationError(_("Captura el importe de %s.", method["name"]))
            expected = method["amount"]
            counted = currency.round(self._rdd_close_number(counts[key])) if compare else expected
            payments.append({"id": method["id"], "name": method["name"], "expected": expected,
                             "counted": counted, "controlled": compare})
        cash_counted = payments[0]["counted"]
        if cash_counted < 0 or currency.compare_amounts(
            sum(row["subtotal"] for row in denominations), cash_counted
        ):
            raise ValidationError(_("El desglose de billetes y monedas debe sumar el efectivo contado."))

        withdrawals = [
            {"id": move["id"], "name": move["name"], "amount": -move["amount"],
             "date": fields.Datetime.to_string(move["date"]), "cashier": move["cashier_name"]}
            for move in cash["moves"] if move["amount"] < 0
        ]
        has_difference = any(row["controlled"] and currency.compare_amounts(row["expected"], row["counted"])
                             for row in payments)
        reason = reason.strip()
        if has_difference and not reason:
            raise ValidationError(_("Escribe el motivo de la diferencia en las notas del cierre."))
        return {"denominations": denominations, "withdrawals": withdrawals, "payments": payments,
                "reason": reason, "has_difference": has_difference}

    def rdd_register_cash_close(self, payment_counts, denomination_counts, reason=""):
        self.ensure_one()
        self.check_access("write")
        if not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise AccessError(_("Se requiere acceso al punto de venta para registrar el arqueo."))
        self.lock_for_update()
        if self.state != "opened" or not self.config_id.rdd_cash_close_control:
            raise UserError(_("Registra el arqueo en una sesión abierta con control de cierre."))
        snapshot = self._rdd_close_snapshot(payment_counts, denomination_counts, reason)
        if snapshot != self.rdd_close_snapshot:
            self.with_context(_rdd_cash_close_token=_CLOSE_TOKEN).write({
                "rdd_close_snapshot": snapshot, "rdd_close_requested_by_id": self.env.uid,
                "rdd_close_approved_by_id": False, "rdd_close_approved_at": False,
            })
        return {"pending": snapshot["has_difference"] and not self.rdd_close_approved_by_id}

    def _rdd_snapshot_from_saved_counts(self, payment_counts=None):
        snapshot = self.rdd_close_snapshot
        if not snapshot:
            raise UserError(_("Primero registra el arqueo desde el punto de venta."))
        if payment_counts is None:
            payment_counts = {row["id"]: row["counted"] for row in snapshot["payments"]}
        denominations = {row["value"]: row["quantity"] for row in snapshot["denominations"]}
        return self._rdd_close_snapshot(payment_counts, denominations, snapshot["reason"])

    def action_rdd_approve_cash_close(self):
        self.ensure_one()
        self.check_access("read")
        if not self.env.user.has_group("rdd_cash_custody.group_cash_reviewer"):
            raise AccessError(_("Solo Tesorería puede autorizar la diferencia del arqueo."))
        self.lock_for_update()
        if not self.rdd_close_pending or not self.config_id.rdd_cash_close_control:
            raise UserError(_("Este arqueo no tiene una diferencia pendiente de autorización."))
        if self.rdd_close_requested_by_id == self.env.user:
            raise AccessError(_("Pide a otra persona de Tesorería que autorice el cierre."))
        if self._rdd_snapshot_from_saved_counts() != self.rdd_close_snapshot:
            raise UserError(_("El corte cambió. Registra de nuevo el arqueo en el punto de venta."))
        self.sudo().with_context(_rdd_cash_close_token=_CLOSE_TOKEN).write({
            "rdd_close_approved_by_id": self.env.uid, "rdd_close_approved_at": fields.Datetime.now(),
        })

    def close_session_from_ui(self, payment_method_closing=None):
        self.ensure_one()
        if self.config_id.rdd_cash_close_control and self.state != "closed":
            self.check_access("write")
            self.lock_for_update()
            if self._rdd_snapshot_from_saved_counts(payment_method_closing or {}) != self.rdd_close_snapshot:
                raise UserError(_("El corte cambió. Registra de nuevo el arqueo en el punto de venta."))
            if self.rdd_close_pending:
                raise UserError(_("Tesorería debe autorizar la diferencia antes de cerrar la caja."))
            return super(PosSession, self.with_context(_rdd_cash_close_token=_CLOSE_TOKEN)).close_session_from_ui(
                payment_method_closing or {}
            )
        return super().close_session_from_ui(payment_method_closing or {})

    def action_rdd_print_cash_close(self):
        self.ensure_one()
        self.check_access("read")
        if self.state != "closed" or not self.rdd_close_snapshot:
            raise UserError(_("El formato está disponible al cerrar una caja con arqueo registrado."))
        return self.env.ref("rdd_cash_custody.action_report_cash_close").report_action(self)

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_amount


INCIDENT_STATES = [
    ("reported", "Reportada"), ("review", "En revisión"),
    ("recovery", "Pendiente de reposición"), ("resolved", "Resuelta"),
]


class CashIncident(models.Model):
    _name = "rdd.cash.incident"
    _description = "Faltante o sobrante por aclarar"
    _inherit = ["mail.thread"]

    envelope_id = fields.Many2one("rdd.cash.envelope", required=True, ondelete="restrict")
    company_id = fields.Many2one(related="envelope_id.company_id", store=True, string="Sucursal")
    currency_id = fields.Many2one(related="envelope_id.currency_id")
    cashier_id = fields.Many2one(related="envelope_id.cashier_id", store=True, string="Cajero")
    closing_date = fields.Datetime(related="envelope_id.session_id.stop_at", store=True, string="Fecha de cierre")
    kind = fields.Selection([
        ("closing", "Arqueo (efectivo)"),
        ("envelope", "Contenido del sobre"),
        ("payment_method", "Arqueo (tarjeta / transferencia)"),
    ], required=True)
    payment_method_name = fields.Char(string="Forma de pago", default="", required=True)
    difference = fields.Monetary(required=True, help="Positivo para faltante. Negativo para sobrante.")
    amount = fields.Monetary(compute="_compute_amounts")
    balance = fields.Monetary(compute="_compute_amounts")
    reported_by_id = fields.Many2one("res.users", readonly=True)
    reviewer_id = fields.Many2one("res.users", tracking=True)
    resolution_note = fields.Text(tracking=True)
    resolution_move_id = fields.Many2one("account.move", check_company=True)
    resolution_evidence = fields.Binary(attachment=False)
    resolved_by_id = fields.Many2one("res.users", readonly=True)
    cash_received = fields.Boolean(string="Dinero recibido", readonly=True, copy=False, tracking=True)
    cash_received_amount = fields.Monetary(string="Importe recibido", tracking=True)
    cash_received_date = fields.Date(string="Fecha de recepción", tracking=True)
    cash_received_from = fields.Char(
        string="Entregado por",
        tracking=True,
        help="Persona que entrega el dinero del faltante (cajero, encargada, RH, etc.).",
    )
    cash_received_by_id = fields.Many2one("res.users", string="Recibido por", readonly=True, tracking=True)
    cash_received_note = fields.Text(string="Nota de recepción", tracking=True)
    cash_received_evidence = fields.Binary(string="Comprobante de recepción", attachment=False)
    recovery_ids = fields.One2many("rdd.cash.recovery", "incident_id")
    recovered_amount = fields.Monetary(compute="_compute_state", store=True)
    recovery_revision = fields.Integer(default=0, copy=False)
    workflow_state = fields.Selection(INCIDENT_STATES, required=True, default="reported")
    state = fields.Selection(INCIDENT_STATES, compute="_compute_state", store=True, tracking=True, index=True)
    _kind_once = models.Constraint("unique(envelope_id, kind, payment_method_name)", "Ya existe la incidencia de este origen.")

    _review_fields = frozenset({"reviewer_id", "resolution_note", "resolution_move_id", "resolution_evidence"})
    _cash_receipt_fields = frozenset({
        "cash_received_amount", "cash_received_date", "cash_received_from",
        "cash_received_note", "cash_received_evidence",
    })

    @api.depends("workflow_state", "difference", "currency_id", "recovery_ids.amount", "recovery_ids.bank_confirmed",
                 "cash_received", "cash_received_amount")
    def _compute_state(self):
        for incident in self:
            incident.recovered_amount = sum(incident.recovery_ids.filtered("bank_confirmed").mapped("amount"))
            total_covered = incident.recovered_amount + (incident.cash_received_amount if incident.cash_received else 0.0)
            complete = (
                incident.workflow_state == "recovery"
                and incident.difference > 0
                and incident.currency_id.compare_amounts(total_covered, incident.difference) >= 0
            )
            incident.state = "resolved" if complete else incident.workflow_state

    @api.depends("difference", "state", "recovered_amount", "cash_received", "cash_received_amount", "currency_id")
    def _compute_amounts(self):
        for incident in self:
            incident.amount = abs(incident.difference)
            total_covered = incident.recovered_amount + (incident.cash_received_amount if incident.cash_received else 0.0)
            incident.balance = (0 if incident.state == "resolved" else max(0.0, incident.currency_id.round(
                incident.amount - total_covered
            )))

    def _notify_created(self):
        for incident in self.sudo():
            envelope = incident.envelope_id
            config = envelope.session_id.config_id
            users = (envelope.cashier_id | config.rdd_branch_manager_id | config.rdd_incident_notify_user_ids)
            partners = users.mapped("partner_id").filtered("active")
            if not partners:
                continue
            kind_label = dict(self._fields["kind"].selection).get(incident.kind, incident.kind)
            if incident.payment_method_name:
                kind_label = "%s · %s" % (kind_label, incident.payment_method_name)
            amount_str = format_amount(self.env, abs(incident.difference), incident.currency_id)
            label = _("Faltante") if incident.difference > 0 else _("Sobrante")
            body = _(
                "%(label)s registrado en %(branch)s (%(session)s): %(amount)s · Origen: %(kind)s.",
                label=label,
                branch=incident.company_id.name,
                session=envelope.session_id.name,
                amount=amount_str,
                kind=kind_label,
            )
            incident.message_post(
                body=body,
                partner_ids=partners.ids,
                subtype_xmlid="mail.mt_comment",
            )

    def action_new_recovery(self):
        self.ensure_one()
        self._check_reviewer()
        self.env["rdd.cash.recovery"]._check_accountant()
        if self.kind != "envelope" or self.difference <= 0 or self.state not in ("review", "recovery"):
            raise UserError(_("Selecciona un faltante de sobre en revisión."))
        return {"type": "ir.actions.act_window", "name": _("Registrar reposición bancaria"),
                "res_model": "rdd.cash.recovery", "view_mode": "form", "target": "current",
                "context": {"default_incident_id": self.id}}

    def _start_recovery(self):
        self.ensure_one()
        super().write({"workflow_state": "recovery", "recovery_revision": self.recovery_revision + 1})

    def _lock_incidents(self):
        if self:
            self.env.cr.execute("SELECT id FROM rdd_cash_incident WHERE id IN %s ORDER BY id FOR UPDATE",
                                [tuple(self.ids)])
            self.invalidate_recordset()

    def _check_reviewer(self):
        self.check_access("write")
        if not self.env.user.has_group("rdd_cash_custody.group_cash_reviewer"):
            raise AccessError(_("La revisión requiere permisos de Tesorería."))
        self._lock_incidents()

    def _check_cash_receiver(self):
        self.check_access("write")
        is_reviewer = self.env.user.has_group("rdd_cash_custody.group_cash_reviewer")
        if not is_reviewer and any(item.envelope_id.courier_id != self.env.user for item in self):
            raise AccessError(_("Solo Tesorería o el mensajero asignado puede registrar la recepción de dinero."))
        self._lock_incidents()

    def write(self, vals):
        is_reviewer = self.env.user.has_group("rdd_cash_custody.group_cash_reviewer")
        if set(vals) <= self._cash_receipt_fields:
            self._check_cash_receiver()
            if any(item.state == "resolved" or item.cash_received for item in self):
                raise UserError(_("La recepción de dinero ya fue registrada o la incidencia está resuelta."))
            return super().write(vals)
        if not is_reviewer:
            raise AccessError(_("La revisión requiere permisos de Tesorería."))
        self._check_reviewer()
        allowed = self._review_fields | self._cash_receipt_fields
        if set(vals) - allowed or any(item.state == "resolved" for item in self):
            raise UserError(_("La evidencia de una incidencia resuelta queda bloqueada."))
        if set(vals) & self._cash_receipt_fields and any(item.cash_received for item in self):
            raise UserError(_("La recepción de dinero ya fue confirmada."))
        return super().write(vals)

    def action_register_cash_received(self):
        self.ensure_one()
        self._check_cash_receiver()
        if self.state == "resolved" or self.cash_received:
            raise UserError(_("Esta incidencia ya tiene el dinero recibido o está resuelta."))
        if self.difference <= 0:
            raise UserError(_("El registro de dinero recibido aplica solo a faltantes."))
        amount = self.currency_id.round(self.cash_received_amount or 0.0)
        if amount <= 0 or not self.cash_received_date or not (self.cash_received_from or "").strip():
            raise UserError(_("Captura el importe recibido, la fecha de recepción y quién entrega el dinero."))
        if self.currency_id.compare_amounts(amount, self.balance) > 0:
            raise UserError(_("El importe recibido excede el saldo pendiente por aclarar."))
        covered = self.currency_id.compare_amounts(self.recovered_amount + amount, self.difference) >= 0
        vals = {
            "cash_received": True,
            "cash_received_amount": amount,
            "cash_received_by_id": self.env.uid,
        }
        if covered:
            vals.update({"workflow_state": "resolved", "resolved_by_id": self.env.uid})
        elif self.workflow_state == "reported":
            vals["workflow_state"] = "recovery"
        super().write(vals)
        amount_str = format_amount(self.env, amount, self.currency_id)
        self.sudo().message_post(
            body=_(
                "Dinero recibido: %(amount)s el %(date)s · Entregado por: %(giver)s · Recibido por: %(receiver)s.",
                amount=amount_str,
                date=self.cash_received_date,
                giver=self.cash_received_from.strip(),
                receiver=self.env.user.name,
            ),
            subtype_xmlid="mail.mt_note",
        )

    def action_review(self):
        self.ensure_one()
        self._check_reviewer()
        if self.state != "reported":
            raise UserError(_("La incidencia debe estar reportada."))
        super().write({"workflow_state": "review", "reviewer_id": self.env.uid})

    def action_resolve(self):
        self.ensure_one()
        self._check_reviewer()
        if self.state != "review" or not self.resolution_note or not self.resolution_evidence:
            raise UserError(_("Documenta la decisión y adjunta su evidencia antes de resolver."))
        move = self.resolution_move_id
        if move and (move.state != "posted" or move.company_id.root_id != self.company_id.root_id):
            raise UserError(_("Selecciona una póliza publicada de la misma entidad."))
        super().write({"workflow_state": "resolved", "resolved_by_id": self.env.uid})

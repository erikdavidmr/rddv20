from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


INCIDENT_STATES = [
    ("reported", "Reportada"), ("review", "En revisión"),
    ("recovery", "Pendiente de reposición"), ("resolved", "Resuelta"),
]


class CashIncident(models.Model):
    _name = "rdd.cash.incident"
    _description = "Faltante o sobrante por aclarar"
    _inherit = ["mail.thread"]

    envelope_id = fields.Many2one("rdd.cash.envelope", required=True, ondelete="restrict")
    company_id = fields.Many2one(related="envelope_id.company_id", store=True)
    currency_id = fields.Many2one(related="envelope_id.currency_id")
    kind = fields.Selection([("closing", "Arqueo"), ("envelope", "Contenido del sobre")], required=True)
    difference = fields.Monetary(required=True, help="Positivo para faltante. Negativo para sobrante.")
    amount = fields.Monetary(compute="_compute_amounts")
    balance = fields.Monetary(compute="_compute_amounts")
    reported_by_id = fields.Many2one("res.users", readonly=True)
    reviewer_id = fields.Many2one("res.users", tracking=True)
    resolution_note = fields.Text(tracking=True)
    resolution_move_id = fields.Many2one("account.move", check_company=True)
    resolution_evidence = fields.Binary(attachment=False)
    resolved_by_id = fields.Many2one("res.users", readonly=True)
    recovery_ids = fields.One2many("rdd.cash.recovery", "incident_id")
    recovered_amount = fields.Monetary(compute="_compute_state", store=True)
    recovery_revision = fields.Integer(default=0, copy=False)
    workflow_state = fields.Selection(INCIDENT_STATES, required=True, default="reported")
    state = fields.Selection(INCIDENT_STATES, compute="_compute_state", store=True, tracking=True, index=True)
    _kind_once = models.Constraint("unique(envelope_id, kind)", "Ya existe la incidencia de este origen.")

    @api.depends("workflow_state", "difference", "currency_id", "recovery_ids.amount", "recovery_ids.bank_confirmed")
    def _compute_state(self):
        for incident in self:
            incident.recovered_amount = sum(incident.recovery_ids.filtered("bank_confirmed").mapped("amount"))
            complete = incident.workflow_state == "recovery" and incident.currency_id.compare_amounts(
                incident.recovered_amount, incident.difference
            ) == 0
            incident.state = "resolved" if complete else incident.workflow_state

    @api.depends("difference", "state", "recovered_amount", "currency_id")
    def _compute_amounts(self):
        for incident in self:
            incident.amount = abs(incident.difference)
            incident.balance = (0 if incident.state == "resolved" else incident.currency_id.round(
                incident.amount - incident.recovered_amount
            ))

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

    def _check_reviewer(self):
        self.check_access("write")
        if not self.env.user.has_group("rdd_cash_custody.group_cash_reviewer"):
            raise AccessError(_("La revisión requiere permisos de Tesorería."))
        if self:
            self.env.cr.execute("SELECT id FROM rdd_cash_incident WHERE id IN %s ORDER BY id FOR UPDATE",
                                [tuple(self.ids)])
            self.invalidate_recordset()

    def write(self, vals):
        self._check_reviewer()
        if set(vals) - {"reviewer_id", "resolution_note", "resolution_move_id", "resolution_evidence"} or any(
            item.state == "resolved" for item in self
        ):
            raise UserError(_("La evidencia de una incidencia resuelta queda bloqueada."))
        return super().write(vals)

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

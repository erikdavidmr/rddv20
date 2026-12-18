from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class CashRecovery(models.Model):
    _name = "rdd.cash.recovery"
    _description = "Reposición bancaria de un faltante"
    _rec_name = "statement_line_id"

    incident_id = fields.Many2one("rdd.cash.incident", required=True, ondelete="restrict", index=True)
    company_id = fields.Many2one(related="incident_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="incident_id.currency_id")
    bank_owner_id = fields.Many2one(related="company_id.root_id")
    statement_line_id = fields.Many2one("account.bank.statement.line", required=True, ondelete="restrict")
    amount = fields.Monetary(required=True)
    evidence = fields.Binary(required=True, attachment=False)
    bank_move_id = fields.Many2one(related="statement_line_id.move_id", readonly=True)
    confirmed_by_id = fields.Many2one("res.users", readonly=True)
    bank_confirmed = fields.Boolean(compute="_compute_bank_confirmation", store=True)
    _statement_once = models.Constraint("unique(statement_line_id)", "El abono ya respalda una reposición.")
    _positive_amount = models.Constraint("check(amount > 0)", "La reposición debe ser positiva.")

    @api.model
    def _check_accountant(self):
        if not self.env.user.has_group("account.group_account_user"):
            raise AccessError(_("El registro de reposiciones requiere acceso de Contabilidad."))

    @api.model_create_multi
    def create(self, vals_list):
        self._check_accountant()
        allowed = {"incident_id", "amount", "statement_line_id", "evidence"}
        records = self.browse()
        for vals in vals_list:
            if set(vals) - allowed:
                raise AccessError(_("Captura solamente los datos de la reposición."))
            incident_id = vals.get("incident_id") or self.env.context.get("default_incident_id")
            incident = self.env["rdd.cash.incident"].browse(incident_id).exists()
            statement = self.env["account.bank.statement.line"].browse(vals.get("statement_line_id")).exists()
            if not incident or not statement or not vals.get("evidence"):
                raise UserError(_("Selecciona la incidencia y el abono. Adjunta el comprobante."))
            with self.env.cr.savepoint():
                incident._check_reviewer()
                if (incident.kind != "envelope" or incident.difference <= 0
                        or incident.state not in ("review", "recovery")):
                    raise UserError(_("La reposición corresponde a un faltante de sobre en revisión."))
                currency = incident.currency_id
                amount = currency.round(vals.get("amount") or 0)
                registered = sum(incident.sudo().recovery_ids.mapped("amount")) + (
                    incident.cash_received_amount if incident.cash_received else 0.0
                )
                if amount <= 0 or currency.compare_amounts(amount + registered, incident.difference) > 0:
                    raise UserError(_("La reposición excede el saldo disponible del faltante."))
                if (statement.journal_id.type != "bank" or statement.company_id.root_id != incident.company_id.root_id
                        or not statement._rdd_matches_credit(statement.journal_id, currency, amount)
                        or statement._seek_for_lines()[2]):
                    raise UserError(_("Elige un abono bancario sin aplicaciones, de la misma empresa y por el importe de la reposición."))
                source = incident.envelope_id._cash_transit_item()
                if len(source) != 1 or source.move_id.state != "posted":
                    raise UserError(_("La salida a tránsito del sobre debe estar contabilizada."))
                statement._rdd_reserve_cash_reference(self._name)
                incident._start_recovery()
                clean = self.with_context({k: v for k, v in self.env.context.items() if not k.startswith("default_")})
                records |= super(CashRecovery, clean).create(dict(vals, incident_id=incident.id, amount=amount))
        return records

    def write(self, vals):
        raise UserError(_("Los datos de la reposición quedan vinculados al comprobante registrado."))

    @api.depends("confirmed_by_id", "amount", "statement_line_id.is_reconciled", "statement_line_id.move_id.state",
                 "statement_line_id.move_id.line_ids.matched_debit_ids",
                 "incident_id.envelope_id.cash_out_line_id.move_id.state")
    def _compute_bank_confirmation(self):
        for record in self:
            recovery = record.sudo()
            statement = recovery.statement_line_id
            record.bank_confirmed = bool(
                recovery.confirmed_by_id and statement
                and statement._rdd_matches_credit(statement.journal_id, recovery.currency_id, recovery.amount)
                and statement._rdd_has_transit_match([(recovery.amount, recovery.incident_id.envelope_id._cash_transit_item())])
            )

    def action_reconcile(self):
        self.ensure_one()
        self.check_access("write")
        self._check_accountant()
        with self.env.cr.savepoint():
            incident = self.incident_id
            incident._check_reviewer()
            self.invalidate_recordset()
            if self.bank_confirmed:
                return
            if incident.state != "recovery":
                raise UserError(_("La incidencia debe estar pendiente de reposición."))
            clean = self.with_context({}, allowed_company_ids=self.env.companies.ids)
            statement = clean.statement_line_id
            source = clean.incident_id.envelope_id._cash_transit_item()
            statement._rdd_apply_transit(statement.journal_id, clean.currency_id, [(clean.amount, source)])
            super().write({"confirmed_by_id": self.env.uid})

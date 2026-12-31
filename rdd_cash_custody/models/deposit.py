from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class CashDeposit(models.Model):
    _name = "rdd.cash.deposit"
    _description = "Depósito de efectivo"
    _rec_name = "reference"
    _inherit = ["mail.thread"]
    _check_company_auto = True

    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company.root_id)
    currency_id = fields.Many2one(related="company_id.currency_id")
    journal_id = fields.Many2one("account.journal", required=True, check_company=True)
    amount = fields.Monetary(required=True)
    deposit_date = fields.Date(required=True, default=fields.Date.context_today)
    reference = fields.Char(required=True)
    evidence = fields.Binary(required=True, attachment=False)
    line_ids = fields.One2many("rdd.cash.deposit.line", "deposit_id")
    statement_line_id = fields.Many2one("account.bank.statement.line", ondelete="restrict", check_company=True)
    transfer_line_id = fields.Many2one("account.move.line", ondelete="restrict", check_company=True)
    bank_confirmed = fields.Boolean(compute="_compute_confirmation")
    reviewed_by_id = fields.Many2one("res.users", readonly=True)
    confirmed_by_id = fields.Many2one("res.users", readonly=True)
    state = fields.Selection([("draft", "Borrador"), ("reported", "Reportado"), ("reviewed", "Revisado")],
                             default="draft", required=True, tracking=True)
    _bank_once = models.Constraint("unique(statement_line_id)", "El abono bancario ya está vinculado.")
    _transfer_once = models.Constraint("unique(transfer_line_id)", "La partida de tránsito ya está vinculada.")
    _ref_once = models.Constraint("unique(journal_id, deposit_date, reference)", "El depósito ya existe en este diario y fecha.")
    _draft_fields = frozenset({"company_id", "journal_id", "amount", "deposit_date", "reference", "evidence", "line_ids"})
    _review_fields = frozenset({"statement_line_id"})

    @api.onchange("line_ids")
    def _onchange_line_ids(self):
        if self.state == "draft" and self.line_ids:
            self.amount = self.currency_id.round(sum(self.line_ids.mapped("amount")))

    def _lock(self):
        if self:
            self.env.cr.execute("SELECT id FROM rdd_cash_deposit WHERE id IN %s ORDER BY id FOR UPDATE",
                                [tuple(self.ids)])
            self.invalidate_recordset()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if set(vals) - self._draft_fields:
                raise AccessError(_("El depósito se crea en borrador."))
        context = {k: v for k, v in self.env.context.items()
                   if not k.startswith("default_") or k[8:] in self._draft_fields}
        return super(CashDeposit, self.with_context(context)).create(vals_list)

    def write(self, vals):
        self.check_access("write")
        self._lock()
        for deposit in self:
            if deposit.state == "draft":
                allowed = self._draft_fields
            elif deposit.state == "reviewed" and self.env.user.has_group("rdd_cash_custody.group_cash_reviewer"):
                allowed = self._review_fields if not deposit.bank_confirmed else frozenset()
            else:
                allowed = frozenset()
            if set(vals) - allowed:
                raise UserError(_("Los datos del depósito están bloqueados en esta etapa."))
        if set(vals) & self._review_fields:
            if any(deposit.transfer_line_id for deposit in self):
                raise UserError(_("Este depósito histórico conserva el vínculo bancario original."))
            for deposit in self:
                old_statement = deposit.statement_line_id
                if (old_statement and old_statement.id != vals["statement_line_id"]
                        and old_statement.sudo()._seek_for_lines()[2]):
                    raise UserError(_("Deshaz primero la conciliación del abono anterior en Contabilidad."))
            statement = self.env["account.bank.statement.line"].browse(vals["statement_line_id"])
            if statement:
                statement._rdd_reserve_cash_reference(self._name)
            vals = dict(vals, confirmed_by_id=False)
        return super().write(vals)

    def action_report(self):
        self.ensure_one()
        self.check_access("write")
        self._lock()
        if self.state != "draft":
            raise UserError(_("El depósito debe estar en borrador."))
        if (not self.evidence or not self.reference.strip() or self.amount <= 0 or self.journal_id.type != "bank"
                or self.journal_id.company_id != self.company_id
                or self.journal_id.currency_id not in (self.env["res.currency"], self.currency_id)):
            raise ValidationError(_("Captura referencia, comprobante, importe y un diario bancario en moneda de la empresa."))
        if self.line_ids.ids != self.sudo().line_ids.ids:
            raise AccessError(_("El depósito incluye aplicaciones de una sucursal sin acceso."))
        envelopes = self.line_ids.envelope_id
        envelopes.check_access("read")
        envelopes._lock()
        if not self.line_ids or self.currency_id.compare_amounts(sum(self.line_ids.mapped("amount")), self.amount):
            raise ValidationError(_("El reparto debe sumar el importe reportado."))
        for line in self.line_ids:
            envelope = line.envelope_id
            if envelope.courier_id != self.env.user and not self.env.user.has_group("rdd_cash_custody.group_cash_reviewer"):
                raise AccessError(_("Solo el mensajero asignado puede reportar el depósito de este sobre."))
            if envelope.state != "verified" or envelope.company_id.root_id != self.company_id:
                raise ValidationError(_("Selecciona sobres verificados de la entidad del banco."))
            if envelope.currency_id != self.currency_id or self.currency_id.compare_amounts(line.amount, envelope.pending_deposit) > 0:
                raise ValidationError(_("La aplicación excede el efectivo verificado disponible."))
        envelopes._mark_allocation()
        super().write({"state": "reported"})

    def _check_reviewer(self):
        self.check_access("write")
        if not self.env.user.has_group("rdd_cash_custody.group_cash_reviewer"):
            raise AccessError(_("Esta acción requiere permisos de Tesorería."))
        self._lock()

    def action_review(self):
        self.ensure_one()
        self._check_reviewer()
        if self.state != "reported":
            raise UserError(_("Primero reporta el depósito."))
        super().write({"state": "reviewed", "reviewed_by_id": self.env.uid})

    def _transit_items(self):
        self.ensure_one()
        return [(line.amount, line.envelope_id._cash_transit_item()) for line in self.line_ids]

    def _has_native_match(self):
        self.ensure_one()
        statement = self.statement_line_id
        if not statement or not statement._rdd_matches_credit(self.journal_id, self.currency_id, self.amount):
            return False
        items = ([(self.amount, self.transfer_line_id)] if self.transfer_line_id else self._transit_items())
        return statement._rdd_has_transit_match(items)

    @api.depends("confirmed_by_id", "statement_line_id.is_reconciled", "statement_line_id.move_id.state",
                 "statement_line_id.move_id.line_ids.matched_debit_ids", "transfer_line_id",
                 "line_ids.envelope_id.cash_out_line_id.move_id.state", "line_ids.envelope_id.transit_move_id.state")
    def _compute_confirmation(self):
        for deposit in self:
            deposit.bank_confirmed = bool(deposit.confirmed_by_id and deposit.sudo()._has_native_match())

    def _apply_bank_credit(self):
        self.ensure_one()
        statement = self.statement_line_id
        if not statement or not statement._rdd_matches_credit(self.journal_id, self.currency_id, self.amount):
            raise UserError(_("Selecciona un abono publicado en el diario del depósito, en moneda local y por el importe exacto."))
        statement._rdd_apply_transit(self.journal_id, self.currency_id, self._transit_items())

    def action_validate(self):
        self.ensure_one()
        self._check_reviewer()
        if not self.env.user.has_group("account.group_account_user"):
            raise AccessError(_("La confirmación requiere acceso de Contabilidad."))
        if self.state != "reviewed":
            raise UserError(_("Tesorería debe revisar el comprobante antes de conciliar."))
        if self.line_ids.ids != self.sudo().line_ids.ids:
            raise AccessError(_("Selecciona todas las sucursales de las aplicaciones antes de conciliar."))
        if self.bank_confirmed:
            return
        with self.env.cr.savepoint():
            if self.transfer_line_id:
                if not self._has_native_match():
                    raise UserError(_("Restaura la conciliación bancaria del depósito histórico en Contabilidad."))
            else:
                clean = self.with_context({}, allowed_company_ids=self.env.companies.ids)
                clean._apply_bank_credit()
            super().write({"confirmed_by_id": self.env.uid})


class CashDepositLine(models.Model):
    _name = "rdd.cash.deposit.line"
    _description = "Aplicación de depósito a sobre"

    deposit_id = fields.Many2one("rdd.cash.deposit", required=True, ondelete="cascade")
    company_id = fields.Many2one(related="deposit_id.company_id", store=True)
    envelope_id = fields.Many2one("rdd.cash.envelope", required=True, ondelete="restrict")
    branch_id = fields.Many2one(related="envelope_id.company_id", string="Sucursal")
    pending_deposit = fields.Monetary(related="envelope_id.pending_deposit", string="Disponible")
    currency_id = fields.Many2one(related="deposit_id.currency_id")
    amount = fields.Monetary(required=True)
    _positive = models.Constraint("check(amount > 0)", "La aplicación debe ser positiva.")
    _once = models.Constraint("unique(deposit_id, envelope_id)", "El sobre ya está aplicado a este depósito.")

    @api.onchange("envelope_id")
    def _onchange_envelope_id(self):
        if self.envelope_id and not self.amount:
            self.amount = self.envelope_id.pending_deposit

    def _guard(self, deposits):
        deposits.check_access("write")
        deposits._lock()
        if any(deposit.state != "draft" for deposit in deposits):
            raise UserError(_("Solo puedes ajustar aplicaciones en borrador."))

    @api.model_create_multi
    def create(self, vals_list):
        self._guard(self.env["rdd.cash.deposit"].browse([
            vals.get("deposit_id") or self.env.context.get("default_deposit_id") for vals in vals_list
        ]))
        return super().create(vals_list)

    def write(self, vals):
        self.check_access("write")
        if set(vals) - {"envelope_id", "amount"}:
            raise AccessError(_("La aplicación pertenece a su depósito original."))
        self._guard(self.deposit_id)
        return super().write(vals)

    def unlink(self):
        self.check_access("unlink")
        self._guard(self.deposit_id)
        return super().unlink()

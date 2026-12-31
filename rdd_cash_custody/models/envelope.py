from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class CashEnvelope(models.Model):
    _name = "rdd.cash.envelope"
    _description = "Sobre de efectivo"
    _inherit = ["mail.thread"]
    _check_company_auto = True

    name = fields.Char(compute="_compute_name", store=True)
    session_id = fields.Many2one("pos.session", required=True, index=True, ondelete="restrict")
    company_id = fields.Many2one(related="session_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    cashier_id = fields.Many2one(related="session_id.user_id")
    courier_id = fields.Many2one("res.users", required=True)
    seal = fields.Char(required=True)
    expected = fields.Monetary(required=True)
    counted = fields.Monetary(required=True)
    retained = fields.Monetary()
    advance_withdrawals = fields.Monetary(string="Retiros anticipados")
    declared = fields.Monetary(compute="_compute_declared", store=True)
    closing_note = fields.Text()
    closing_evidence = fields.Binary(attachment=False)
    close_summary = fields.Text(related="session_id.rdd_close_summary", string="Desglose del arqueo")
    close_approved_by_id = fields.Many2one(related="session_id.rdd_close_approved_by_id", string="Arqueo autorizado por")
    close_approved_at = fields.Datetime(related="session_id.rdd_close_approved_at", string="Fecha autorización arqueo")
    approved_by_id = fields.Many2one("res.users", readonly=True)
    approved_at = fields.Datetime(readonly=True)
    seal_intact = fields.Boolean(string="Confirmo sobre y sello íntegros")
    receipt_signature = fields.Binary(string="Firma o acuse firmado", attachment=False)
    received_by_id = fields.Many2one("res.users", readonly=True)
    received_at = fields.Datetime(readonly=True)
    cash_out_line_id = fields.Many2one(
        "account.bank.statement.line", string="Salida de efectivo",
        readonly=True, copy=False, ondelete="restrict", groups="account.group_account_user",
    )
    transit_move_id = fields.Many2one(
        "account.move", string="Póliza consolidada a tránsito",
        readonly=True, copy=False, ondelete="restrict", groups="account.group_account_user",
    )
    cash_out_move_id = fields.Many2one(
        "account.move", compute="_compute_cash_out_move", string="Póliza de efectivo en tránsito",
        groups="account.group_account_user",
    )
    verified = fields.Monetary()
    verification_note = fields.Text()
    verification_evidence = fields.Binary(attachment=False)
    verified_by_id = fields.Many2one("res.users", readonly=True)
    verified_at = fields.Datetime(readonly=True)
    state = fields.Selection([("draft", "Borrador"), ("prepared", "Preparado"),
                              ("received", "Recibido sellado"), ("verified", "Verificado")],
                             default="draft", required=True, tracking=True)
    incident_ids = fields.One2many("rdd.cash.incident", "envelope_id")
    allocation_ids = fields.One2many("rdd.cash.deposit.line", "envelope_id")
    allocation_version = fields.Integer(default=0)
    pending_deposit = fields.Monetary(compute="_compute_pending")

    _cash_out_once = models.Constraint("unique(cash_out_line_id)", "La salida ya está vinculada a un sobre.")
    _session_once = models.Constraint("unique(session_id)", "Ya existe un sobre para este cierre.")
    _seal_once = models.Constraint("unique(company_id, seal)", "El sello ya está registrado en esta sucursal.")

    _draft_fields = frozenset({"session_id", "courier_id", "seal", "expected", "counted",
                               "retained", "advance_withdrawals", "closing_note", "closing_evidence"})
    _receipt_fields = frozenset({"seal_intact", "receipt_signature"})
    _verification_fields = frozenset({"verified", "verification_note", "verification_evidence"})

    @api.depends("session_id.name", "seal")
    def _compute_name(self):
        for envelope in self:
            envelope.name = "%s · %s" % (envelope.session_id.name or "", envelope.seal or "")

    @api.depends("counted", "retained", "advance_withdrawals")
    def _compute_declared(self):
        for envelope in self:
            envelope.declared = (envelope.counted - envelope.retained) + envelope.advance_withdrawals

    @api.depends("transit_move_id", "cash_out_line_id.move_id")
    def _compute_cash_out_move(self):
        for envelope in self:
            envelope.cash_out_move_id = envelope.transit_move_id or envelope.cash_out_line_id.move_id

    @api.depends("verified", "state", "allocation_ids.amount", "allocation_ids.deposit_id.state")
    def _compute_pending(self):
        # Aggregate across deposit records even when the courier cannot open the bank dossier.
        for envelope in self:
            applied = sum(envelope.sudo().allocation_ids.filtered(
                lambda line: line.deposit_id.state in ("reported", "reviewed")
            ).mapped("amount"))
            envelope.pending_deposit = envelope.verified - applied if envelope.state == "verified" else 0

    def _lock(self):
        if self:
            self.env.cr.execute("SELECT id FROM rdd_cash_envelope WHERE id IN %s ORDER BY id FOR UPDATE",
                                [tuple(self.ids)])
        self.invalidate_recordset()

    def _mark_allocation(self):
        for envelope in self:
            super(CashEnvelope, envelope.sudo()).write({"allocation_version": envelope.allocation_version + 1})

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if set(vals) - self._draft_fields:
                raise AccessError(_("El sobre se crea en borrador."))
            session = self.env["pos.session"].browse(vals.get("session_id") or self.env.context.get("default_session_id")).exists()
            if not session or session.state != "closed" or session.company_id not in self.env.companies:
                raise ValidationError(_("Selecciona un cierre de una sucursal habilitada."))
            session.check_access("read")
        context = {k: v for k, v in self.env.context.items()
                   if not k.startswith("default_") or k[8:] in self._draft_fields}
        return super(CashEnvelope, self.with_context(context)).create(vals_list)

    def write(self, vals):
        self.check_access("write")
        self._lock()
        for envelope in self:
            if envelope.state == "draft":
                allowed = envelope._draft_fields - {"session_id"}
            elif envelope.courier_id == self.env.user and envelope.state == "prepared":
                allowed = envelope._receipt_fields
            elif envelope.courier_id == self.env.user and envelope.state == "received":
                allowed = envelope._verification_fields
            else:
                allowed = set()
            if set(vals) - allowed:
                raise UserError(_("Estos datos están bloqueados en la etapa actual."))
        return super().write(vals)

    def _rdd_approved_close_snapshot(self):
        self.ensure_one()
        session = self.session_id.sudo()
        snapshot = session.rdd_close_snapshot or {}
        payments = snapshot.get("payments") or []
        if not payments or not session.rdd_close_approved_by_id:
            return None
        cash = payments[0]
        if (self.currency_id.compare_amounts(cash.get("expected", 0), self.expected) == 0
                and self.currency_id.compare_amounts(cash.get("counted", 0), self.counted) == 0):
            return snapshot
        return None

    def action_prepare(self):
        self.ensure_one()
        self.check_access("write")
        self._lock()
        if self.state != "draft":
            raise UserError(_("El sobre debe estar en borrador."))
        if min(self.expected, self.counted, self.retained, self.advance_withdrawals, self.counted - self.retained) < 0 or self.declared <= 0 or not self.seal.strip():
            raise ValidationError(_("Comprueba los importes y captura el sello."))
        if self.company_id not in self.courier_id.company_ids:
            raise ValidationError(_("El mensajero debe tener acceso a la sucursal."))
        approved_snapshot = self._rdd_approved_close_snapshot()
        difference = self.currency_id.round(self.expected - self.counted)
        approve_vals = {"state": "prepared", "approved_by_id": self.env.uid, "approved_at": fields.Datetime.now()}
        if difference:
            if approved_snapshot:
                session = self.session_id.sudo()
                approve_vals["approved_by_id"] = session.rdd_close_approved_by_id.id
                approve_vals["approved_at"] = session.rdd_close_approved_at or fields.Datetime.now()
                if not self.closing_note and approved_snapshot.get("reason"):
                    approve_vals["closing_note"] = approved_snapshot["reason"]
            else:
                if not self.env.user.has_group("rdd_cash_custody.group_cash_reviewer"):
                    raise AccessError(_("Un responsable debe autorizar la diferencia."))
                if not self.closing_note or not self.closing_evidence:
                    raise UserError(_("Adjunta el acta y explica la diferencia del arqueo."))
            self._create_incident("closing", difference)
        snapshot = self.session_id.sudo().rdd_close_snapshot or {}
        for row in (snapshot.get("payments") or [])[1:]:
            if row.get("controlled"):
                pm_diff = self.currency_id.round(row.get("expected", 0) - row.get("counted", 0))
                if pm_diff:
                    self._create_incident("payment_method", pm_diff, payment_method_name=row.get("name") or "")
        super().write(approve_vals)

    def action_receive(self):
        self.ensure_one()
        self.check_access("write")
        self._lock()
        if self.courier_id != self.env.user:
            raise AccessError(_("Solo el mensajero asignado puede firmar la recepción."))
        if self.state == "received":
            return
        if self.state != "prepared" or not self.receipt_signature or not self.seal_intact:
            raise UserError(_("Confirma sello íntegro y adjunta o dibuja la firma. El contenido se cuenta después."))
        with self.env.cr.savepoint():
            outgoing, transit_move = self._post_cash_withdrawal()
            # The courier can authorize the configured operation after signing.
            # Only the generated accounting link is written with elevated access.
            super(CashEnvelope, self.sudo()).write({
                "state": "received", "received_by_id": self.env.uid,
                "received_at": fields.Datetime.now(),
                "cash_out_line_id": outgoing.id if outgoing else False,
                "transit_move_id": transit_move.id if transit_move else False,
            })

    def _post_cash_withdrawal(self):
        self.ensure_one()
        date = fields.Date.context_today(self.with_context(tz=self.env.user.tz or "UTC"))
        company = self.company_id
        # Start with a clean context so user-supplied journal defaults cannot
        # change the partner, statement, draft status or journal items.
        envelope = self.sudo().with_context({}, allowed_company_ids=[company.id])
        session = envelope.session_id
        config = session.config_id
        journal, account = config._rdd_cash_ledger()
        journal._rdd_serialize_cash_ledger()
        statement = session.bank_statement_id
        currency = company.currency_id
        if (session.state != "closed" or not statement or statement.journal_id != journal
                or not statement.first_line_index
                or currency.compare_amounts(statement.balance_end_real, envelope.counted)):
            raise UserError(_("El contado del sobre debe coincidir con el arqueo registrado en el diario de la sesión cerrada."))
        if currency.compare_amounts(envelope.declared, 0) <= 0:
            raise UserError(_("La entrega debe tener un importe positivo en la moneda de la caja."))
        # An older closure or a shared cash journal could withdraw from a different shift.
        other_configs = envelope.env["pos.config"].search([
            ("id", "!=", config.id), ("payment_method_ids.journal_id", "=", journal.id),
        ], limit=1)
        later_session = envelope.env["pos.session"].search([
            ("config_id", "=", config.id), ("id", "!=", session.id),
            "|", ("state", "in", ("opened", "closing_control")),
            "&", ("state", "=", "closed"), ("id", ">", session.id),
        ], limit=1)
        if other_configs or later_session:
            raise UserError(_("Registra la entrega antes de operar otro turno. El diario de efectivo debe ser exclusivo de la caja."))
        envelope.env.flush_all()
        if currency.compare_amounts(config._get_opening_balance(), envelope.counted):
            raise UserError(_("El saldo del diario difiere del arqueo firmado. Aclara los movimientos de caja antes de confirmar."))
        closing_withdrawal = currency.round(envelope.counted - envelope.retained)
        advance = currency.round(envelope.advance_withdrawals)
        if currency.compare_amounts(advance, 0) <= 0:
            outgoing = envelope.env["account.bank.statement.line"].with_context(no_retrieve_partner=True).create({
                "amount": -currency.round(envelope.declared),
                "journal_id": journal.id,
                "company_id": company.id,
                "date": date,
                "statement_id": False,
                "pos_session_id": session.id,
                "counterpart_account_id": account.id,
                "payment_ref": _("Entrega sellada %(session)s · %(seal)s", session=session.name, seal=envelope.seal),
            })
            envelope.env.flush_all()
            journal.invalidate_recordset(["current_statement_balance", "has_statement_lines"])
            if outgoing.move_id.state != "posted" or currency.compare_amounts(
                config._get_opening_balance(), envelope.retained
            ):
                raise UserError(_("La salida no deja el saldo esperado. Revisa las fechas y los movimientos del diario de caja."))
            return outgoing, envelope.env["account.move"]

        suspense = journal.suspense_account_id
        if not suspense:
            raise UserError(_("Configura la cuenta transitoria en el diario de efectivo de esta caja."))
        outgoing = envelope.env["account.bank.statement.line"]
        if currency.compare_amounts(closing_withdrawal, 0) > 0:
            outgoing = envelope.env["account.bank.statement.line"].with_context(no_retrieve_partner=True).create({
                "amount": -closing_withdrawal,
                "journal_id": journal.id,
                "company_id": company.id,
                "date": date,
                "statement_id": False,
                "pos_session_id": session.id,
                "counterpart_account_id": suspense.id,
                "payment_ref": _("Entrega sellada %(session)s · %(seal)s", session=session.name, seal=envelope.seal),
            })
            envelope.env.flush_all()
            journal.invalidate_recordset(["current_statement_balance", "has_statement_lines"])
            if outgoing.move_id.state != "posted" or currency.compare_amounts(
                config._get_opening_balance(), envelope.retained
            ):
                raise UserError(_("La salida no deja el saldo esperado. Revisa las fechas y los movimientos del diario de caja."))

        misc_journal = envelope.env["account.journal"].search([
            ("company_id", "=", company.id), ("type", "=", "general"),
        ], order="id", limit=1)
        if not misc_journal:
            misc_journal = envelope.env["account.journal"].with_company(company)._ensure_company_account_journal()
        ref = _("Entrega consolidada %(session)s · %(seal)s (cierre + retiros anticipados)", session=session.name, seal=envelope.seal)
        total_declared = currency.round(envelope.declared)
        transit_move = envelope.env["account.move"].create({
            "move_type": "entry",
            "journal_id": misc_journal.id,
            "company_id": company.id,
            "date": date,
            "ref": ref,
            "line_ids": [
                (0, 0, {"name": ref, "account_id": account.id, "debit": total_declared, "credit": 0.0}),
                (0, 0, {"name": ref, "account_id": suspense.id, "debit": 0.0, "credit": total_declared}),
            ],
        })
        transit_move.action_post()
        return outgoing, transit_move

    def action_verify(self):
        self.ensure_one()
        self.check_access("write")
        self._lock()
        if self.state != "received" or self.courier_id != self.env.user:
            raise UserError(_("El mensajero asignado debe registrar el conteo después de recibir el sobre."))
        if self.verified < 0:
            raise UserError(_("El efectivo verificado no puede ser negativo."))
        difference = self.currency_id.round(self.declared - self.verified)
        if difference:
            if not self.verification_note or not self.verification_evidence:
                raise UserError(_("Captura el motivo y la evidencia de la diferencia en el conteo."))
            self._create_incident("envelope", difference)
        super().write({"state": "verified", "verified_by_id": self.env.uid,
                       "verified_at": fields.Datetime.now()})

    def action_print_cash_close(self):
        self.ensure_one()
        return self.session_id.action_rdd_print_cash_close()

    def _cash_transit_item(self):
        self.ensure_one()
        move = self.transit_move_id or self.cash_out_line_id.move_id
        return move.line_ids.filtered(
            lambda item: item.debit > 0 and item.company_id == self.company_id
        )

    def _create_incident(self, kind, difference, payment_method_name=""):
        incident = self.env["rdd.cash.incident"].sudo().create({
            "envelope_id": self.id,
            "kind": kind,
            "payment_method_name": payment_method_name or "",
            "difference": difference,
            "reported_by_id": self.env.uid,
        })
        incident._notify_created()
        return incident


class PosSession(models.Model):
    _inherit = "pos.session"

    def action_cash_envelope(self):
        self.ensure_one()
        self.check_access("read")
        if self.state != "closed":
            raise UserError(_("Primero cierra la sesión."))
        envelope = self.env["rdd.cash.envelope"].search([("session_id", "=", self.id)], limit=1)
        context = {"default_session_id": self.id, "default_counted": self.closing_balance}
        snapshot = self.rdd_close_snapshot or {}
        payments = snapshot.get("payments") or []
        withdrawals = [
            row for row in (snapshot.get("withdrawals") or [])
            if "-out-" in (row.get("name") or "")
        ]
        if withdrawals:
            adv_total = sum(row.get("amount", 0.0) for row in withdrawals)
        else:
            cash_lines = self.env["account.bank.statement.line"].sudo().search([
                ("pos_session_id", "=", self.id),
                ("amount", "<", 0),
                ("payment_ref", "ilike", "-out-"),
            ])
            adv_total = sum(-l.amount for l in cash_lines)
        context["default_advance_withdrawals"] = self.currency_id.round(adv_total)
        if payments:
            cash = payments[0]
            context["default_expected"] = cash.get("expected", self.closing_balance)
            context["default_counted"] = cash.get("counted", self.closing_balance)
            if snapshot.get("reason"):
                context["default_closing_note"] = snapshot["reason"]
        else:
            context["default_expected"] = self.bank_statement_id.balance_end if self.bank_statement_id else self.closing_balance
        if self.config_id.rdd_default_courier_id:
            context["default_courier_id"] = self.config_id.rdd_default_courier_id.id
        return {"type": "ir.actions.act_window", "name": _("Entrega de efectivo"),
                "res_model": "rdd.cash.envelope", "view_mode": "form", "res_id": envelope.id,
                "context": context}

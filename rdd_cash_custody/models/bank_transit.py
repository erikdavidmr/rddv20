from odoo import Command, _, fields, models
from odoo.exceptions import UserError


class BankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    rdd_cash_claim_revision = fields.Integer(copy=False, groups="base.group_no_one")

    def _rdd_reserve_cash_reference(self, model_name):
        self.ensure_one()
        self.check_access("read")
        # Serialize references made by deposits and recoveries while they are
        # still pending, before reconciliation itself updates the bank move.
        self.env.cr.execute(
            "UPDATE account_bank_statement_line SET rdd_cash_claim_revision = COALESCE(rdd_cash_claim_revision, 0) + 1 WHERE id = %s",
            [self.id],
        )
        self.invalidate_recordset(["rdd_cash_claim_revision"])
        other_model = "rdd.cash.deposit" if model_name == "rdd.cash.recovery" else "rdd.cash.recovery"
        if self.env[other_model].sudo().search_count([("statement_line_id", "=", self.id)], limit=1):
            raise UserError(_("El abono ya respalda otro movimiento de control de efectivo."))

    def _rdd_matches_credit(self, journal, currency, amount):
        self.ensure_one()
        return bool(self.journal_id == journal and self.company_id == journal.company_id
                    and self.move_id.state == "posted" and self.currency_id == currency
                    and not self.foreign_currency_id and self.amount > 0
                    and currency.compare_amounts(self.amount, amount) == 0)

    def _rdd_has_transit_match(self, applications):
        self.ensure_one()
        if not self.is_reconciled or not applications or self.move_id.state != "posted":
            return False
        _, suspense, counterparts = self._seek_for_lines()
        if suspense:
            return False
        matches = counterparts.matched_debit_ids
        used = self.env["account.partial.reconcile"]
        for amount, source in applications:
            if len(source) != 1 or source.move_id.state != "posted":
                return False
            applied = matches.filtered(lambda partial: partial.debit_move_id == source)
            if self.currency_id.compare_amounts(sum(applied.mapped("amount")), amount):
                return False
            used |= applied
        return used == matches and self.currency_id.compare_amounts(sum(matches.mapped("amount")), self.amount) == 0

    def _rdd_apply_transit(self, journal, currency, applications):
        self.ensure_one()
        amount = sum(value for value, _source in applications)
        if not self._rdd_matches_credit(journal, currency, amount):
            raise UserError(_("Selecciona un abono publicado en el diario, en moneda local y por el importe exacto."))
        if not applications or any(len(source) != 1 for _value, source in applications):
            raise UserError(_("Cada aplicación requiere su propia partida contabilizada a efectivo en tránsito."))
        self.check_access("write")
        self.move_id.check_access("write")
        self.move_id._check_review_state_access(self.review_state)
        sources = self.env["account.move.line"].union(source for _value, source in applications)
        sources.check_access("read")
        self.env["account.move.line"].flush_model()
        self.env.cr.execute("SELECT id FROM account_move WHERE id = %s FOR UPDATE", [self.move_id.id])
        self.env.cr.execute("SELECT id FROM account_move_line WHERE id IN %s ORDER BY id FOR UPDATE",
                            [tuple((sources | self.line_ids).ids)])
        (sources | self.line_ids).invalidate_recordset()
        self.invalidate_recordset()

        if self._rdd_matches_credit(journal, currency, amount) and self._rdd_has_transit_match(applications):
            return
        liquidity, suspense, counterparts = self._seek_for_lines()
        if (not self._rdd_matches_credit(journal, currency, amount) or self.is_reconciled or counterparts
                or len(liquidity) != 1 or len(suspense) != 1
                or currency.compare_amounts(liquidity.balance, amount)
                or currency.compare_amounts(-suspense.balance, amount)):
            raise UserError(_("El abono ya tiene otras aplicaciones o su partida en suspenso difiere del importe."))

        bank_credits = []
        for value, source in applications:
            if (source.move_id.state != "posted" or self.date < source.date
                    or source.company_id.root_id != self.company_id.root_id
                    or source.currency_id != currency or not source.account_id.reconcile
                    or source.account_id.account_type != "asset_current"
                    or source.account_id in (journal.default_account_id, journal.suspense_account_id)
                    or currency.compare_amounts(source.amount_residual, value) < 0):
                raise UserError(_("La aplicación supera el saldo disponible o la partida de tránsito no es válida."))
            bank_credits.append({
                "name": source.name, "account_id": source.account_id.id, "currency_id": currency.id,
                "balance": -value, "amount_currency": -value,
                "reconciled_lines_ids": [Command.set(source.ids)],
            })
        self._add_move_line_to_statement_line_move(bank_credits)
        if not self._rdd_has_transit_match(applications):
            raise UserError(_("Odoo no pudo conciliar el abono por los importes asignados."))

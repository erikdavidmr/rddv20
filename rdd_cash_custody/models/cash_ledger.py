from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class PosConfig(models.Model):
    _inherit = "pos.config"

    rdd_cash_transit_account_id = fields.Many2one(
        "account.account", string="Cuenta de efectivo en tránsito", ondelete="restrict",
        groups="account.group_account_manager",
        domain="[('account_type', '=', 'asset_current'), ('reconcile', '=', True)]",
        help="Contrapartida de la salida de efectivo al firmar la recepción de un sobre.",
    )

    @api.constrains("rdd_cash_transit_account_id", "company_id", "payment_method_ids")
    def _check_rdd_cash_transit_account(self):
        for config in self.sudo():
            if config.rdd_cash_transit_account_id:
                config._rdd_cash_ledger()

    def _rdd_cash_ledger(self):
        self.ensure_one()
        account = self.rdd_cash_transit_account_id
        if not account:
            raise UserError(_("Configura la cuenta de efectivo en tránsito de esta caja antes de firmar la entrega."))
        journal = self._get_cash_payment_method().journal_id
        if (not journal or journal.type != "cash" or journal.company_id != self.company_id
                or not journal.default_account_id):
            raise ValidationError(_("La caja debe tener un diario de efectivo propio de la sucursal y una cuenta de liquidez."))
        if (journal.currency_id and journal.currency_id != self.company_id.currency_id):
            raise ValidationError(_("El diario de efectivo debe operar en la moneda de la empresa."))
        if (not account.active or not account.reconcile or account.account_type != "asset_current"
                or account == journal.default_account_id or account == journal.suspense_account_id
                or (account.currency_id and account.currency_id != self.company_id.currency_id)
                or not (account.company_ids & self.company_id.parent_ids)):
            raise ValidationError(_("Selecciona una cuenta de activo corriente conciliable, distinta de las cuentas de caja y suspenso."))
        return journal, account


class AccountJournal(models.Model):
    _inherit = "account.journal"

    rdd_cash_ledger_revision = fields.Integer(default=0, copy=False, groups="base.group_no_one")

    def _rdd_serialize_cash_ledger(self):
        self.ensure_one()
        # Updating the same row makes concurrent opens/receipts retry with
        # a fresh snapshot, including under PostgreSQL repeatable read.
        self.env.cr.execute(
            "UPDATE account_journal SET rdd_cash_ledger_revision = COALESCE(rdd_cash_ledger_revision, 0) + 1 WHERE id = %s",
            [self.id],
        )
        self.invalidate_recordset(["rdd_cash_ledger_revision", "current_statement_balance", "has_statement_lines"])


class PosSession(models.Model):
    _inherit = "pos.session"

    def _set_opening_control_data(self, cashbox_value, notes):
        self.ensure_one()
        config = self.config_id.sudo()
        if config.rdd_cash_transit_account_id:
            journal, _account = config._rdd_cash_ledger()
            journal._rdd_serialize_cash_ledger()
            pending = self.env["rdd.cash.envelope"].sudo().search_count([
                ("state", "=", "prepared"),
                ("session_id.bank_statement_id.journal_id", "=", journal.id),
            ], limit=1)
            if pending:
                raise UserError(_("Hay una entrega preparada para esta caja. Confirma la recepción antes de abrir el siguiente turno."))
        return super()._set_opening_control_data(cashbox_value, notes)

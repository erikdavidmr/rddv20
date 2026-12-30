# -*- coding: utf-8 -*-

from odoo import api, fields, models, _
from odoo.exceptions import AccessError
#from odoo.exceptions import UserError


class InheritPosConfig(models.Model):
    _inherit = 'pos.config'

    def _employee_domain(self, user_id):
        # Read role membership IDs without fetching the active flag of linked
        # employees from other companies. The employee search still applies record rules.
        return super(InheritPosConfig, self.with_context(active_test=False))._employee_domain(user_id)

    def write(self, vals):
        # No cashier may grant themselves a box, change price/security settings or the token.
        if not self.env.su and not (self.env.user.has_group('point_of_sale.group_pos_manager') or self.env.user.has_group('base.group_system')):
            raise AccessError(_("Solo un administrador POS puede modificar la configuración de cajas."))
        return super().write(vals)

    prefix = fields.Char('Prefijo')
    suffix = fields.Char('Sufijo')
    
class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    def _create_bank_payment_line(self, session, amount, account=None, message=None, partner=None, foreign_currency=None, amount_currency=None):
        if not self.outstanding_account_id:
            chart_template = self.with_context(allowed_company_ids=self.company_id.root_id.ids).env['account.chart.template']
            fallback_account = (
                chart_template.ref('account_journal_payment_debit_account_id', raise_if_not_found=False)
                or self.company_id.transfer_account_id
                or self.journal_id.default_account_id
            )
            if fallback_account:
                self.env.cr.execute(
                    "UPDATE pos_payment_method SET outstanding_account_id = %s WHERE id = %s",
                    (fallback_account.id, self.id),
                )
                self.invalidate_recordset(['outstanding_account_id'])
        return super()._create_bank_payment_line(session, amount, account, message, partner, foreign_currency, amount_currency)


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    @api.model
    def _load_pos_data_read(self, records, config):
        # Role checks only need membership IDs. Keep the employee records in
        # their original context so the POS still loads only visible employees.
        return super()._load_pos_data_read(records, config.with_context(active_test=False))


class PosSession(models.Model):
    _inherit = 'pos.session'

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                config = self.env['pos.config'].browse(vals.get('config_id') or self.env.context.get('default_config_id'))
                config.check_access('read')
                if config.company_id not in self.env.user.company_ids:
                    raise AccessError(_("Sucursal no autorizada."))
                if vals.get('company_id', self.env.context.get('default_company_id', config.company_id.id)) != config.company_id.id:
                    raise AccessError(_("La sucursal debe corresponder a la caja."))
                if not (self.env.user.has_group('point_of_sale.group_pos_manager') or self.env.user.has_group('base.group_system')):
                    if vals.get('state', self.env.context.get('default_state', 'opening_control')) != 'opening_control' or vals.get('user_id', self.env.context.get('default_user_id', self.env.uid)) != self.env.uid:
                        raise AccessError(_("Un cajero solo puede abrir una sesión propia."))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and not (self.env.user.has_group('point_of_sale.group_pos_manager') or self.env.user.has_group('base.group_system')):
            if any(field in vals and any(session[field].id != vals[field] for session in self) for field in ('config_id', 'user_id', 'company_id')):
                raise AccessError(_("No se puede cambiar la caja, sucursal o responsable de una sesión existente."))
            if vals.get('state') in ('opened', 'opening_control') and any(session.state == 'closed' for session in self):
                raise AccessError(_("Un cajero no puede reabrir una sesión cerrada."))
        return super().write(vals)

    def get_cash_in_out_list(self):
        self.check_access('read')
        return super().get_cash_in_out_list()

    def delete_cash_in_out(self, absl_id, partner_id):
        self.check_access('write')
        return super().delete_cash_in_out(absl_id, partner_id)

    def delete_opening_control_session(self):
        self.check_access('write')
        return super().delete_opening_control_session()

    def load_data(self, local_data=None):
        self.check_access('read')
        self.config_id.check_access('read')
        return super().load_data(local_data or {})

    def _create_session_account_move(self, orders):
        for pm in orders.payment_ids.payment_method_id.filtered(lambda p: p.type == 'bank' and not p.outstanding_account_id):
            chart_template = self.with_context(allowed_company_ids=pm.company_id.root_id.ids).env['account.chart.template']
            fallback_account = (
                chart_template.ref('account_journal_payment_debit_account_id', raise_if_not_found=False)
                or pm.company_id.transfer_account_id
                or pm.journal_id.default_account_id
            )
            if fallback_account:
                self.env.cr.execute(
                    "UPDATE pos_payment_method SET outstanding_account_id = %s WHERE id = %s",
                    (fallback_account.id, pm.id),
                )
                pm.invalidate_recordset(['outstanding_account_id'])
        return super()._create_session_account_move(orders)


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _l10n_mx_edi_is_cfdi_invoice(self):
        self.ensure_one()
        # Las facturas de cierre de sesión de PDV (POSC/...) son pólizas de cierre contable,
        # no deben timbrarse directamente como CFDI individual para evitar duplicidad fiscal.
        # El CFDI Global se emite desde las órdenes de venta del PDV.
        if self.pos_session_ids:
            return False
        return super()._l10n_mx_edi_is_cfdi_invoice()

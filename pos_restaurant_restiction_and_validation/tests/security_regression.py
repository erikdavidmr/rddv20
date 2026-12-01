"""Run with Odoo Python in a validation database. All fixtures roll back."""
import os
import unittest
from unittest.mock import patch
import odoo
from odoo import api, SUPERUSER_ID, Command, fields
from odoo.exceptions import AccessError
from odoo.modules.registry import Registry
from datetime import timedelta
odoo.tools.config.parse_config(['-c', '/etc/odoo/odoo.conf'])
if os.environ.get('SECURITY_ADDONS'):
    odoo.addons.__path__ = [os.environ['SECURITY_ADDONS'], *odoo.addons.__path__]
registry = Registry(os.environ.get('SECURITY_DB', 'rddv20v1_tiers_test'))

class SecurityRegression(unittest.TestCase):
    def setUp(self):
        self.cr = registry.cursor()
        self.addCleanup(self.cr.close)
        self.addCleanup(self.cr.rollback)
        self.env = api.Environment(self.cr, SUPERUSER_ID, {'allowed_company_ids': [6]})
        self.user = self.env['res.users'].create({
            'name': 'QA cajero seguridad rollback', 'login': 'qa-security-rollback',
            'company_id': 6, 'company_ids': [Command.set([6])],
            'group_ids': [Command.set([self.env.ref('base.group_user').id, self.env.ref('point_of_sale.group_pos_user').id])],
        })
        self.employee = self.env['hr.employee'].create({'name': self.user.name, 'user_id': self.user.id, 'company_id': 6})
        self.config = self.env['pos.config'].browse(53)
        self.config.write({'cashier_employee_ids': [Command.link(self.employee.id)]})
        self.session = self.config.current_session_id
        self.assertTrue(self.session, 'Fixture needs the pilot open session')
        self.otp = self.env['pos.approval.otp'].create({
            'code': '123456', 'pos_config_id': 53, 'session_id': self.session.id,
            'cashier_id': self.employee.id, 'action_type': 'orderline_deleted',
            'requested_by': self.user.id, 'operation_payload':{'line_uuid':'QA-line','target_quantity':None},
            'receipt_number': 'QA-ticket', 'details': 'QA line',
            'expiration_date': fields.Datetime.now() + timedelta(minutes=5),
        })
        self.model = self.env['pos.approval.otp'].with_user(self.user)
        self.close_payload = {str(self.config.payment_method_ids[0].id): 0}

    def denied(self, fn):
        with self.assertRaises(AccessError), self.cr.savepoint():
            fn()

    def test_cashier_cannot_read_code(self):
        self.denied(lambda: self.otp.with_user(self.user).read(['code']))

    def test_cashier_cannot_forge_code(self):
        vals = self.otp.copy_data()[0]
        self.denied(lambda: self.model.create(vals))

    def test_cashier_cannot_change_or_delete_code(self):
        self.denied(lambda: self.otp.with_user(self.user).write({'is_used': False}))
        self.denied(lambda: self.otp.with_user(self.user).unlink())

    def test_cashier_cannot_forge_approval(self):
        self.denied(lambda: self.env['manager.approval'].with_user(self.user).getting_all_data({
            'session_id': self.session.id, 'cashier1': self.employee.id, 'state': 'session_close',
        }))

    def test_cashier_cannot_change_security_settings(self):
        self.denied(lambda: self.config.with_user(self.user).write({'enable_pos_restaurant_restiction': False}))

    def test_cashier_cannot_read_other_box_in_same_branch(self):
        self.denied(lambda: self.env['pos.config'].browse(54).with_user(self.user).read(['name']))

    def test_mismatched_config_and_session_rejected(self):
        self.denied(lambda: self.model.validate_approval(54, self.session.id, '123456', 'orderline_deleted', 'QA line', self.employee.id, 'QA-ticket'))

    def test_direct_session_close_needs_approval(self):
        self.denied(lambda: self.session.with_user(self.user).write({'state': 'closed'}))

    def test_direct_session_close_rpc_needs_approval(self):
        self.denied(lambda: self.session.with_user(self.user).close_session_from_ui())

    def validate(self, **overrides):
        vals = dict(config_id=53, session_id=self.session.id, entered_pin='123456',
                    action_type='orderline_deleted', details='QA line', cashier_id=self.employee.id,
                    receipt_number='QA-ticket')
        vals.update(overrides)
        if vals['action_type'] == 'orderline_deleted':
            vals.setdefault('operation_payload', {'line_uuid':'QA-line','target_quantity':None})
        if vals['action_type'] == 'session_close':
            vals.setdefault('operation_payload', self.close_payload)
        return self.model.validate_approval(**vals)

    def test_otp_valid_then_replay_denied_no_code_in_audit(self):
        self.assertTrue(self.validate()['approved'])
        self.assertFalse(self.validate()['approved'])
        audit = self.env['manager.approval'].search([('requested_by', '=', self.user.id)])
        self.assertEqual(len(audit), 1)
        self.assertFalse(audit.otp_code)
        self.assertEqual(self.otp.code, 'CONSUMED')

    def test_otp_cannot_be_used_for_another_ticket_action_or_detail(self):
        for changed in [{'receipt_number':'other'}, {'action_type':'order_deleted'}, {'details':'other'}]:
            self.assertFalse(self.validate(**changed)['approved'])
        self.assertFalse(self.otp.is_used)
        self.assertTrue(self.validate()['approved'])

    def test_otp_expires(self):
        self.otp.expiration_date = fields.Datetime.now() - timedelta(seconds=1)
        self.assertFalse(self.validate()['approved'])

    def test_five_failed_attempts_block_even_correct_code(self):
        for _ in range(5):
            self.assertFalse(self.validate(entered_pin='000000')['approved'])
        self.assertFalse(self.validate()['approved'])
        self.assertEqual(self.otp.attempt_count, 5)

    def test_spoofed_cashier_is_rejected(self):
        other = self.env['hr.employee'].create({'name':'QA other cashier', 'company_id':6})
        self.denied(lambda: self.validate(cashier_id=other.id))

    def test_other_user_cannot_use_requesters_code(self):
        other = self.user.copy({'login':'qa-security-other', 'name':'QA other user'})
        emp = self.env['hr.employee'].create({'name':other.name, 'company_id':6, 'user_id':other.id})
        self.config.write({'cashier_employee_ids':[Command.link(emp.id)]})
        model = self.model.with_user(other)
        self.assertFalse(model.validate_approval(53, self.session.id, '123456', 'orderline_deleted',
                                              'QA line', emp.id, 'QA-ticket', None, {'line_uuid':'QA-line','target_quantity':None})['approved'])

    def test_issue_success_and_cooldown_without_email_to_third_parties(self):
        self.otp.unlink()
        self.config.write({'manager_approval_email':'qa@example.invalid', 'otp_delivery_method':'email'})
        vals = dict(config_id=53, session_id=self.session.id, cashier_id=self.employee.id,
                    action_type='orderline_deleted', details='QA line', receipt_number='QA-ticket', operation_payload={'line_uuid':'QA-line','target_quantity':None})
        with patch.object(type(self.env['mail.template']), 'send_mail', return_value=999):
            result = self.model.action_request_otp(vals)
            self.assertTrue(result['success'])
            self.assertNotIn('code', result)
            self.assertFalse(self.model.action_request_otp(vals)['success'])

    def test_failed_delivery_revokes_code(self):
        self.otp.unlink()
        self.config.write({'manager_approval_email':'qa@example.invalid', 'otp_delivery_method':'email'})
        with patch.object(type(self.env['mail.template']), 'send_mail', side_effect=RuntimeError('QA delivery failure')):
            result = self.model.action_request_otp(dict(config_id=53, session_id=self.session.id,
                cashier_id=self.employee.id, action_type='session_close', operation_payload=self.close_payload))
            self.assertFalse(result['success'])
        self.assertFalse(self.env['pos.approval.otp'].search([('requested_by','=',self.user.id),('is_used','=',False)]))

    def test_valid_close_grant_consumes_once_and_context_flag_cannot_forge_it(self):
        self.denied(lambda: self.session.with_user(self.user).with_context(_rdd_close_guard=True).write({'state':'closed'}))
        self.otp.write({'action_type':'session_close', 'receipt_number':False, 'details':False, 'operation_payload':self.close_payload})
        self.assertTrue(self.validate(action_type='session_close', receipt_number=None, details=None)['approved'])
        self.session.with_user(self.user)._consume_close_approval(self.close_payload)
        self.denied(lambda: self.session.with_user(self.user)._consume_close_approval(self.close_payload))

    def test_own_box_and_data_loading_allowed(self):
        self.assertEqual(self.config.with_user(self.user).read(['name'])[0]['id'], 53)
        data = self.session.with_user(self.user).load_data({'models':['pos.config'], 'only_records':True})
        self.assertEqual(data['pos.config'][0]['id'],53)

    def test_other_company_context_cannot_grant_access(self):
        self.denied(lambda: self.env['pos.config'].browse(45).with_user(self.user).with_context(allowed_company_ids=[5]).read(['name']))

    def test_session_create_cannot_use_sudo_to_open_other_box(self):
        self.denied(lambda: self.env['pos.session'].with_user(self.user).create({'config_id':54, 'state':'closed'}))

    def test_cash_movements_of_other_box_denied(self):
        other = self.env['pos.session'].search([('config_id','!=',53)],limit=1)
        self.assertTrue(other)
        self.denied(lambda: other.with_user(self.user).get_cash_in_out_list())

    def saved_order(self):
        return self.env['pos.order'].create({'session_id':self.session.id, 'company_id':6,
            'amount_tax':0, 'amount_total':10, 'amount_paid':0, 'amount_return':0,
            'lines':[Command.create({'product_id':self.env['product.product'].search([('sale_ok','=',True)],limit=1).id,
                'qty':2, 'price_unit':5, 'price_subtotal':10, 'price_subtotal_incl':10})]})

    def test_saved_order_direct_delete_requires_approval(self):
        order = self.saved_order()
        self.denied(lambda: order.with_user(self.user).unlink())

    def test_saved_order_remove_rpc_requires_approval(self):
        order = self.saved_order()
        self.denied(lambda: self.env['pos.order'].with_user(self.user).remove_from_ui(order.ids))

    def test_saved_line_delete_or_reduce_requires_approval(self):
        line = self.saved_order().lines
        self.denied(lambda: line.with_user(self.user).unlink())
        self.denied(lambda: line.with_user(self.user).write({'qty':1}))

    def test_changed_closing_amount_rejected_after_approval(self):
        self.otp.write({'action_type':'session_close','details':False,'receipt_number':False,'operation_payload':self.close_payload})
        self.assertTrue(self.validate(action_type='session_close',details=None,receipt_number=None)['approved'])
        self.denied(lambda: self.session.with_user(self.user).close_session_from_ui({'999999':999}))

    def test_line_approval_cannot_delete_another_line_of_same_ticket(self):
        order = self.saved_order()
        original = order.lines
        other = original.copy({'order_id':order.id})
        self.otp.write({'receipt_number':order.uuid,'operation_payload':{'line_uuid':original.uuid,'target_quantity':None}})
        self.assertTrue(self.validate(receipt_number=order.uuid, operation_payload={'line_uuid':original.uuid,'target_quantity':None})['approved'])
        self.denied(lambda: other.with_user(self.user).unlink())
        original.with_user(self.user).unlink()

    def test_reduction_grant_cannot_delete_or_reduce_to_other_quantity(self):
        order = self.saved_order()
        line = order.lines
        payload = {'line_uuid':line.uuid,'target_quantity':1.0}
        self.otp.write({'receipt_number':order.uuid,'operation_payload':payload})
        self.assertTrue(self.validate(receipt_number=order.uuid, operation_payload=payload)['approved'])
        self.denied(lambda: line.with_user(self.user).unlink())
        self.denied(lambda: line.with_user(self.user).write({'qty':0.5}))
        line.with_user(self.user).write({'qty':1})
        self.assertEqual(line.qty,1)
        self.denied(lambda: line.with_user(self.user).write({'qty':0.5}))

    def test_fixed_manager_pin_still_valid_after_otp_attempt_limit(self):
        manager = self.env['hr.employee'].create({'name':'QA manager rollback','company_id':6,'pin':'819273'})
        self.config.write({'manager_employee_ids':[Command.link(manager.id)]})
        self.otp.attempt_count = 5
        result = self.validate(entered_pin='819273')
        self.assertTrue(result['approved'])
        self.assertFalse(result['is_otp'])
        self.assertEqual(manager.pin,'819273')

    def test_cashier_cannot_change_ticket_or_line_identity(self):
        order = self.saved_order()
        self.denied(lambda: order.with_user(self.user).write({'uuid':'forged-ticket'}))
        self.denied(lambda: order.lines.with_user(self.user).write({'uuid':'forged-line'}))

    def test_default_context_cannot_create_closed_session(self):
        self.denied(lambda: self.env['pos.session'].with_user(self.user).with_context(default_state='closed').create({'config_id':53}))

    def test_system_administrator_keeps_assigned_company_box_access(self):
        self.user.write({'group_ids':[Command.link(self.env.ref('base.group_system').id)]})
        self.assertFalse(self.user.has_group('point_of_sale.group_pos_manager'))
        self.assertEqual(self.env['pos.config'].browse(54).with_user(self.user).read(['name'])[0]['id'],54)

    def test_cashier_cannot_move_order_or_session_to_weaker_box(self):
        other = self.env['pos.config'].browse(54)
        other.write({'cashier_employee_ids':[Command.link(self.employee.id)],'enable_pos_restaurant_restiction':False})
        order = self.saved_order()
        self.denied(lambda: order.with_user(self.user).write({'config_id':54}))
        self.denied(lambda: self.session.with_user(self.user).write({'config_id':54}))

    def test_order_direct_unlink_with_one_valid_grant(self):
        order = self.saved_order()
        self.otp.write({'action_type':'order_deleted','receipt_number':order.uuid,'operation_payload':False})
        self.assertTrue(self.validate(action_type='order_deleted',receipt_number=order.uuid)['approved'])
        order.with_user(self.user).unlink()
        self.assertFalse(order.exists())

    def test_closing_email_displays_bound_payment_amounts(self):
        self.otp.unlink()
        self.config.write({'manager_approval_email':'qa@example.invalid','otp_delivery_method':'email'})
        with patch.object(type(self.env['mail.template']), 'send_mail', return_value=999) as send:
            result = self.model.action_request_otp(dict(config_id=53,session_id=self.session.id,
                cashier_id=self.employee.id,action_type='session_close',operation_payload=self.close_payload))
            self.assertTrue(result['success'])
            html = send.call_args.kwargs['email_values']['body_html']
            self.assertTrue('Importes contados' in html)
            self.assertTrue(self.config.payment_method_ids[0].name in html)
            self.assertTrue('0.00' in html)

    def test_cashier_can_open_assigned_box_with_native_defaults(self):
        self.env['pos.config'].browse(54).write({'cashier_employee_ids':[Command.link(self.employee.id)]})
        session = self.env['pos.session'].with_user(self.user).create({'config_id':54})
        self.assertEqual(session.config_id.id,54)
        self.assertEqual(session.state,'opening_control')

    def test_session_creation_rejects_forged_company(self):
        self.denied(lambda: self.env['pos.session'].with_user(self.user).create({'config_id':53,'company_id':5}))

if __name__ == '__main__':
    unittest.main(verbosity=2)

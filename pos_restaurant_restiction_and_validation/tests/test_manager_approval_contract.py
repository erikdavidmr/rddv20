from odoo.tests.common import TransactionCase
from pathlib import Path


class TestManagerApprovalContract(TransactionCase):

    def test_restriction_settings_and_audit_fields_remain_available(self):
        config_fields = {
            "enable_pos_restaurant_restiction", "enable_restriction_on_orderline_delete",
            "enable_restriction_on_order_delete", "enable_restriction_on_session_close",
        }
        self.assertTrue(config_fields <= set(self.env["pos.config"]._fields))
        audit_fields = {"session_id", "manager_approved", "cashier", "state", "receipt_number", "order_number", "company_id"}
        self.assertTrue(audit_fields <= set(self.env["manager.approval"]._fields))
        setting_fields = {
            "is_pos_restaurant_restiction", "is_restriction_on_orderline_delete",
            "is_restriction_on_order_delete", "is_restriction_on_session_close",
        }
        self.assertTrue(setting_fields <= set(self.env["res.config.settings"]._fields))

    def test_approval_records_are_read_only_for_managers_and_unavailable_to_cashiers(self):
        for xmlid, group in [('access_pos_manager_approval_m', 'point_of_sale.group_pos_manager'),
                             ('access_pos_manager_approval_u', 'base.group_system'),
                             ('access_pos_approval_otp_user', 'base.group_system'),
                             ('access_pos_approval_otp_mgr', 'base.group_system')]:
            access = self.env.ref(f'pos_restaurant_restiction_and_validation.{xmlid}')
            self.assertEqual(access.group_id, self.env.ref(group))
            self.assertEqual(access.operation, 'r')

    def test_pos_scripts_import_the_odoo_20_component_modules(self):
        addon = Path(__file__).parents[1]
        expected = {
            "static/src/app/decrease_quantity_by_manager.js": (
                "@point_of_sale/app/components/popups/number_popup/number_popup",
                "@point_of_sale/app/utils/make_awaitable_dialog",
            ),
            "static/src/app/delete_by_manager.js": (
                "@point_of_sale/app/components/popups/number_popup/number_popup",
                "@point_of_sale/app/utils/make_awaitable_dialog",
            ),
            "static/src/app/session_close_by_manager.js": (
                "@point_of_sale/app/components/popups/closing_popup/closing_popup",
            ),
        }
        for relative_path, imports in expected.items():
            source = (addon / relative_path).read_text()
            for module in imports:
                self.assertIn(module, source, f"{relative_path} must import {module}")

    def test_orderline_restrictions_use_odoo_20_pos_apis(self):
        addon = Path(__file__).parents[1]
        source = (addon / "static/src/app/decrease_quantity_by_manager.js").read_text()
        for api in ("this.pos.getOrder()", "getSelectedOrderline()", "getProduct()", "getOrderlines()"):
            self.assertIn(api, source)
        for legacy_api in ("get_order()", "get_selected_orderline()", "get_product()", "get_orderlines()"):
            self.assertNotIn(legacy_api, source)

    def test_all_frontend_authorizations_are_validated_on_server(self):
        addon = Path(__file__).parents[1]
        for name in ('decrease_quantity_by_manager', 'delete_by_manager', 'session_close_by_manager'):
            source = (addon / f'static/src/app/{name}.js').read_text()
            self.assertIn('"validate_approval"', source)
            self.assertNotIn('"getting_all_data"', source)
            self.assertNotIn('Sha1.hash(', source)

    def test_authorization_popup_declares_owl_3_props_schema(self):
        addon = Path(__file__).parents[1]
        source = (addon / "static/src/screens/popUps/deny_popUp.js").read_text()
        self.assertIn('import { Component, useProps, t } from "@odoo/owl";', source)
        self.assertIn("props = useProps({", source)
        self.assertIn("confirmText: t.string().optional(", source)
        self.assertIn("body: t.string().optional(", source)
        self.assertIn("getPayload: t.function()", source)
        self.assertIn("close: t.function()", source)
        self.assertNotIn("static defaultProps", source)
        template = (addon / "static/src/screens/popUps/deny_popUp.xml").read_text()
        self.assertIn('title="this.props.title"', template)
        self.assertIn('t-esc="this.props.body"', template)
        self.assertNotIn('props.title', template.replace('this.props.title', ''))

    def test_session_authorization_dialog_uses_owl_3_props_and_template_context(self):
        addon = Path(__file__).parents[1]
        source = (addon / "static/src/app/session_close_by_manager.js").read_text()
        self.assertIn("import { Component, proxy, useProps, t, xml } from \"@odoo/owl\";", source)
        self.assertNotIn("static props =", source)
        self.assertIn("props = useProps({", source)
        self.assertIn('this.props.managers', source)
        self.assertIn('t-model.proxy="this.state.pin"', source)

    def test_cashiers_can_reach_manager_gated_session_close(self):
        addon = Path(__file__).parents[1]
        source = (addon / "static/src/app/session_close_by_manager.js").read_text()
        self.assertIn(
            'import { PosAccessRightPlugin } from "@point_of_sale/app/plugins/access_right_plugin";',
            source,
        )
        self.assertIn("get canCloseSession()", source)
        self.assertIn("this.config.enable_restriction_on_session_close", source)
        self.assertIn('this.hasEmployeeRole(["cashier", "manager"])', source)

    def test_session_close_restriction_flag_is_loaded_into_pos_config(self):
        fields = self.env["pos.config"]._load_pos_data_fields(self.env["pos.config"])
        self.assertIn("enable_restriction_on_session_close", fields)

    def test_rdd_close_popup_template_uses_owl_3_component_context(self):
        addon_root = Path(__file__).parents[2]
        template = (
            addon_root / "rdd_module/static/src/app/navbar/closing_popup/closing_popup.xml"
        ).read_text()
        for legacy_expression in (
            't-if="pos.config.',
            't-if="props.',
            't-esc="props.',
            't-model="state.',
            't-on-click="confirm"',
            't-on-click="cancel"',
            't-on-click="openDetailsPopup"',
        ):
            self.assertNotIn(legacy_expression, template)
        self.assertIn('t-if="this.pos.config.cash_control"', template)
        self.assertIn('t-if="this.props.opening_notes"', template)
        self.assertIn('t-model.proxy="this.state.notes"', template)

    def test_session_close_requires_server_validation_result(self):
        source = (Path(__file__).parents[1] / 'static/src/app/session_close_by_manager.js').read_text()
        self.assertIn('serverValidated: true', source)
        self.assertIn('result?.serverValidated === true', source)
        self.assertIn('if (!approvalRegistered)', source)

    def test_single_ticket_setting_and_pos_loading(self):
        field = self.env['pos.config']._fields.get('active_ticket_policy')
        self.assertIsNotNone(field)
        self.assertEqual(dict(field.selection), {'one':'Un ticket activo','unlimited':'Ilimitado'})
        self.assertEqual(self.env['pos.config'].default_get(['active_ticket_policy'])['active_ticket_policy'],'one')
        self.assertIn('active_ticket_policy', self.env['pos.config']._load_pos_data_fields(self.env['pos.config']))
        setting = self.env['res.config.settings']._fields['pos_active_ticket_policy']
        self.assertEqual(setting.related,'pos_config_id.active_ticket_policy')
        self.assertIn('active_ticket_policy',self.env.ref('pos_restaurant_restiction_and_validation.pos_index_single_ticket_policy').arch_db)

from datetime import timedelta
from odoo import fields, models, _
from odoo.exceptions import AccessError

# JSON/RPC context cannot reproduce this object identity.
_APPROVED_CLOSE = object()


class PosSession(models.Model):
    _inherit = 'pos.session'

    def _consume_close_approval(self, payment_method_closing=None):
        self.check_access('write')
        for session in self:
            config = session.config_id
            if (self.env.su or self.env.user.has_group('point_of_sale.group_pos_manager') or self.env.user.has_group('base.group_system')
                    or not config.enable_pos_restaurant_restiction
                    or not config.enable_restriction_on_session_close):
                continue
            payload = self.env['pos.approval.otp']._closing_payload(config, payment_method_closing)
            session.lock_for_update()
            approval = self.env['manager.approval'].sudo().search([
                ('session_id', '=', session.id), ('requested_by', '=', self.env.uid),
                ('state', '=', 'session_close'), ('consumed', '=', False),
                ('create_date', '>=', fields.Datetime.now() - timedelta(minutes=5)),
            ], limit=1, order='id desc')
            if not approval or approval.operation_payload != payload:
                raise AccessError(_("El cierre requiere autorización de gerencia para este usuario y caja."))
            approval.consumed = True

    def close_session_from_ui(self, payment_method_closing=None):
        self._consume_close_approval(payment_method_closing)
        return super(PosSession, self.with_context(_rdd_close_guard=_APPROVED_CLOSE)).close_session_from_ui(payment_method_closing or {})

    def write(self, vals):
        if vals.get('state') == 'closed' and self.env.context.get('_rdd_close_guard') is not _APPROVED_CLOSE:
            if not self.env.su and not (self.env.user.has_group('point_of_sale.group_pos_manager') or self.env.user.has_group('base.group_system')):
                raise AccessError(_("Utilice el proceso de cierre autorizado; no cambie el estado directamente."))
        return super().write(vals)

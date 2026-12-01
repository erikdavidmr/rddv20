from datetime import timedelta
from odoo import api, fields, models, _
from odoo.exceptions import AccessError

_APPROVED_ORDER = object()


class PosOrder(models.Model):
    _inherit = 'pos.order'

    def _consume_restriction_approval(self, action, line_uuid=None, target_quantity=None):
        self.check_access('write')
        for order in self:
            guarded = self.env.context.get('_rdd_order_guard')
            if guarded and isinstance(guarded, tuple) and guarded[0] is _APPROVED_ORDER and order.id in guarded[1]:
                continue
            config = order.session_id.config_id
            enabled = (config.enable_restriction_on_order_delete if action == 'order_deleted'
                       else config.enable_restriction_on_orderline_delete)
            if self.env.su or self.env.user.has_group('point_of_sale.group_pos_manager') or self.env.user.has_group('base.group_system') or not config.enable_pos_restaurant_restiction or not enabled:
                continue
            order.session_id.lock_for_update()
            approval = self.env['manager.approval'].sudo().search([
                ('session_id', '=', order.session_id.id), ('requested_by', '=', self.env.uid),
                ('state', '=', action), ('receipt_number', '=', order.uuid), ('consumed', '=', False),
                ('create_date', '>=', fields.Datetime.now() - timedelta(minutes=5)),
            ], limit=1, order='id desc')
            if not approval or (action == 'orderline_deleted' and ((approval.operation_payload or {}).get('line_uuid') != line_uuid or (approval.operation_payload or {}).get('target_quantity') != target_quantity)):
                raise AccessError(_("La operación sobre el ticket requiere autorización de gerencia."))
            approval.consumed = True

    def unlink(self):
        self._consume_restriction_approval('order_deleted')
        return super(PosOrder, self.with_context(_rdd_order_guard=(_APPROVED_ORDER, frozenset(self.ids)))).unlink()

    def write(self, vals):
        if not self.env.su and not (self.env.user.has_group('point_of_sale.group_pos_manager') or self.env.user.has_group('base.group_system')):
            if any(field in vals and any(order[field].id != vals[field] for order in self) for field in ('config_id', 'session_id', 'company_id')):
                raise AccessError(_("No se puede mover un ticket guardado a otra caja, sesión o sucursal."))
            if 'uuid' in vals and any(order.uuid != vals['uuid'] for order in self):
                raise AccessError(_("No se puede cambiar la identidad del ticket."))
        if vals.get('state') == 'cancel':
            self.filtered(lambda order: order.state != 'cancel')._consume_restriction_approval('order_deleted')
        return super().write(vals)

    @api.model
    def remove_from_ui(self, server_ids):
        orders = self.browse(server_ids).exists()
        orders.check_access('write')
        orders._consume_restriction_approval('order_deleted')
        guarded = self.with_context(_rdd_order_guard=(_APPROVED_ORDER, frozenset(orders.ids)))
        return super(PosOrder, guarded).remove_from_ui(server_ids)


class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'

    def unlink(self):
        self.check_access('unlink')
        for line in self:
            line.order_id._consume_restriction_approval('orderline_deleted', line.uuid)
        return super().unlink()

    def write(self, vals):
        if not self.env.su and not (self.env.user.has_group('point_of_sale.group_pos_manager') or self.env.user.has_group('base.group_system')):
            if ('uuid' in vals and any(line.uuid != vals['uuid'] for line in self)) or ('order_id' in vals and any(line.order_id.id != vals['order_id'] for line in self)):
                raise AccessError(_("No se puede cambiar la identidad de la línea ni su ticket."))
        if 'qty' in vals:
            for line in self.filtered(lambda line: vals['qty'] < line.qty):
                line.order_id._consume_restriction_approval('orderline_deleted', line.uuid, vals['qty'])
        return super().write(vals)

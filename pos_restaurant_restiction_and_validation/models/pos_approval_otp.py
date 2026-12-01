# -*- coding: utf-8 -*-
#################################################################################
#
#   Copyright (c) 2016-Present Webkul Software Pvt. Ltd. (<https://webkul.com/>)
#   See LICENSE file for full copyright and licensing details.
#   License URL : <https://store.webkul.com/license.html/>
#
#################################################################################
import secrets
import math
import hashlib
from datetime import timedelta
import logging
from markupsafe import Markup

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

ACTION_TYPES = [
    ('orderline_deleted', 'Borrado de Línea'),
    ('order_deleted', 'Borrado de Orden'),
    ('session_close', 'Cierre de Sesión'),
]

class PosApprovalOtp(models.Model):
    _name = "pos.approval.otp"
    _description = "Código Temporal de Autorización POS (OTP)"
    _order = "id desc"

    code = fields.Char(string="Código OTP", size=8, required=True, index=True, readonly=True, groups="base.group_system")
    pos_config_id = fields.Many2one("pos.config", string="Punto de Venta", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one("res.company", string="Compañía", related="pos_config_id.company_id", store=True)
    session_id = fields.Many2one("pos.session", string="Sesión POS", required=True, ondelete="cascade", index=True)
    cashier_id = fields.Many2one("hr.employee", string="Cajero Solicitante")
    manager_id = fields.Many2one("hr.employee", string="Gerente Destinatario")
    recipient_email = fields.Char(string="Correo Notificado")
    action_type = fields.Selection(ACTION_TYPES, string="Acción Solicitada", required=True)
    details = fields.Text(string="Detalle de Operación")
    receipt_number = fields.Char(string="Número de Recibo")
    order_number = fields.Char(string="Número de Orden")
    expiration_date = fields.Datetime(string="Fecha de Expiración", required=True)
    is_used = fields.Boolean(string="Usado", default=False, readonly=True)
    used_date = fields.Datetime(string="Fecha de Uso", readonly=True)

    operation_payload = fields.Json(readonly=True)
    requested_by = fields.Many2one("res.users", required=True, default=lambda self: self.env.user, index=True)
    attempt_count = fields.Integer(default=0, readonly=True)

    operation_summary = fields.Text(compute='_compute_operation_summary')

    @api.depends('operation_payload', 'action_type')
    def _compute_operation_summary(self):
        for otp in self:
            lines = []
            if otp.action_type == 'session_close' and isinstance(otp.operation_payload, dict):
                for key, amount in otp.operation_payload.items():
                    method = self.env['pos.payment.method'].sudo().browse(int(key))
                    lines.append(f"{method.name}: {amount:.2f}")
            otp.operation_summary = '\n'.join(lines)

    def _approval_context(self, config_id, session_id, cashier_id, action_type):
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Se requiere acceso al punto de venta."))
        if action_type not in dict(ACTION_TYPES):
            raise AccessError(_("Acción de autorización inválida."))
        config = self.env['pos.config'].browse(config_id).exists()
        session = self.env['pos.session'].browse(session_id).exists()
        if not config or not session:
            raise AccessError(_("Caja o sesión inválida."))
        config.check_access('read')
        session.check_access('read')
        if (config.company_id not in self.env.user.company_ids
                or session.config_id != config or session.state not in ('opened', 'opening_control')
                or config.current_session_id != session):
            raise AccessError(_("La sesión no corresponde a una caja activa autorizada."))
        cashier = self.env['hr.employee'].sudo().browse(cashier_id).exists() if cashier_id else self.env['hr.employee']
        is_manager = self.env.user.has_group('point_of_sale.group_pos_manager')
        if not is_manager:
            if not cashier or cashier.user_id != self.env.user or cashier.company_id != config.company_id:
                raise AccessError(_("El cajero debe corresponder al usuario y sucursal autenticados."))
            allowed = config.sudo().cashier_employee_ids | config.sudo().restrictive_employee_ids | config.sudo().supervised_employee_ids
            if cashier not in allowed:
                raise AccessError(_("El empleado no está asignado a esta caja."))
        elif cashier and cashier.company_id != config.company_id:
            raise AccessError(_("El empleado pertenece a otra sucursal."))
        # Serialize issuance and validation, including two simultaneous uses of one code.
        session.lock_for_update()
        return config, session, cashier

    def _operation_payload(self, config, action, payload):
        if action == 'session_close':
            return self._closing_payload(config, payload)
        if action == 'orderline_deleted':
            if not isinstance(payload, dict) or not isinstance(payload.get('line_uuid'), str) or not 1 <= len(payload['line_uuid']) <= 80:
                raise AccessError(_("Se requiere el identificador de la línea a autorizar."))
            quantity = payload.get('target_quantity')
            if quantity is not None:
                if isinstance(quantity, bool) or not isinstance(quantity, (float, int)) or not math.isfinite(quantity):
                    raise AccessError(_("Cantidad de autorización inválida."))
                quantity = float(quantity)
            return {'line_uuid': payload['line_uuid'], 'target_quantity': quantity}
        return False

    def _closing_payload(self, config, payload):
        if not isinstance(payload, dict) or not payload or len(payload) > 50:
            raise AccessError(_("Se requiere el arqueo de cierre."))
        allowed = {str(i) for i in config.payment_method_ids.ids}
        result = {}
        for key, value in payload.items():
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise AccessError(_("Importe de cierre inválido.")) from None
            if str(key) not in allowed or not math.isfinite(number) or number < 0:
                raise AccessError(_("Método o importe de cierre inválido."))
            result[str(key)] = number
        return result

    @api.model
    def action_request_otp(self, vals):
        config, session, cashier = self._approval_context(
            vals.get('config_id'), vals.get('session_id'), vals.get('cashier_id'), vals.get('action_type'))
        action = vals['action_type']
        if action != 'session_close' and not vals.get('receipt_number'):
            raise AccessError(_("La autorización requiere el identificador del ticket."))
        payload = self._operation_payload(config, action, vals.get('operation_payload'))
        now = fields.Datetime.now()
        records = self.sudo().search([('session_id', '=', session.id), ('requested_by', '=', self.env.uid)], order='id desc')
        if records and records[0].create_date > now - timedelta(seconds=60):
            return {'success': False, 'message': _("Espere un minuto antes de solicitar otro código.")}
        manager = config.sudo().manager_approval_employee_id
        recipient = (config.manager_approval_email or manager.work_email or '').strip()
        if not recipient:
            return {'success': False, 'message': _("Configure el correo del gerente de esta caja.")}
        # WhatsApp remains outside this implementation. Never claim successful delivery through it.
        if config.otp_delivery_method == 'whatsapp':
            return {'success': False, 'message': _("Utilice correo electrónico para solicitar el código.")}
        minutes = min(max(config.otp_validity_minutes or 10, 1), 30)
        records.filtered(lambda r: not r.is_used).write({'is_used': True, 'code': 'REVOKED'})
        otp = self.sudo().create({
            'code': f"{secrets.randbelow(1000000):06d}", 'pos_config_id': config.id,
            'session_id': session.id, 'cashier_id': cashier.id, 'manager_id': manager.id,
            'requested_by': self.env.uid, 'recipient_email': recipient, 'action_type': action,
            'operation_payload': payload,
            'details': vals.get('details') or '', 'receipt_number': vals.get('receipt_number') or '',
            'order_number': str(vals.get('order_number') or ''),
            'expiration_date': now + timedelta(minutes=minutes),
        })
        template = config.sudo().otp_mail_template_id or self.env.ref(
            'pos_restaurant_restiction_and_validation.mail_template_pos_approval_otp', raise_if_not_found=False)
        if not template:
            otp.write({'is_used': True, 'code': 'REVOKED'})
            return {'success': False, 'message': _("Falta la plantilla de correo OTP.")}
        try:
            # The cashier must not own or be able to read the generated outgoing email.
            email_values = {'email_to': recipient, 'auto_delete': True}
            if otp.operation_summary:
                # Also append to existing/custom templates, without overwriting their stored body.
                body = template.with_user(1)._render_field('body_html', otp.ids)[otp.id]
                email_values['body_html'] = body + Markup('<p><strong>Importes contados que autoriza este código:</strong></p><pre>%s</pre>') % otp.operation_summary
            mail_id = template.with_user(1).send_mail(otp.id, force_send=True, raise_exception=True,
                email_values=email_values)
            if not mail_id:
                raise UserError(_("No se generó el correo."))
        except Exception:
            otp.write({'is_used': True, 'code': 'REVOKED'})
            _logger.warning("POS OTP delivery failed for config %s", config.id)
            return {'success': False, 'message': _("No se pudo enviar el código. No se autorizó la operación.")}
        parts = recipient.split('@')
        email = f"{parts[0][:1]}***@{parts[-1]}" if len(parts) == 2 else '***'
        return {'success': True, 'email': email, 'validity_minutes': minutes}

    def _record_approval(self, config, session, cashier, manager, action, receipt, order, is_otp, payload=False):
        self.env['manager.approval'].sudo().create({
            'session_id': session.id, 'cashier': cashier.id, 'manager_approved': manager.id,
            'state': action, 'receipt_number': receipt or '', 'order_number': str(order or ''),
            'is_otp': is_otp, 'otp_code': False, 'requested_by': self.env.uid, 'operation_payload': payload,
        })

    @api.model
    def validate_approval(self, config_id, session_id, entered_pin, action_type, details=None,
                          cashier_id=None, receipt_number=None, order_number=None, operation_payload=None):
        config, session, cashier = self._approval_context(config_id, session_id, cashier_id, action_type)
        if action_type != 'session_close' and not receipt_number:
            raise AccessError(_("La autorización requiere el identificador del ticket."))
        payload = self._operation_payload(config, action_type, operation_payload)
        pin = str(entered_pin or '').strip()
        now = fields.Datetime.now()
        failure = {'approved': False, 'message': _("PIN o código incorrecto, usado o expirado.")}
        otp = self.sudo().search([
            ('pos_config_id', '=', config.id), ('session_id', '=', session.id),
            ('requested_by', '=', self.env.uid), ('cashier_id', '=', cashier.id),
            ('is_used', '=', False), ('expiration_date', '>', now),
        ], limit=1, order='id desc')
        if otp:
            otp.invalidate_recordset()
            attempts_available = otp.attempt_count < 5
            if attempts_available:
                otp.attempt_count += 1
            bound = (otp.action_type == action_type and (otp.receipt_number or '') == (receipt_number or '')
                     and (otp.details or '') == (details or '')
                     and (otp.order_number or '') == str(order_number or '')
                     and (otp.operation_payload or False) == payload)
            if attempts_available and bound and secrets.compare_digest(otp.code.encode(), pin.encode()):
                manager = otp.manager_id
                otp.write({'is_used': True, 'used_date': now, 'code': 'CONSUMED'})
                self._record_approval(config, session, cashier, manager, action_type, receipt_number, order_number, True, payload)
                return {'approved': True, 'is_otp': True, 'manager_id': manager.id,
                        'manager_name': manager.name or _("Gerente remoto")}
        # Preserve the existing permanent PIN mechanism; always validate on the server.
        hashed = hashlib.sha1(pin.encode('utf-8')).hexdigest()
        managers = config.sudo().manager_employee_ids.filtered(lambda m: m.pin and m.pin in (pin, hashed))
        if not managers:
            managers = self.env['hr.employee'].sudo().search([
                ('company_id', '=', config.company_id.id), '|', ('pin', '=', pin), ('pin', '=', hashed),
            ]).filtered(lambda m: m.pin and m.user_id and m.user_id.has_group('point_of_sale.group_pos_manager'))
        if pin and managers:
            manager = managers[0]
            self._record_approval(config, session, cashier, manager, action_type, receipt_number, order_number, False, payload)
            return {'approved': True, 'is_otp': False, 'manager_id': manager.id, 'manager_name': manager.name}
        return failure

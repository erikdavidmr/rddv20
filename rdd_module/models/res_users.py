from odoo import models, fields, _


class InheritsResUsers(models.Model):
    _inherit = 'res.users'

    user_warehouse = fields.Many2many('stock.warehouse', string="Asignación de almacén")

    rdd_allowed_pos_ids = fields.Many2many('pos.config', compute='_compute_rdd_allowed_pos_ids', compute_sudo=True)

    def _compute_rdd_allowed_pos_ids(self):
        for user in self:
            employees = self.env['hr.employee'].sudo().search([('user_id', '=', user.id), ('company_id', 'in', user.company_ids.ids)])
            user.rdd_allowed_pos_ids = self.env['pos.config'].sudo().search([
                ('company_id', 'in', user.company_ids.ids), '|', '|', '|',
                ('cashier_employee_ids', 'in', employees.ids), ('restrictive_employee_ids', 'in', employees.ids),
                ('supervised_employee_ids', 'in', employees.ids), ('manager_employee_ids', 'in', employees.ids),
            ]) if employees else self.env['pos.config']

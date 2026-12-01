"""Targeted configuration, run in Odoo Python. Never changes passwords or PINs.
Usage: python configure_cashiers.py snapshot|apply|verify /path/private-snapshot.json
Only existing demonstration accounts 12/13 are in scope. No session or sale is created.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import odoo
from odoo import api, SUPERUSER_ID, Command
from odoo.modules.registry import Registry

DB = 'rddv20v1_20'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def immutable_state(env, employee_ids=None):
    employees = env['hr.employee'].browse(employee_ids) if employee_ids is not None else env['hr.employee'].search([])
    env.cr.execute('SELECT id, password FROM res_users WHERE id IN (5,6,12,13) ORDER BY id')
    passwords = digest(env.cr.fetchall())
    tiers = env['rdd.product.price.tier'].search([('product_tmpl_id', 'in', [5862,5863,5864,5865])], order='id')
    env.cr.execute('SELECT id, session_id, state, amount_total FROM pos_order ORDER BY id')
    orders = digest(env.cr.fetchall())
    admins = env['res.users'].browse([5,6]).read(['company_id','company_ids','group_ids'])
    return {'employee_ids': employees.ids, 'pins': digest([(e.id,e.pin) for e in employees]),
            'passwords': passwords, 'prices': digest(tiers.read(['product_tmpl_id','pricelist_id','min_quantity','price'])),
            'orders': orders, 'admins': json.loads(json.dumps(admins))}


def main():
    phase, filename = sys.argv[1:]
    assert phase in ('snapshot','apply','verify')
    odoo.tools.config.parse_config(['-c','/etc/odoo/odoo.conf'])
    with Registry(DB).cursor() as cr:
        env = api.Environment(cr, SUPERUSER_ID, {})
        path = Path(filename)
        if phase == 'snapshot':
            before = immutable_state(env)
            before['users'] = env['res.users'].browse([12,13]).read(['name','company_id','company_ids','group_ids'])
            before['boxes'] = env['pos.config'].search([('company_id','in',[5,6])]).read([
                'module_pos_hr','cashier_employee_ids','manager_employee_ids','restrictive_employee_ids','supervised_employee_ids'])
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd,'w') as f: json.dump(before,f,default=str,indent=2)
            print('Snapshot saved; no configuration changed')
            return
        before = json.loads(path.read_text())
        if phase == 'apply':
            for uid, company_id, default_box, expected_name in [(12,6,53,'Usuario San Juan'),(13,5,45,'Usuario Islas')]:
                user = env['res.users'].browse(uid)
                assert user.name == expected_name and not user.has_group('base.group_system'), 'Unexpected account; stop'
                user.write({'company_id': company_id, 'company_ids':[Command.set([company_id])],
                    'group_ids':[Command.set([env.ref('base.group_user').id,env.ref('point_of_sale.group_pos_user').id])]})
                employee = env['hr.employee'].search([('user_id','=',uid),('company_id','=',company_id)],limit=1)
                if not employee:
                    employee = env['hr.employee'].create({'name':user.name,'user_id':uid,'company_id':company_id})
                boxes = env['pos.config'].search([('company_id','=',company_id), '|','|','|',
                    ('cashier_employee_ids','in',employee.ids), ('manager_employee_ids','in',employee.ids),
                    ('restrictive_employee_ids','in',employee.ids), ('supervised_employee_ids','in',employee.ids)])
                boxes |= env['pos.config'].browse(default_box)
                for box in boxes:
                    box.write({'module_pos_hr':True, 'cashier_employee_ids':[Command.link(employee.id)],
                        'manager_employee_ids':[Command.unlink(employee.id)], 'restrictive_employee_ids':[Command.unlink(employee.id)],
                        'supervised_employee_ids':[Command.unlink(employee.id)]})
        after = immutable_state(env, before['employee_ids'])
        assert after == {k:before[k] for k in after}, 'Prices, orders, PINs, passwords or administrator rights changed; rollback'
        result = []
        for uid in [12,13]:
            user = env['res.users'].browse(uid)
            assert not user.has_group('point_of_sale.group_pos_manager') and not user.has_group('base.group_system')
            scoped = env['pos.config'].with_user(user).with_context(allowed_company_ids=user.company_ids.ids).search([])
            assert scoped and all(box.company_id == user.company_id for box in scoped)
            result.append({'uid':uid,'name':user.name,'company':user.company_id.id,'allowed_boxes':scoped.ids,'pos_manager':False,'system_admin':False})
        if phase == 'apply':
            cr.commit()
        print(json.dumps({'phase':phase,'users':result,'prices_orders_pins_passwords_admins_preserved':True},ensure_ascii=False))


if __name__ == '__main__':
    main()

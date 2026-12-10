import odoo
from odoo import api,SUPERUSER_ID
from odoo.modules.registry import Registry
odoo.tools.config.parse_config(['-c','/etc/odoo/odoo.conf']);odoo.addons.__path__=['/tmp/puc-stage-b',*odoo.addons.__path__]
with Registry('rddv20v1_tiers_test').cursor() as cr:
 assert cr.dbname=='rddv20v1_tiers_test'
 env=api.Environment(cr,SUPERUSER_ID,{})
 fields=env['ir.model.fields'].search([('name','ilike','puc'),('model','in',['product.template','product.product'])])
 assert fields and all(f.modules=='rdd_puc_retirement' for f in fields)
 assert not env['ir.module.module.dependency'].search([('name','=','rdd_puc_retirement'),('module_id.state','=','installed')])
 module=env['ir.module.module'].search([('name','=','rdd_puc_retirement')]);assert module.state=='installed'
 module.button_immediate_uninstall()
 print('QA_UNINSTALL_COMPLETE')

import json,os,odoo
from pathlib import Path
from odoo import api,SUPERUSER_ID
from odoo.modules.registry import Registry
odoo.tools.config.parse_config(['-c','/etc/odoo/odoo.conf']);odoo.addons.__path__=['/tmp/puc-stage-b',*odoo.addons.__path__]
with Registry('rddv20v1_tiers_test').cursor() as cr:
 assert cr.dbname=='rddv20v1_tiers_test';e=api.Environment(cr,SUPERUSER_ID,{'allowed_company_ids':[6]})
 old=json.loads(Path('/tmp/puc-qa-employees.json').read_text());hr=old.pop('_module_pos_hr',None);c=e['pos.config'].browse(53)
 c.write({n:[(6,0,v)] for n,v in old.items()})
 if hr is not None:c.module_pos_hr=hr
 for n,v in old.items():assert sorted(c[n].ids)==sorted(v)
 if hr is not None:assert c.module_pos_hr==hr
 order=e['pos.order'].search([('uuid','=','ec545e54-7633-4a63-89b2-626bd9ff0f4f')]);assert not order or order.state=='draft'
 if order:order.unlink()
 cr.commit();print('QA_FIXTURE_RESTORED_AND_DRAFT_REMOVED')

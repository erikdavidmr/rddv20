import os,json
from pathlib import Path
import odoo
from odoo import api,SUPERUSER_ID
from odoo.modules.registry import Registry
odoo.tools.config.parse_config(['-c','/etc/odoo/odoo.conf']);odoo.addons.__path__=['/tmp/puc-stage-b',*odoo.addons.__path__]
with Registry('rddv20v1_tiers_test').cursor() as cr:
 assert cr.dbname=='rddv20v1_tiers_test';e=api.Environment(cr,SUPERUSER_ID,{'allowed_company_ids':[6]});c=e['pos.config'].browse(53)
 names=['cashier_employee_ids','manager_employee_ids','restrictive_employee_ids','supervised_employee_ids'];path=Path('/tmp/puc-qa-employees.json')
 if os.environ.get('RESTORE'):
  old=json.loads(path.read_text());hr=old.pop('_module_pos_hr',None);c.write({n:[(6,0,v)] for n,v in old.items()})
  if hr is not None:c.module_pos_hr=hr
 elif os.environ.get('DISABLE_HR'):
  old=json.loads(path.read_text());old['_module_pos_hr']=c.module_pos_hr;path.write_text(json.dumps(old));c.module_pos_hr=False
 else:
  assert not path.exists(),'Fixture already applied'
  path.write_text(json.dumps({n:c[n].ids for n in names}))
  c.write({n:[(6,0,c[n].filtered(lambda emp:not emp.company_id or emp.company_id==c.company_id).ids)] for n in names})
 cr.commit();print('QA_EMPLOYEE_FIXTURE_OK')

"""Isolated-clone state and financial regression snapshots."""
import json,os,hashlib
from pathlib import Path
import odoo
from odoo import api,SUPERUSER_ID
from odoo.modules.registry import Registry
DB='rddv20v1_tiers_test'
odoo.tools.config.parse_config(['-c','/etc/odoo/odoo.conf']);odoo.addons.__path__=[os.environ['PUC_ADDONS'],*odoo.addons.__path__]
with Registry(DB).cursor() as cr:
 assert cr.dbname==DB
 env=api.Environment(cr,SUPERUSER_ID,{'allowed_company_ids':[6]})
 products=env['product.template'].browse([5862,5863,5864,5865]);stage=os.environ.get('PUC_STAGE','before')
 if stage=='prepare':
  products.action_import_price_tiers();products.action_sync_price_tiers();cr.commit()
  print('QA_PREPARED');raise SystemExit
 records=products.product_variant_id
 lists=env['product.pricelist'].browse([69,70,73,74,95])
 quotes=[(p.id,pl.id,q,pl._get_product_price(p,q)) for p in records for pl in lists for q in [.001,.01,.25,.5,1,3,8,20]]
 f4=[(p.id,pl.id,q,records.calculate_price_calculator(p.id,pl.id,quantity=q)) for p in records for pl in lists for q in [.25,1,3,8]]
 budgets=[(p.id,pl.id,records.calculate_price_calculator(p.id,pl.id,budget=200)) for p in records for pl in lists]
 data={'quotes':quotes,'f4':f4,'budgets':budgets,'catalog':products.read(['standard_price','list_price']),
 'cards':env['product.pricelist.item'].search([('pricelist_id','in',[73,74])],order='id').read(['base','base_pricelist_id','compute_price','price_discount']),
 'security':env['res.users'].browse([12,13]).read(['company_id','company_ids','group_ids']),
 'documents':{m:env[m].search_count([]) for m in ['product.template','product.product','pos.order','pos.order.line','account.move','stock.move','purchase.order']}}
 for p in records:
  for base,card in [(69,73),(70,74)]:
   for q in [.25,1,3,8]:
    a=env['product.pricelist'].browse(base)._get_product_price(p,q);b=env['product.pricelist'].browse(card)._get_product_price(p,q)
    assert abs(b-a*1.02)<1e-7
 data=json.loads(json.dumps(data,default=str));file=Path('/tmp/puc-qa-baseline.json')
 if stage=='before':file.write_text(json.dumps(data))
 else:assert data==json.loads(file.read_text()),'Prices/F4/budgets/catalog/security/documents changed'
 puc_fields=env['ir.model.fields'].search([('name','ilike','puc'),('model','in',['product.template','product.product'])])
 if puc_fields:
  cr.execute('SELECT id,puc_field,puc_multicompany,puc_edit,puc_multicompany_edit FROM product_template ORDER BY id');raw=json.dumps(cr.fetchall(),default=str)
  digest=hashlib.sha256(raw.encode()).hexdigest();f=Path('/tmp/puc-values-before.sha256')
  if stage=='before':f.write_text(digest)
  else:assert f.read_text()==digest,'PUC data changed during transfer'
 if stage=='after':
  assert not puc_fields
  assert env['ir.module.module'].search([('name','=','rdd_puc_retirement')]).state=='uninstalled'
  assert not env['ir.cron'].with_context(active_test=False).search([('code','ilike','puc')])
  assert not env['ir.ui.view'].with_context(active_test=False).search([('arch_db','ilike','puc_multicompany')])
 result={'stage':stage,'quotes':len(quotes),'f4':len(f4),'budgets':len(budgets),'documents':data['documents'],'puc_fields':puc_fields.read(['model','name','modules']),'module_states':env['ir.module.module'].search([('name','in',['rdd_module','rdd_pricelist_wizard','rdd_puc_retirement'])]).read(['name','state'])}
 print('QA_PROBE='+json.dumps(result,ensure_ascii=False));cr.rollback()

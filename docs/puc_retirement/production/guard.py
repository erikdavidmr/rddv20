"""Authorized production retirement guard. Does not write sales or accounting data."""
import os,json,hashlib
from pathlib import Path
import odoo
from odoo import api,SUPERUSER_ID
from odoo.modules.registry import Registry
DB='rddv20v1_20';mode=os.environ['PUC_MODE'];assert mode in ['before','after','uninstall','check_installed']
odoo.tools.config.parse_config(['-c','/etc/odoo/odoo.conf'])
if os.environ.get('PUC_ADDONS'):odoo.addons.__path__=[os.environ['PUC_ADDONS'],*odoo.addons.__path__]
backup=Path('/opt/puc-backup');snapshot=backup/'document_snapshot.json'
def digest(v):return hashlib.sha256(json.dumps(v,default=str,sort_keys=True).encode()).hexdigest()
with Registry(DB).cursor() as cr:
 assert cr.dbname==DB;e=api.Environment(cr,SUPERUSER_ID,{'allowed_company_ids':[6]})
 if mode=='uninstall':
  fs=e['ir.model.fields'].search([('model','in',['product.template','product.product']),('name','ilike','puc')]);assert fs and all(f.modules=='rdd_puc_retirement' for f in fs)
  assert not e['ir.module.module.dependency'].search([('name','=','rdd_puc_retirement'),('module_id.state','=','installed')])
  module=e['ir.module.module'].search([('name','=','rdd_puc_retirement')]);assert module.state=='installed';module.button_immediate_uninstall();print('PUC_UNINSTALLED');raise SystemExit
 cr.execute('SET TRANSACTION READ ONLY')
 old=json.loads(snapshot.read_text()) if mode!='before' else None
 if mode=='check_installed':
  fs=e['ir.model.fields'].search([('model','in',['product.template','product.product']),('name','ilike','puc')]);assert fs
  cr.execute('SELECT id,puc_field,puc_multicompany,puc_edit,puc_multicompany_edit FROM product_template ORDER BY id');assert digest(cr.fetchall())==old['puc_values_hash']
  print('TRANSFER_VALUES_PRESERVED');raise SystemExit
 names={'sale.order.line':['order_id','product_id','product_uom_qty','price_unit','discount','price_subtotal','price_tax','price_total'],
 'sale.order':['state','amount_untaxed','amount_tax','amount_total','currency_id','partner_id','pricelist_id'],
 'account.move.line':['move_id','product_id','quantity','price_unit','discount','price_subtotal','price_total','debit','credit','balance','amount_currency','amount_residual','amount_residual_currency'],
 'account.move':['state','move_type','amount_untaxed','amount_tax','amount_total','amount_residual','currency_id','partner_id'],
 'pos.order.line':['order_id','product_id','qty','price_unit','discount','price_subtotal','price_subtotal_incl'],
 'pos.order':['state','amount_paid','amount_total','amount_tax','amount_return','company_id','partner_id']}
 docs={}
 for model,fields in names.items():
  recs=e[model].with_context(active_test=False).search([],order='id');values=recs.read([f for f in fields if f in recs._fields]);docs[model]={'count':len(recs),'sha256':digest(values)}
 counts={m:e[m].with_context(active_test=False).search_count([]) for m in ['product.template','product.product','res.partner','stock.move','stock.quant','purchase.order']}
 cr.execute('SELECT id,standard_price FROM product_product ORDER BY id');costs=digest(cr.fetchall())
 cr.execute('SELECT id,list_price FROM product_template ORDER BY id');catalog=digest(cr.fetchall())
 if mode=='before':
  group=e.ref('rdd_module.rdd_product_puc_group',raise_if_not_found=False);excluded=group.ids if group else []
  cr.execute('SELECT id,puc_field,puc_multicompany,puc_edit,puc_multicompany_edit FROM product_template ORDER BY id');puc_hash=digest(cr.fetchall())
 else:excluded=old['excluded_puc_group_ids'];puc_hash=old['puc_values_hash']
 users=e['res.users'].with_context(active_test=False).search([],order='id')
 security=digest([(u.id,u.company_id.id,sorted(u.company_ids.ids),sorted(set(u.group_ids.ids)-set(excluded))) for u in users])
 state={'documents':docs,'counts':counts,'costs_hash':costs,'catalog_hash':catalog,'security_hash':security,'excluded_puc_group_ids':excluded,'puc_values_hash':puc_hash}
 if mode=='before':snapshot.write_text(json.dumps(state,indent=2));print('DOCUMENTS_SNAPSHOTTED='+json.dumps(docs));raise SystemExit
 assert state==old,'Document prices, costs, records or non-PUC permissions changed'
 fs=e['ir.model.fields'].search([('model','in',['product.template','product.product']),('name','ilike','puc')]);assert not fs
 assert not e['ir.cron'].with_context(active_test=False).search([('code','ilike','puc')])
 assert not e['ir.ui.view'].with_context(active_test=False).search([('arch_db','ilike','puc_multicompany')])
 cr.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name IN ('product_template','product_product') AND column_name ILIKE '%puc%'");assert not cr.fetchall()
 # Financial tests on transient in-memory orders: no create/write/payment.
 products=e['product.template'].browse([5862,5863,5864,5865]).product_variant_id;checks=0;f4=0
 session=e['pos.session'].search([('config_id','=',53)],limit=1);assert session
 totals={}
 for plid in [69,70,73,74,95]:
  pl=e['product.pricelist'].browse(plid);lines=[]
  for p in products:
   q=.25 if products._is_weight_product(p) else 3;quote=products.calculate_price_calculator(p.id,plid,quantity=q);f4+=1
   ruleid=pl._get_product_rule(p,q);rule=e['product.pricelist.item'].browse(ruleid)
   if rule.rdd_price_tier_id:
    tier=rule.rdd_price_tier_id;expected=p.with_company(tier.company_id).standard_price/(1-tier.margin_basis/100)
    assert abs(pl._get_product_price(p,q)-expected)<1e-7;checks+=1
   lines.append((0,0,{'product_id':p.id,'qty':q,'price_unit':quote['price_unit'],'tax_ids':[(6,0,p.taxes_id.ids)]}))
   products.calculate_price_calculator(p.id,plid,budget=200);f4+=1
  order=e['pos.order'].new({'session_id':session.id,'company_id':6,'pricelist_id':plid,'lines':lines});order._compute_prices();totals[plid]=order.amount_total
 for p in products:
  for base,card in [(69,73),(70,74)]:
   for q in [.25,1,3,8]:
    a=e['product.pricelist'].browse(base)._get_product_price(p,q);b=e['product.pricelist'].browse(card)._get_product_price(p,q);assert abs(b-a*1.02)<1e-7;checks+=1
 result={'database':DB,'documents_prices_preserved':docs,'counts_preserved':counts,'costs_and_catalog_preserved':True,'non_puc_permissions_preserved':True,'puc_fields_removed':True,'f4_checks':f4,'margin_and_card_checks':checks,'ticket_totals':totals,'module_states':e['ir.module.module'].search([('name','in',['rdd_module','rdd_pricelist_wizard','rdd_puc_retirement'])]).read(['name','state'])}
 (backup/'verification.json').write_text(json.dumps(result,indent=2,ensure_ascii=False));print('PRODUCTION_VERIFIED='+json.dumps(result,ensure_ascii=False));cr.rollback()

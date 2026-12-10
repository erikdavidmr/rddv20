import os,json
from pathlib import Path
import odoo
from odoo import api,SUPERUSER_ID,Command
from odoo.modules.registry import Registry
odoo.tools.config.parse_config(['-c','/etc/odoo/odoo.conf']);odoo.addons.__path__=[os.environ['PUC_ADDONS'],*odoo.addons.__path__]
with Registry('rddv20v1_tiers_test').cursor() as cr:
 assert cr.dbname=='rddv20v1_tiers_test'
 e=api.Environment(cr,SUPERUSER_ID,{'allowed_company_ids':[6]});ps=e['product.template'].browse([5862,5863,5864,5865]).product_variant_id
 session=e['pos.session'].search([('config_id','=',53)],limit=1);assert session
 results=[]
 for plid in [69,70,73,74,95]:
  pl=e['product.pricelist'].browse(plid);lines=[];f4sum=0
  for p in ps:
   qty=.25 if ps._is_weight_product(p) else 3
   quote=ps.calculate_price_calculator(p.id,plid,quantity=qty);f4sum+=quote['total_included']
   values={'product_id':p.id,'qty':qty,'price_unit':quote['price_unit'],'tax_ids':[(6,0,p.taxes_id.ids)]}
   order=e['pos.order'].new({'session_id':session.id,'company_id':6,'pricelist_id':plid,'lines':[Command.create(values)]})
   order._compute_prices();assert abs(order.amount_total-quote['total_included'])<.01001,(p.default_code,plid,order.amount_total,quote)
   results.append({'type':'single','product':p.default_code,'pricelist':plid,'total':order.amount_total})
   lines.append(Command.create(values))
  joint=e['pos.order'].new({'session_id':session.id,'company_id':6,'pricelist_id':plid,'lines':lines});joint._compute_prices()
  results.append({'type':'joint','pricelist':plid,'total':joint.amount_total,'sum_f4':f4sum})
 path=Path('/tmp/puc-tickets-before.json')
 if os.environ['PUC_STAGE']=='before':path.write_text(json.dumps(results))
 else:assert json.loads(path.read_text())==results
 print('TICKETS='+json.dumps(results));cr.rollback()

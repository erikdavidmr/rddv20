"""Import only the four new pilots. Default dry-run; --apply commits after checks."""
import os,sys,json,logging
import odoo
from odoo import api,SUPERUSER_ID
from odoo.modules.registry import Registry
odoo.tools.config.parse_config(['-c','/etc/odoo/odoo.conf'])
if os.environ.get('TIERS_ADDONS'):
    odoo.addons.__path__=[os.environ['TIERS_ADDONS'],*odoo.addons.__path__]
logging.getLogger('odoo.addons.rdd_module.models.pricelist').setLevel(logging.WARNING)
with Registry(os.environ.get('TIERS_DB','rddv20v1_tiers_test')).cursor() as cr:
    env=api.Environment(cr,SUPERUSER_ID,{'allowed_company_ids':[6]})
    products=env['product.template'].browse([5862,5863,5864,5865]).exists()
    assert len(products)==4 and all(p.default_code.startswith('PILOT-') and p.company_id.id==6 for p in products)
    lists=env['product.pricelist'].browse([69,70,73,74,95])
    fields=['pricelist_id','product_tmpl_id','product_id','min_quantity','compute_price','fixed_price','base','base_pricelist_id','price_discount','date_start','date_end','uom_id']
    domain=[('pricelist_id','in',lists.ids)]
    def snapshot():return env['product.pricelist.item'].search(domain,order='id').read(fields)
    before=snapshot()
    def prices():return [(p.id,pl.id,q,pl._get_product_price(p.product_variant_id,q)) for p in products for pl in lists for q in [.001,.01,.1,.249,.25,.499,.5,1,3,5,8,10,20]]
    price_before=prices()
    product_before=products.read(['list_price','standard_price'])
    products.action_import_price_tiers()
    products.action_import_price_tiers()
    assert before==snapshot(),'Se alteraron reglas previas'
    assert price_before==prices(),'Se alteraron precios efectivos'
    assert product_before==products.read(['list_price','standard_price']),'Se alteró costo o catálogo'
    tiers=products.price_tier_ids
    assert len(tiers)==30 and len(tiers.rule_ids)==30
    matrix=[{'code':p.default_code,'tiers':len(p.price_tier_ids),'cost_company_6':p.standard_price} for p in products]
    out={'mode':'apply' if '--apply' in sys.argv else 'dry-run','products':matrix,'tiers':len(tiers),'rules':len(tiers.rule_ids),'price_comparisons':len(price_before),'all_existing_rules_preserved':True,'all_costs_and_catalog_prices_preserved':True}
    if '--apply' in sys.argv:cr.commit()
    else:cr.rollback()
    print('PILOT_IMPORT='+json.dumps(out,ensure_ascii=False))

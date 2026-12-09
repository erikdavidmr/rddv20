"""QA-only dynamic-cost regression; all test transactions roll back."""
import os, unittest
import odoo
from odoo import api, SUPERUSER_ID
from odoo.modules.registry import Registry
from odoo.exceptions import UserError
odoo.tools.config.parse_config(['-c','/etc/odoo/odoo.conf'])
if os.environ.get('TIERS_ADDONS'):odoo.addons.__path__=[os.environ['TIERS_ADDONS'],*odoo.addons.__path__]
db=os.environ.get('TIERS_DB','rddv20v1_tiers_test');assert db.endswith('_test')
registry=Registry(db)
class CostMargin(unittest.TestCase):
 def setUp(self):
  self.cr=registry.cursor();self.addCleanup(self.cr.close);self.addCleanup(self.cr.rollback)
  self.env=api.Environment(self.cr,SUPERUSER_ID,{'allowed_company_ids':[6]})
  self.products=self.env['product.template'].browse([5862,5863,5864,5865])
  original=self.quotes();self.products.action_import_price_tiers()
  for k,v in self.quotes().items():self.assertAlmostEqual(v,original[k],places=7)
 def quotes(self):
  return {(p.id,pl,q):self.env['product.pricelist'].browse(pl)._get_product_price(p.product_variant_id,q) for p in self.products for pl in [69,70,73,74,95] for q in [.001,.01,.1,.249,.25,.499,.5,1,3,5,8,10,20]}
 def test_pilots_conversion_cost_and_card(self):
  before=self.quotes();cards=self.env['product.pricelist.item'].search([('pricelist_id','in',[73,74])]).read(['compute_price','base','base_pricelist_id','price_discount'])
  self.products.action_sync_price_tiers()
  for k,v in self.quotes().items():self.assertAlmostEqual(v,before[k],places=7)
  for t in self.products.price_tier_ids:
   self.assertEqual(t.rule_ids.compute_price,'markup');self.assertEqual(t.rule_ids.base,'standard_price')
  costs={p.id:p.standard_price for p in self.products}
  for p in self.products:p.standard_price*=1.1
  for k,v in self.quotes().items():
   product=self.products.browse(k[0]);base={73:69,74:70}.get(k[1],k[1])
   eligible=product.price_tier_ids.filtered(lambda t:t.pricelist_id.id==base and t.min_quantity<=k[2])
   factor=product.standard_price/costs[k[0]] if eligible else 1
   self.assertAlmostEqual(v,before[k]*factor,places=6,msg=str(k))
  for p in self.products:
   for base,card in [(69,73),(70,74)]:
    for q in [.01,.25,1,3,8,20]:
     b=self.env['product.pricelist'].browse(base)._get_product_price(p.product_variant_id,q)
     c=self.env['product.pricelist'].browse(card)._get_product_price(p.product_variant_id,q)
     self.assertAlmostEqual(c,b*1.02,places=7)
  self.assertEqual(cards,self.env['product.pricelist.item'].search([('pricelist_id','in',[73,74])]).read(['compute_price','base','base_pricelist_id','price_discount']))
 def test_sync_and_mass_preserve_dynamic_margin(self):
  p=self.products[0];p.action_sync_price_tiers();t=p.price_tier_ids[0];old=t.current_price;rate=t.margin;oldcost=p.standard_price
  p.standard_price*=1.1;p.action_sync_price_tiers()
  self.assertAlmostEqual(t.margin,rate);self.assertAlmostEqual(t.current_price,old*p.standard_price/oldcost)
  w=self.env['rdd.pricelist.mass.update.wizard'].create({'company_id':6,'scope':'products','product_ids':[(6,0,p.ids)],'percent':5,'rounding':'cent'})
  w.action_preview();w.action_apply()
  self.assertTrue(all(r.compute_price=='markup' for r in p.price_tier_ids.rule_ids))
  for line in w.line_ids:self.assertAlmostEqual(line.tier_id.current_price,line.new_price)
 def test_cost_change_invalidates_preview(self):
  p=self.products[0];p.action_sync_price_tiers()
  w=self.env['rdd.pricelist.mass.update.wizard'].create({'company_id':6,'product_ids':[(6,0,p.ids)],'percent':5,'rounding':'cent'})
  w.action_preview();p.standard_price*=1.1
  with self.assertRaises(UserError):w.action_apply()
if __name__=='__main__':unittest.main(verbosity=2)

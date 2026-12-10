"""Run in the Odoo container; every test rolls back. Never commits prices.
TIERS_DB defaults to the isolated validation clone.
"""
import os, unittest, logging
import odoo
from odoo import api, SUPERUSER_ID, Command
from odoo.exceptions import ValidationError, UserError, AccessError
from odoo.modules.registry import Registry
odoo.tools.config.parse_config(['-c','/etc/odoo/odoo.conf'])
if os.environ.get('TIERS_ADDONS'):
    odoo.addons.__path__=[os.environ['TIERS_ADDONS'],*odoo.addons.__path__]
logging.getLogger('odoo.addons.rdd_module.models.pricelist').setLevel(logging.WARNING)
registry=Registry(os.environ.get('TIERS_DB','rddv20v1_tiers_test'))

class TierRegression(unittest.TestCase):
    def setUp(self):
        self.cr=registry.cursor()
        self.addCleanup(self.cr.close)
        self.addCleanup(self.cr.rollback)
        self.env=api.Environment(self.cr,SUPERUSER_ID,{'allowed_company_ids':[6]})
        self.Tier=self.env['rdd.product.price.tier']
        self.Item=self.env['product.pricelist.item']
        self.p=self.env['product.template'].create({'name':'TEST tramos rollback','company_id':6,'standard_price':6,'uom_id':1,'tier_regular_pricelist_id':69})
    def tier(self,qty=1,price=10,pl=69,product=None):
        return self.Tier.create({'product_tmpl_id':(product or self.p).id,'company_id':6,'pricelist_id':pl,'min_quantity':qty,'price':price})
    def rules(self,product=None):
        return self.Item.search([('product_tmpl_id','=',(product or self.p).id),('rdd_price_tier_id','!=',False)])
    def test_four_steps_and_card_and_form_commands(self):
        self.p.write({'price_tier_ids':[Command.create({'company_id':6,'pricelist_id':69,'min_quantity':q,'price':v}) for q,v in [(1,10),(5,9),(10,8),(20,7)]]})
        for q,v in [(1,10),(4,10),(5,9),(9,9),(10,8),(19,8),(20,7),(30,7)]:
            self.assertAlmostEqual(self.env['product.pricelist'].browse(69)._get_product_price(self.p.product_variant_id,q),v)
            self.assertAlmostEqual(self.env['product.pricelist'].browse(73)._get_product_price(self.p.product_variant_id,q),v*1.02)
        self.assertEqual(self.p.list_price,10)
        self.p.action_sync_price_tiers();self.p.action_sync_price_tiers()
        self.assertEqual(len(self.rules()),4)
    def test_direct_edit_move_delete_and_last_tier(self):
        t=self.tier();old=self.rules().id
        t.write({'price':11,'min_quantity':5,'pricelist_id':70})
        self.assertEqual(self.rules().id,old)
        self.assertEqual((self.rules().compute_price,self.rules().min_quantity,self.rules().pricelist_id.id),('markup',5,70))
        self.assertAlmostEqual(self.env['product.pricelist'].browse(70)._get_product_price(self.p.product_variant_id,5),11)
        t.unlink();self.assertFalse(self.rules())
    def test_unowned_and_dated_rules_survive(self):
        rule=self.Item.create({'pricelist_id':69,'product_tmpl_id':self.p.id,'applied_on':'1_product','compute_price':'fixed','fixed_price':22,'min_quantity':2})
        t=self.tier();t.unlink()
        self.assertTrue(rule.exists());self.assertEqual(rule.fixed_price,22)
    def test_import_preserves_rules_and_is_idempotent(self):
        r=self.Item.create({'pricelist_id':69,'product_tmpl_id':self.p.id,'applied_on':'1_product','compute_price':'fixed','fixed_price':10.123456,'min_quantity':1})
        self.cr.execute('UPDATE product_pricelist_item SET fixed_price = %s WHERE id = %s', [10.123456, r.id])
        r.invalidate_recordset(['fixed_price'])
        self.p.action_import_price_tiers();self.p.action_import_price_tiers()
        self.assertEqual(len(self.p.price_tier_ids),1)
        self.assertEqual(self.rules().id,r.id);self.assertEqual(r.compute_price,'markup');self.assertAlmostEqual(self.env['product.pricelist'].browse(69)._get_product_price(self.p.product_variant_id,1),10.123456)
    def test_import_ambiguous_duplicates_rejected(self):
        for v in [10,11]: self.Item.create({'pricelist_id':69,'product_tmpl_id':self.p.id,'applied_on':'1_product','compute_price':'fixed','fixed_price':v,'min_quantity':1})
        with self.cr.savepoint(),self.assertRaises(UserError):self.p.action_import_price_tiers()
    def test_margin_uses_standard_cost_not_puc(self):
        if 'puc_multicompany' in self.p._fields:
            self.p.write({'puc_multicompany':900,'puc_field':800})
        t=self.tier(price=10)
        self.assertEqual(t.cost_price,6);self.assertAlmostEqual(t.margin,40)
        self.p.standard_price=7
        self.assertEqual(t.cost_price,7);self.assertAlmostEqual(t.margin,40)
        self.assertAlmostEqual(t.current_price,7/.6)
    def test_invalid_and_card_lists(self):
        for vals in [{'min_quantity':-1},{'price':-1},{'price':float('nan')},{'pricelist_id':73}]:
            with self.assertRaises((ValidationError,UserError)),self.cr.savepoint():
                self.tier().write(vals)
    def test_duplicate_constraint(self):
        self.tier()
        with self.assertRaises(Exception),self.cr.savepoint():self.tier()
    def test_native_deleted_recreated_on_sync(self):
        self.tier();self.rules().unlink();self.p.action_sync_price_tiers()
        self.assertEqual(len(self.rules()),1)
    def test_copy_has_independent_rules(self):
        self.tier();p2=self.p.copy({'name':'TEST tramos copia','standard_price':6})
        self.assertEqual(len(p2.price_tier_ids),1)
        self.assertNotEqual(self.rules().id,self.rules(p2).id)
    def mass(self,**vals):
        data={'company_id':6,'scope':'products','product_ids':[Command.set(self.p.ids)],'percent':5,'rounding':'half'};data.update(vals)
        return self.env['rdd.pricelist.mass.update.wizard'].create(data)
    def test_mass_preview_apply_and_stale_detection(self):
        t=self.tier(price=10.1);w=self.mass();w.action_preview()
        self.assertEqual(t.price,10.1);self.assertEqual(w.line_ids.new_price,10.5)
        w.action_apply();self.assertEqual(t.price,10.5);self.assertAlmostEqual(self.env['product.pricelist'].browse(69)._get_product_price(self.p.product_variant_id,1),10.5)
        w=self.mass();w.action_preview();t.price=12
        with self.assertRaises(UserError),self.cr.savepoint():w.action_apply()
    def test_mass_brand_category_and_list_filters(self):
        brand=self.env['rdd.product.brand'].create({'name':'TEST marca rollback'})
        self.p.rdd_brand_id=brand;self.tier(price=10);self.tier(price=20,pl=70)
        w=self.mass(scope='brand',brand_id=brand.id,pricelist_ids=[Command.set([70])],rounding='cent')
        w.action_preview();self.assertEqual(len(w.line_ids),1);w.action_apply()
        self.assertAlmostEqual(self.env['product.pricelist'].browse(70)._get_product_price(self.p.product_variant_id,1),21)
        self.assertAlmostEqual(self.env['product.pricelist'].browse(69)._get_product_price(self.p.product_variant_id,1),10)
    def test_real_pilot_four_steps_and_card_with_rollback(self):
        pilot=self.env['product.template'].browse(5865)
        pilot.action_import_price_tiers()
        pilot.price_tier_ids.filtered(lambda t:t.pricelist_id.id==69).unlink()
        for q,v in [(1,10),(5,9),(10,8),(20,7)]:self.tier(q,v,product=pilot)
        for q,v in [(1,10),(5,9),(10,8),(20,7)]:
            self.assertAlmostEqual(self.env['product.pricelist'].browse(69)._get_product_price(pilot.product_variant_id,q),v)
            self.assertAlmostEqual(self.env['product.pricelist'].browse(73)._get_product_price(pilot.product_variant_id,q),v*1.02)

    def test_read_only_user_cannot_change_tiers(self):
        t=self.tier()
        user=self.env['res.users'].create({'name':'TEST tier reader','login':'test-tier-reader-rollback','company_id':6,'company_ids':[Command.set([6])],'group_ids':[Command.set([self.env.ref('base.group_user').id])]})
        with self.assertRaises(AccessError),self.cr.savepoint():t.with_user(user).write({'price':1})

    def test_shared_product_cost_is_explicit_company(self):
        p=self.env['product.template'].create({'name':'TEST shared company cost','company_id':False})
        p.with_company(self.env['res.company'].browse(6)).standard_price=5
        p.with_company(self.env['res.company'].browse(1)).standard_price=15
        t=self.tier(price=20,product=p)
        self.assertAlmostEqual(t.margin,75)
        self.assertAlmostEqual(t.with_company(self.env['res.company'].browse(1)).margin,75)

    def test_move_into_unmanaged_rule_is_rejected(self):
        t=self.tier()
        other=self.Item.create({'pricelist_id':70,'product_tmpl_id':self.p.id,'applied_on':'1_product','min_quantity':5,'compute_price':'fixed','fixed_price':99})
        with self.assertRaises(UserError),self.cr.savepoint():t.write({'pricelist_id':70,'min_quantity':5})
        self.assertEqual(other.fixed_price,99)

    def test_deleted_tier_invalidates_mass_preview(self):
        self.tier();second=self.tier(qty=5,price=9)
        w=self.mass();w.action_preview();second.unlink()
        with self.assertRaises(UserError),self.cr.savepoint():w.action_apply()

    def test_regular_reference_converts_currency(self):
        foreign=self.env['res.currency'].search([('name','=','USD')],limit=1)
        foreign.active=True
        company=self.env['res.company'].browse(6)
        self.env['res.currency.rate'].create({'currency_id':foreign.id,'company_id':company.root_id.id,'name':__import__('datetime').date.today(),'rate':.05})
        pl=self.env['product.pricelist'].create({'name':'TEST foreign regular','currency_id':foreign.id})
        self.p.tier_regular_pricelist_id=pl
        t=self.tier(price=10,pl=pl.id)
        want=foreign._convert(10,self.p.currency_id,company,__import__('datetime').date.today(),round=False)
        self.assertNotAlmostEqual(want,10)
        self.assertAlmostEqual(self.p.list_price,want,places=2)

    def test_one_gram_threshold_is_preserved(self):
        self.p.uom_id=250
        t=self.tier(qty=.001,price=140.7)
        self.assertEqual(t.min_quantity,.001)
        self.assertEqual(self.rules().min_quantity,.001)
        w=self.mass();w.action_preview()
        self.assertEqual(w.line_ids.min_quantity,.001)

    def test_legacy_wizard_uses_tiers_and_standard_cost(self):
        if 'puc_multicompany' in self.p._fields:
            self.p.puc_multicompany=999
        w=self.env['rdd.pricelist.assign.wizard'].create({'product_tmpl_id':self.p.id,'regular_price':12,'apply_wholesale':True,'wholesale_price':10,'wholesale_min_qty':5,'target_pricelist_ids':[Command.set([69])]})
        self.assertEqual(w.cost_price,6);w.action_apply_prices()
        self.assertEqual(len(self.p.price_tier_ids),2);self.assertEqual(len(self.rules()),2)

if __name__=='__main__':unittest.main(verbosity=2)

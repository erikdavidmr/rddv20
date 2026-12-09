"""Run inside the Odoo container against the QA clone; all mutations roll back."""
import os
import unittest
from lxml import etree
import odoo
from odoo import api, SUPERUSER_ID
from odoo.exceptions import UserError, ValidationError
from odoo.modules.registry import Registry

odoo.tools.config.parse_config(['-c', '/etc/odoo/odoo.conf'])
if os.environ.get('TIERS_ADDONS'):
    odoo.addons.__path__ = [os.environ['TIERS_ADDONS'], *odoo.addons.__path__]
db = os.environ.get('TIERS_DB', 'rddv20v1_tiers_test')
assert db.endswith('_test'), 'Only isolated QA databases are allowed'
registry = Registry(db)


class MarginRegression(unittest.TestCase):
    def setUp(self):
        self.cr = registry.cursor()
        self.addCleanup(self.cr.close)
        self.addCleanup(self.cr.rollback)
        self.env = api.Environment(self.cr, SUPERUSER_ID, {'allowed_company_ids': [6]})
        self.Wizard = self.env['rdd.pricelist.assign.wizard']
        self.pilots = self.env['product.product'].search([
            ('default_code', 'in', ['PILOT-GOMLN-GNL', 'PILOT-GOMLN-PAQ',
                                  'PILOT-PALCOR-GNL', 'PILOT-PALCOR-PAQ'])])
        self.assertEqual(len(self.pilots), 4)

    def wizard(self, product, **extra):
        return self.Wizard.create(dict(product_tmpl_id=product.product_tmpl_id.id,
            target_pricelist_ids=[(6, 0, [69])], apply_wholesale=False,
            regular_price=100, **extra))

    def test_pilot_margin_and_price_modes(self):
        for p in self.pilots:
            cost = p.standard_price
            self.assertGreater(cost, 0)
            w = self.wizard(p, pricing_mode='margin', regular_margin=20)
            self.assertAlmostEqual(w.regular_price, cost / .8, places=2)
            w.write({'pricing_mode': 'price', 'regular_price': cost / .85})
            self.assertAlmostEqual(w.regular_margin, 15, places=5)
            w.write({'pricing_mode': 'margin', 'regular_margin': 12})
            self.assertAlmostEqual(w.regular_price, cost / .88, places=2)

    def test_legacy_o18_formula_and_edge_margins(self):
        for p in self.pilots:
            for margin in [0, 6, 10, 12, 15, 20, 30, -10]:
                # Historical O18 code converted margin to price_markup this way.
                legacy_markup = (100 / (1 - margin / 100)) - 100
                expected = p.standard_price * (1 + legacy_markup / 100)
                w = self.wizard(p, pricing_mode='margin', regular_margin=margin)
                self.assertAlmostEqual(w.regular_price, expected, places=2)

    def test_onchange_both_directions(self):
        p = self.pilots[0]
        w = self.Wizard.new({'product_tmpl_id': p.product_tmpl_id.id,
            'pricing_mode': 'margin', 'regular_margin': 20, 'apply_wholesale': False})
        w._onchange_pricing()
        self.assertAlmostEqual(w.regular_price, p.standard_price / .8, places=2)
        w.pricing_mode = 'price'
        w.regular_price = p.standard_price / .9
        w._onchange_pricing()
        self.assertAlmostEqual(w.regular_margin, 10)

    def test_wholesale_promotion_and_application(self):
        p = self.pilots[0]
        w = self.wizard(p, pricing_mode='margin', regular_margin=20)
        w.write({'apply_wholesale': True, 'wholesale_margin': 15, 'wholesale_min_qty': 3,
            'apply_promo': True, 'promo_margin': 10, 'promo_pricelist_ids': [(6, 0, [70])]})
        self.assertAlmostEqual(w.wholesale_price, p.standard_price / .85, places=2)
        self.assertAlmostEqual(w.promo_price, p.standard_price / .9, places=2)
        w.action_apply_prices()
        self.assertAlmostEqual(
            self.env['product.pricelist'].browse(73)._get_product_price(p, 1),
            w.regular_price * 1.02, places=2)
        for pl, qty, divisor in [(69, 1, .8), (69, 3, .85), (70, 1, .9)]:
            tier = self.env['rdd.product.price.tier'].search([
                ('product_tmpl_id', '=', p.product_tmpl_id.id),
                ('pricelist_id', '=', pl), ('min_quantity', '=', qty)])
            self.assertEqual(len(tier), 1)
            self.assertAlmostEqual(tier.price, p.standard_price / divisor, places=2)

    def test_invalid_margin(self):
        for margin in [100, 105, float('nan'), float('inf')]:
            with self.cr.savepoint(), self.assertRaises((UserError, ValidationError)):
                self.wizard(self.pilots[0], pricing_mode='margin', regular_margin=margin)

    def test_zero_cost_margin_is_rejected(self):
        p = self.pilots[0]
        p.standard_price = 0
        with self.assertRaises((UserError, ValidationError)):
            self.wizard(p, pricing_mode='margin', regular_margin=20)

    def test_margin_view_is_not_scaled_again(self):
        view = self.env.ref('rdd_pricelist_wizard.view_rdd_pricelist_assign_wizard_form')
        root = etree.fromstring(view.arch_db.encode())
        self.assertFalse(root.xpath("//field[contains(@name, 'margin')][@widget='percentage']"))
        self.assertTrue(root.xpath("//field[@name='pricing_mode']"))


if __name__ == '__main__':
    unittest.main(verbosity=2)

"""Run with the Odoo container Python; reads pilots, rolls back all changes.
F4_ADDONS can point at a candidate addons directory for predeployment validation.
"""
import json
import logging
import os
import unittest
import odoo
from odoo import api, SUPERUSER_ID
from odoo.modules.registry import Registry
from odoo.tools import float_round

odoo.tools.config.parse_config(['-c', '/etc/odoo/odoo.conf'])
if os.environ.get('F4_ADDONS'):
    odoo.addons.__path__ = [os.environ['F4_ADDONS'], *odoo.addons.__path__]
logging.getLogger('odoo.addons.rdd_module.models.pricelist').setLevel(logging.WARNING)
REGISTRY = Registry('rddv20v1_20')


class PilotCalculatorRegression(unittest.TestCase):
    def setUp(self):
        self.cr = REGISTRY.cursor()
        self.cr.execute('SET TRANSACTION READ ONLY')
        self.env = api.Environment(self.cr, SUPERUSER_ID, {'allowed_company_ids': [6]})
        self.model = self.env['product.product']
        self.products = self.model.search([('default_code', 'in', ['PILOT-GOMLN-GNL', 'PILOT-GOMLN-PAQ', 'PILOT-PALCOR-GNL', 'PILOT-PALCOR-PAQ'])])
        self.assertEqual(len(self.products), 4)

    def tearDown(self):
        self.cr.rollback()
        self.cr.close()

    def pos_total(self, env, p, currency, qty, price, taxes=None):
        # Independent oracle: the accounting pipeline mirrored by POS JS, not
        # compute_all (the legacy API that caused the one-cent regression).
        Tax = env['account.tax']
        line = Tax._prepare_base_line_for_taxes_computation(
            None, currency_id=currency, product_id=p, product_uom_id=p.uom_id,
            tax_ids=p.taxes_id if taxes is None else taxes,
            price_unit=price, quantity=qty, rate=1.0,
        )
        Tax._add_tax_details_in_base_lines([line], env.company)
        Tax._round_base_lines_tax_details([line], env.company)
        return currency.round(Tax._get_tax_totals_summary([line], currency, env.company)['total_amount_currency'])

    def total(self, p, pl, qty):
        price = float_round(pl._get_product_price(p, qty), precision_digits=self.env['decimal.precision'].precision_get('Product Price'))
        return self.pos_total(self.env, p, pl.currency_id, qty, price)

    def quote(self, p, pl, **kw):
        return self.model.calculate_price_calculator(p.id, pl.id, **kw)

    def test_quick_weights_respect_quantity(self):
        for p in self.products.filtered(lambda p: p.default_code.endswith('GNL')):
            for pl in self.env['product.pricelist'].browse([69, 70, 73, 74, 95]):
                info = self.model.get_price_calculator_product_by_id(p.id, pl.id)
                for quick in info['quick_weights']:
                    with self.subTest(code=p.default_code, pl=pl.id, qty=quick['qty']):
                        self.assertAlmostEqual(quick['price'], self.total(p, pl, quick['qty']), places=2)

    def test_quantity_boundaries(self):
        for p in self.products:
            quantities = [.001, .009, .01, .1, .249, .25, .251, .499, .5, .501, 1, 2] if p.default_code.endswith('GNL') else [1, 2, 3, 7, 8, 9, 20]
            for pl in self.env['product.pricelist'].browse([69, 70, 73, 74, 95]):
                for qty in quantities:
                    with self.subTest(code=p.default_code, pl=pl.id, qty=qty):
                        q = self.quote(p, pl, quantity=qty)
                        self.assertEqual(q['quantity'], qty)
                        self.assertAlmostEqual(q['total_included'], self.total(p, pl, qty), places=2)
                        self.assertAlmostEqual(q['price_unit'], float_round(pl._get_product_price(p, qty), precision_digits=self.env['decimal.precision'].precision_get('Product Price')), places=6)

    def test_budget_maximum_against_exhaustive_oracle(self):
        for p in self.products:
            weight = p.default_code.endswith('GNL')
            step = .001 if weight else 1
            max_tick = 1300 if weight else 24
            for pl in self.env['product.pricelist'].browse([69, 70, 73, 74, 95]):
                oracle = [(n, self.total(p, pl, round(n*step, 3))) for n in range(1, max_tick+1)]
                budgets = [0, .01, 10, 26, 29, 35, 50, 100] if weight else [0, 1, 90, 260, 710, 1000]
                # Include exact rounded totals immediately before/at/after a discount.
                ticks = [249, 250, 251, 499, 500, 501] if weight else [2, 3, 7, 8]
                budgets += [dict(oracle)[n] for n in ticks]
                for budget in budgets:
                    affordable = [n for n, total in oracle if total <= budget + 1e-8]
                    want = round(max(affordable, default=0)*step, 3)
                    with self.subTest(code=p.default_code, pl=pl.id, budget=budget):
                        q = self.quote(p, pl, budget=budget)
                        self.assertEqual(q['quantity'], want)
                        self.assertLessEqual(q['total_included'], budget + 1e-8)
                        self.assertAlmostEqual(q['leftover'], round(budget-q['total_included'], 2), places=2)

    def test_fiscal_position_changes_quote_and_budget(self):
        # Disposable fixture: no production records or configuration are committed.
        with REGISTRY.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {'allowed_company_ids': [6]})
            dest = env['account.tax'].create({'name': 'F4 regression rollback 16%', 'amount': 16, 'company_id': 1, 'type_tax_use': 'sale', 'original_tax_ids': [(6, 0, [110])]})
            fp = env['account.fiscal.position'].create({'name': 'F4 regression rollback', 'company_id': 1, 'tax_ids': [(6, 0, dest.ids)]})
            p = env['product.product'].search([('default_code', '=', 'PILOT-GOMLN-GNL')])
            pl = env['product.pricelist'].browse(69)
            taxes = fp.map_tax(p.taxes_id)
            self.assertNotEqual(set(taxes.ids), set(p.taxes_id.ids))
            def total(q):
                return self.pos_total(env, p, pl.currency_id, q, float_round(pl._get_product_price(p, q), precision_digits=env['decimal.precision'].precision_get('Product Price')), taxes)
            quote = env['product.product'].calculate_price_calculator(p.id, pl.id, quantity=.1, fiscal_position_id=fp.id)
            self.assertAlmostEqual(quote['total_included'], total(.1), places=2)
            for budget in [20, 29, 35]:
                want = max([n for n in range(1, 501) if total(n/1000) <= budget], default=0)/1000
                quote = env['product.product'].calculate_price_calculator(p.id, pl.id, budget=budget, fiscal_position_id=fp.id)
                self.assertEqual(quote['quantity'], want)
            cr.rollback()

    def test_global_rounding_cent_and_budget_boundary(self):
        with REGISTRY.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {'allowed_company_ids': [6], 'tracking_disable': True})
            env.company.tax_calculation_rounding_method = 'round_globally'
            original = env['product.product'].search([('default_code', '=', 'PILOT-PALCOR-GNL')])
            tmpl = env['product.template'].create({
                'name': 'TEST F4 ROUNDING GRANEL rollback', 'default_code': 'TEST-F4-ROUNDING',
                'company_id': 6, 'uom_id': original.uom_id.id, 'available_in_pos': True,
                'to_weight': True, 'list_price': 107.75, 'taxes_id': [(6, 0, original.taxes_id.ids)],
            })
            p = tmpl.product_variant_id
            model = env['product.product']
            quote = model.calculate_price_calculator(p.id, quantity=.25)
            self.assertEqual(quote['price_unit'], 107.75)
            self.assertEqual(quote['total_excluded'], 26.94)
            self.assertEqual(self.pos_total(env, p, env.company.currency_id, .25, 107.75), 29.10)
            self.assertEqual(quote['total_included'], 29.10)
            info = model.get_price_calculator_product_by_id(p.id)
            self.assertEqual(next(w['price'] for w in info['quick_weights'] if w['grams'] == 250), 29.10)
            for budget, want in [(29.09, .249), (29.10, .25)]:
                q = model.calculate_price_calculator(p.id, budget=budget)
                self.assertEqual(q['quantity'], want)
                actual = self.pos_total(env, p, env.company.currency_id, want, 107.75)
                self.assertEqual(q['total_included'], actual)
                self.assertLessEqual(actual, budget)
                self.assertGreater(self.pos_total(env, p, env.company.currency_id, round(want+.001, 3), 107.75), budget)
            # Real post-5% PALCOR tiers: a budget below the 250g total
            # must use the more expensive lower tier, not a flat 107.75/kg.
            pl = env['product.pricelist'].create({'name': 'TEST F4 tier jump rollback', 'currency_id': env.company.currency_id.id})
            for minimum, price in [(0, 143.66), (.25, 107.75), (.5, 97.96)]:
                env['product.pricelist.item'].create({'pricelist_id': pl.id, 'applied_on': '1_product', 'product_tmpl_id': tmpl.id, 'min_quantity': minimum, 'compute_price': 'fixed', 'fixed_price': price})
            for budget, want_qty, want_total in [(29.09, .187, 29.01), (29.10, .25, 29.10)]:
                q = model.calculate_price_calculator(p.id, pl.id, budget=budget)
                self.assertEqual(q['quantity'], want_qty)
                self.assertEqual(q['total_included'], want_total)
                self.assertLessEqual(q['total_included'], budget)
            cr.rollback()

    def test_tax_rounding_policies_and_fractional_quantities(self):
        with REGISTRY.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {'allowed_company_ids': [6], 'tracking_disable': True})
            original = env['product.product'].search([('default_code', '=', 'PILOT-PALCOR-GNL')])
            tmpl = env['product.template'].create({'name': 'TEST F4 ROUNDING POLICIES GRANEL rollback', 'company_id': 6, 'uom_id': original.uom_id.id, 'available_in_pos': True, 'to_weight': True, 'list_price': 107.75, 'taxes_id': [(6, 0, original.taxes_id.ids)]})
            p = tmpl.product_variant_id
            pl = env['product.pricelist'].create({'name': 'TEST F4 rounding base rollback', 'currency_id': env.company.currency_id.id})
            card = env['product.pricelist'].create({'name': 'TEST F4 rounding card rollback', 'currency_id': env.company.currency_id.id})
            env['product.pricelist.item'].create({'pricelist_id': card.id, 'applied_on': '3_global', 'base': 'pricelist', 'base_pricelist_id': pl.id, 'compute_price': 'discount', 'price_discount': -2})
            for policy in ['round_globally', 'round_per_line']:
                env.company.tax_calculation_rounding_method = policy
                for pricelist in [pl, card]:
                    for qty in [0, .001, .009, .01, .099, .1, .249, .25, .251, .499, .5, .501, 1, 3]:
                        with self.subTest(policy=policy, pl=pricelist.id, qty=qty):
                            price = float_round(pricelist._get_product_price(p, qty), precision_digits=env['decimal.precision'].precision_get('Product Price'))
                            want = self.pos_total(env, p, pricelist.currency_id, qty, price)
                            actual = env['product.product'].calculate_price_calculator(p.id, pricelist.id, quantity=qty)
                            self.assertEqual(actual['total_included'], want)
            cr.rollback()

    def test_invalid_inputs(self):
        p = self.products[0]
        pl = self.env['product.pricelist'].browse(69)
        from odoo.exceptions import UserError
        for kw in [{'quantity': -1}, {'budget': -1}, {'quantity': float('nan')}, {'budget': float('inf')}, {}, {'quantity': 1, 'budget': 10}]:
            with self.subTest(kw=kw), self.assertRaises(UserError):
                self.quote(p, pl, **kw)


if __name__ == '__main__':
    unittest.main(verbosity=2)

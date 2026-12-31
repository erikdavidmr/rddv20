# -*- coding: utf-8 -*-
from odoo import api, fields, models
import re
import math
from odoo.exceptions import UserError
from odoo.tools import float_round


class ProductProduct(models.Model):
    _inherit = 'product.product'

    @api.model
    def search_price_calculator_products(self, query=None, pricelist_id=None, config_id=None, limit=15):
        """
        Búsqueda optimizada para la Calculadora / Buscador del Punto de Venta.
        Retorna productos coincidentes con precios calculados con impuestos (IVA/IEPS),
        desglose de peso rápido para granel y presentaciones hermanas/relacionadas.
        """
        domain = [
            ('available_in_pos', '=', True),
            ('sale_ok', '=', True),
        ]
        
        query = (query or '').strip()
        if query:
            domain += [
                '|', '|',
                ('barcode', 'ilike', query),
                ('default_code', 'ilike', query),
                ('name', 'ilike', query),
            ]

        pricelist = self.env['product.pricelist'].browse(pricelist_id) if pricelist_id else None
        currency = pricelist.currency_id if pricelist else self.env.company.currency_id

        products = self.search(domain, limit=limit)

        # Buscar también códigos de barras de presentaciones/embalajes (product.uom) en Odoo 20
        if query and 'product.uom' in self.env:
            uom_matches = self.env['product.uom'].search([
                ('barcode', 'ilike', query),
                ('product_id.available_in_pos', '=', True),
                ('product_id.sale_ok', '=', True),
            ], limit=limit)
            if uom_matches:
                uom_prods = uom_matches.mapped('product_id')
                exact_uom = uom_matches.filtered(lambda u: u.barcode and u.barcode == query).mapped('product_id')
                products = (exact_uom + (uom_prods - exact_uom) + (products - uom_prods))[:limit]

        # Si la consulta coincide exactamente con un código de barras o código interno, priorizarlo primero
        if query:
            exact = products.filtered(lambda p: (p.barcode and p.barcode == query) or (p.default_code and p.default_code.lower() == query.lower()))
            if exact:
                products = exact + (products - exact)

        results = []
        for p in products:
            results.append(self._get_price_calculator_info(p, pricelist, currency))

        return results

    @api.model
    def get_price_calculator_product_by_id(self, product_id, pricelist_id=None):
        """Retorna el detalle completo de un producto específico."""
        p = self.browse(product_id)
        if not p.exists():
            return None
        pricelist = self.env['product.pricelist'].browse(pricelist_id) if pricelist_id else None
        currency = pricelist.currency_id if pricelist else self.env.company.currency_id
        return self._get_price_calculator_info(p, pricelist, currency)

    @api.model
    def calculate_price_calculator(self, product_id, pricelist_id=None, quantity=None, budget=None, fiscal_position_id=None):
        """Quote a quantity or the greatest affordable quantity, including taxes.

        Weight is sold in grams (0.001 main UoM); packages in whole units.
        Search each rule interval independently: a volume discount can lower
        the total at a threshold, so a global binary search is incorrect.
        """
        if (quantity is None) == (budget is None):
            raise UserError(self.env._("Indique cantidad o presupuesto."))
        value = quantity if quantity is not None else budget
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise UserError(self.env._("La cantidad o presupuesto debe ser un número positivo."))
        product = self.browse(product_id).exists()
        if len(product) != 1:
            raise UserError(self.env._("Producto no disponible."))
        product.check_access('read')
        if not product.available_in_pos or not product.sale_ok:
            raise UserError(self.env._("Producto no disponible en Punto de Venta."))
        pricelist = self.env['product.pricelist'].browse(pricelist_id).exists()
        if pricelist_id and len(pricelist) != 1:
            raise UserError(self.env._("Lista de precios no disponible."))
        pricelist.check_access('read')
        currency = pricelist.currency_id or self.env.company.currency_id
        fiscal_position = self.env['account.fiscal.position'].browse(fiscal_position_id).exists()
        if fiscal_position_id and len(fiscal_position) != 1:
            raise UserError(self.env._("Posición fiscal no disponible."))
        fiscal_position.check_access('read')
        taxes = fiscal_position.map_tax(product.taxes_id)
        date = fields.Datetime.now()
        step = 0.001 if self._is_weight_product(product) else 1.0
        if budget is not None:
            budget = math.floor(budget / currency.rounding + 1e-9) * currency.rounding
            quantity = self._calculator_budget_quantity(product, pricelist, currency, budget, step, date, taxes)
        else:
            quantity = round(math.floor(quantity / step + 1e-9) * step, 3)
        result = self._calculator_quote(product, pricelist, currency, quantity, date, taxes)
        result['leftover'] = currency.round(max(0, budget - result['total_included'])) if budget is not None else 0
        return result

    def _calculator_quote(self, product, pricelist, currency, quantity, date, taxes=None):
        price = pricelist._get_product_price(product, quantity, date=date) if pricelist else product.lst_price
        # POS setUnitPrice applies Product Price precision before tax totals.
        price = float_round(price, precision_digits=self.env['decimal.precision'].precision_get('Product Price'))
        taxes = product.taxes_id if taxes is None else taxes
        totals = self._calculator_tax_totals(product, price, currency, quantity, taxes)
        unit = self._calculator_tax_totals(product, price, currency, 1, taxes)
        return {
            'quantity': quantity,
            'price_unit': price,
            'price_incl': unit['total_included'],
            'total_included': totals['total_included'],
            'total_excluded': totals['total_excluded'],
        }

    def _calculator_tax_totals(self, product, price, currency, quantity, taxes):
        # Mirror POS accounting: compute then round base/tax lines before
        # summarizing. compute_all returns rounded raw totals and can differ
        # by one cent under round_globally (107.75/kg * 0.25 is one example).
        Tax = self.env['account.tax']
        company = self.env.company
        line = Tax._prepare_base_line_for_taxes_computation(
            None, product_id=product, product_uom_id=product.uom_id,
            currency_id=currency, tax_ids=taxes, price_unit=price,
            quantity=quantity, rate=1.0,
        )
        Tax._add_tax_details_in_base_lines([line], company)
        Tax._round_base_lines_tax_details([line], company)
        totals = Tax._get_tax_totals_summary([line], currency, company)
        return {
            'total_excluded': currency.round(totals['base_amount_currency']),
            'total_included': currency.round(totals['total_amount_currency']),
        }

    def _calculator_quantity_breaks(self, product, pricelist, date):
        # Include thresholds inherited through base pricelists, categories and
        # global rules, not just direct product rules on the selected list.
        pending, seen, breaks = list(pricelist), set(), set()
        while pending:
            current = pending.pop()
            if current.id in seen:
                continue
            seen.add(current.id)
            rules = current._get_applicable_rules(product, 0, date, uom=product.uom_id)
            breaks.update(rule.min_quantity for rule in rules if rule.min_quantity > 0)
            pending.extend(rule.base_pricelist_id for rule in rules if rule.base == 'pricelist' and rule.base_pricelist_id)
        return breaks

    def _calculator_budget_quantity(self, product, pricelist, currency, budget, step, date, taxes):
        if not budget:
            return 0.0
        starts = sorted({1} | {max(1, math.ceil(q / step - 1e-9))
                               for q in self._calculator_quantity_breaks(product, pricelist, date)})
        cache = {}

        def affordable(ticks):
            if ticks not in cache:
                quote = self._calculator_quote(product, pricelist, currency, round(ticks * step, 3), date, taxes)
                if not math.isfinite(quote['price_unit']) or quote['price_unit'] <= 0:
                    raise UserError(self.env._("No se puede calcular presupuesto con precio cero o negativo."))
                cache[ticks] = quote['total_included'] <= budget + 1e-9
            return cache[ticks]

        best = 0
        for index, start in enumerate(starts):
            if not affordable(start):
                continue
            low = start
            if index + 1 < len(starts):
                high = starts[index + 1] - 1
            else:
                high = max(start + 1, start * 2)
                # Refuse unbounded/free-price searches rather than returning a
                # silently truncated result or spending unlimited RPC time.
                while affordable(high):
                    low, high = high, high * 2
                    if high > 10**12:
                        raise UserError(self.env._("El presupuesto supera el límite de la calculadora."))
            while low < high:
                middle = (low + high + 1) // 2
                if affordable(middle):
                    low = middle
                else:
                    high = middle - 1
            best = max(best, low)
        return round(best * step, 3)

    @api.model
    def _is_weight_product(self, p):
        uom_name = (p.uom_id.name or '').strip().lower()
        prod_name = (p.name or '').strip().lower()
        if p.to_weight:
            return True
        if uom_name.startswith(('paq', 'caj', 'cja', 'bol', 'tira', 'disp')):
            return False
        if uom_name in ('kg', 'kilo', 'kilos', 'kilogramo', 'kilogramos', 'g', 'gr', 'grs', 'gramo', 'gramos'):
            return True
        return '(granel)' in prod_name or 'a granel' in prod_name

    @api.model
    def _get_price_calculator_info(self, p, pricelist=None, currency=None):
        if not currency:
            currency = self.env.company.currency_id

        date = fields.Datetime.now()
        quote = self._calculator_quote(p, pricelist, currency, 1.0, date)
        price_unit = quote['price_unit']
        price_incl = quote['total_included']
        price_excl = quote['total_excluded']

        is_weight = self._is_weight_product(p)

        # Desglose rápido para productos a granel / por peso
        quick_weights = []
        if is_weight and price_incl > 0:
            for g, label in [(100, "100g"), (250, "250g"), (500, "500g"), (1000, "1kg")]:
                qty = g / 1000.0
                calc = self._calculator_quote(p, pricelist, currency, qty, date)
                quick_weights.append({
                    'grams': g,
                    'qty': qty,
                    'label': label,
                    'price': calc['total_included'],
                })

        # Búsqueda de presentaciones hermanas (mismo producto en Granel, Paquete, Caja, Pieza, etc.)
        stop_words = {
            'granel', 'gnl', 'paq', 'paquete', 'caja', 'cja', 'pza', 'pieza',
            'pzs', 'piezas', 'kg', 'kilo', 'gr', 'gramos', 'piloto', 'empaque',
            'chico', 'grande', 'display', 'bolsa', 'tira', 'bote', 'tubo'
        }
        clean_name = re.sub(
            r'(?i)\b(\w+)\b',
            lambda m: '' if m.group(1).lower() in stop_words or m.group(1).isdigit() or m.group(1).lower().startswith('c/') else m.group(1),
            p.name or ''
        )
        clean_name = ' '.join(clean_name.split())
        words = [w for w in clean_name.split() if len(w) > 2]
        siblings = []
        if words:
            s_domain = [
                ('id', '!=', p.id),
                ('available_in_pos', '=', True),
                ('sale_ok', '=', True),
            ]
            for w in words[:2]:
                s_domain.append(('name', 'ilike', w))
            sibling_prods = self.search(s_domain, limit=6)
            for s in sibling_prods:
                s_calc = self._calculator_quote(s, pricelist, currency, 1.0, date)
                siblings.append({
                    'id': s.id,
                    'name': s.name,
                    'display_name': s.display_name,
                    'default_code': s.default_code or '',
                    'uom_name': s.uom_id.name or '',
                    'price_incl': s_calc['total_included'],
                    'is_weight': self._is_weight_product(s),
                })

        return {
            'id': p.id,
            'name': p.name,
            'display_name': p.display_name,
            'default_code': p.default_code or '',
            'barcode': p.barcode or '',
            'uom_id': p.uom_id.id,
            'uom_name': p.uom_id.name or '',
            'to_weight': p.to_weight,
            'is_weight': is_weight,
            'price_unit': round(price_unit, 2),
            'price_incl': round(price_incl, 2),
            'price_excl': round(price_excl, 2),
            'quick_weights': quick_weights,
            'pack_uoms': [
                {
                    'id': u.id,
                    'name': u.name,
                    'qty': round(u.factor, 3),
                    'price_incl': self._calculator_quote(p, pricelist, currency, round(u.factor, 3), date)['total_included'],
                }
                for u in (p.product_tmpl_id.uom_ids.sorted(key=lambda x: x.factor) if not is_weight else [])
                if u.factor and u.factor > 1.0
            ],
            'siblings': siblings,
        }

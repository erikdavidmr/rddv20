# F4 regression checks

`node --test pos_price_checker_calculator/tests/popup_regression.cjs` runs the popup methods in a Node VM with the OWL/services boundary stubbed. It covers pending/error states, out-of-order responses, budget/weight RPC parameters, tariff/fiscal changes, insertion, duplicate submission, cancellation during product loading and sibling failures. It does not replace the browser check.

`python3 /tmp/f4_regression.py` runs `pilot_regression.py` inside the configured Odoo container, against the four PILOT-GOMLN/PALCOR PAQ/GNL products in company 6 of `rddv20v1_20`. Five lists: 69,70,73,74,95. It tests 190 quantity cases, 40 quick weights, 240 budgets against an exhaustive oracle (13,240 candidate quantities), invalid inputs, a fiscal-position fixture, the $107.75/kg at 250g rounding regression, budgets $29.09/$29.10, and both tax rounding policies. The oracle rounds the ORM unit price using Product Price precision, as the POS does, then runs the native POS accounting pipeline (`prepare`/`add`/`round`/`summary`). All data changes in the fiscal fixture roll back; other tests use read-only transactions.

For predeployment testing, set `F4_ADDONS` to a directory containing the candidate `pos_price_checker_calculator` addon. The script prepends that path to Odoo's addon namespace without changing the running web workers. These integration checks depend on the named pilots and belong only on the test instance.

Quotes are for a single independent line. Under round_globally, a multi-line order can distribute rounding cents across lines; the sum of independent quotes is not guaranteed to equal the marginal increase of an existing ticket. Browser rollout checks use one line per test ticket.

Budget fixtures cover both a flat 107.75/kg price ($29.09 buys 249g) and the actual post-5% tier jump (143.66/kg below 250g, 107.75/kg from 250g: $29.09 buys 187g; $29.10 buys 250g). The latter prevents assuming a discounted unit price remains applicable below its minimum quantity.

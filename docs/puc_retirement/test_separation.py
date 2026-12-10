import ast, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
class Separation(unittest.TestCase):
 def test_puc_is_not_in_core(self):
  for path in [ROOT/'rdd_module/models/product.py',ROOT/'rdd_module/models/point_of_sale.py',ROOT/'rdd_module/security/groups.xml',ROOT/'rdd_module/data/cron.xml']:
   self.assertNotIn('puc',path.read_text().lower(),str(path))
  self.assertFalse((ROOT/'rdd_module/static/src/app/models/product_product.js').exists())
 def test_retirement_owns_fields_and_does_not_reverse_dependency(self):
  manifest=ast.literal_eval((ROOT/'rdd_puc_retirement/__manifest__.py').read_text())
  self.assertIn('rdd_module',manifest['depends'])
  core=ast.literal_eval((ROOT/'rdd_module/__manifest__.py').read_text())
  self.assertNotIn('rdd_puc_retirement',core['depends'])
  self.assertIn('puc_multicompany', (ROOT/'rdd_puc_retirement/models/product.py').read_text())
if __name__=='__main__':unittest.main()

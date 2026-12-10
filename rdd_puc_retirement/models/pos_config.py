from odoo import models
class PucPosConfig(models.Model):
    _inherit = 'pos.config'
    def _get_default_params(self):
        params = super()._get_default_params()
        if 'puc_multicompany' not in params['product_product']['fields']:
            params['product_product']['fields'].append('puc_multicompany')
        return params

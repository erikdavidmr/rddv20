"""Transfer record ownership, never copy products or their PUC values."""
from odoo.exceptions import UserError
NAMES = ['product_template_form_rdd_inherit', 'rdd_product_puc_category',
         'privilege_rdd_product_puc_category', 'rdd_product_puc_group',
         'ir_cron_product_puc_update', 'cron_migration_step1']
def pre_init_hook(env):
    for name in NAMES:
        old = env['ir.model.data'].search([('module', '=', 'rdd_module'), ('name', '=', name)])
        new = env['ir.model.data'].search([('module', '=', 'rdd_puc_retirement'), ('name', '=', name)])
        if old and new:
            raise UserError('Hay XMLID duplicados para PUC: ' + name)
        if old:
            old.write({'module': 'rdd_puc_retirement'})
    for name in ('ir_cron_product_puc_update', 'cron_migration_step1'):
        cron = env.ref('rdd_puc_retirement.' + name, raise_if_not_found=False)
        if cron:
            cron.active = False

# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class IrModuleModule(models.Model):
    _inherit = 'ir.module.module'

    @api.model
    def _load_module_terms(self, modules, langs, overwrite=False):
        super()._load_module_terms(modules, langs, overwrite=overwrite)
        if any(lang != 'en_US' for lang in langs):
            # The loaded translations of the plan names bypass the ORM, so their column labels must follow here
            self.env['account.analytic.plan'].sudo().search([('parent_id', '=', False)])._sync_all_plan_column()

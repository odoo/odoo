# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class IrRule(models.Model):
    _inherit = 'ir.rule'

    def _compute_domain_keys(self):
        # see _check_access() of hr.employee
        return super()._compute_domain_keys() + ['_allow_read_hr_employee']

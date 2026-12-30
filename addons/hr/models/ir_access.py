# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class IrAccess(models.Model):
    _inherit = 'ir.access'

    def _get_access_context(self):
        yield from super()._get_access_context()
        # see _access_domain() of hr.employee
        yield self.env.context.get('_allow_read_hr_employee')

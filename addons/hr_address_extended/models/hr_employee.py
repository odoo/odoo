from odoo import api, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    @api.onchange('private_city_id')
    def _onchange_private_city_id(self):
        self.version_id._inverse_private_city_id()

    @api.onchange('private_country_id')
    def _onchange_private_country_id(self):
        super()._onchange_private_country_id()
        if self.private_city_id and self.private_city_id.country_id != self.private_country_id:
            self.private_city_id = False
            self.private_city = False
            self.private_zip = False

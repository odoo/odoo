from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    def session_info(self):
        """ The date fields switch to the Bikram Sambat calendar (static/src/np_bs_date_field) when
            the country of the active company is Nepal.
        """
        result = super().session_info()
        allowed_companies = result.get('user_companies', {}).get('allowed_companies', {})
        for company in self.env['res.company'].browse(list(allowed_companies)).sudo():
            allowed_companies[company.id]['country_code'] = company.country_id.code
        return result

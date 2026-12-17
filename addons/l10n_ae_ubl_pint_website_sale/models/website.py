from odoo import models


class Website(models.Model):
    _inherit = 'website'

    def _display_partner_b2b_fields(self):
        """ The company name and VAT decide whether the customer gets a Peppol e-invoice. """
        # EXTENDS 'website_sale'
        self.ensure_one()
        return self.company_id.account_fiscal_country_id.code == 'AE' or super()._display_partner_b2b_fields()

# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    @api.depends('commercial_partner_id.additional_identifiers')
    def _compute_invoice_edi_format(self):
        # EXTENDS 'account' - the suggested format depends on the Leitweg-ID
        super()._compute_invoice_edi_format()

    def _get_suggested_invoice_edi_format(self):
        # EXTENDS 'account'
        if self.country_code == 'DE' and self.env.company.country_code == 'DE':
            return self._get_suggested_ubl_cii_edi_format()
        return super()._get_suggested_invoice_edi_format()

    def _get_peppol_edi_format(self):
        # EXTENDS 'account_edi_ubl_cii' - ZUGFeRD can't be sent on Peppol, so don't use it there when it is only suggested
        if self.invoice_edi_format == 'zugferd' and not self.commercial_partner_id.invoice_edi_format_store:
            return self._get_suggested_peppol_edi_format()
        return super()._get_peppol_edi_format()

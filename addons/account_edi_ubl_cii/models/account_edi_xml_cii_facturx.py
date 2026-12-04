from odoo import models

from odoo.addons.account_edi_ubl_cii.ubl_format.cii import CII_NSMAP, FACTURX

CII_NAMESPACES = {prefix: CII_NSMAP[prefix] for prefix in ('ram', 'rsm', 'udt')}


class AccountEdiXmlCii(models.AbstractModel):
    _name = 'account.edi.xml.cii'
    _inherit = ['account.edi.cii']
    _description = "Factur-x/ZUGFeRD CII 2.2.0"

    def _find_value(self, xpath, tree, nsmap=False):
        # EXTENDS account.edi.common
        return super()._find_value(xpath, tree, CII_NAMESPACES)

    def _xml_format(self):
        return FACTURX

    # -------------------------------------------------------------------------
    # EXPORT
    # -------------------------------------------------------------------------

    def _export_invoice_filename(self, invoice):
        if invoice.commercial_partner_id.country_code == 'DE':
            return f"{invoice.name.replace('/', '_')}_zugferd.xml"
        return f"{invoice.name.replace('/', '_')}_factur_x.xml"

from odoo import models

from odoo.addons.l10n_gr_edi.tools import CIUS_GR


class AccountEdiXmlUblGr(models.AbstractModel):
    _name = 'account.edi.xml.ubl_gr'
    _inherit = "account.edi.ubl"
    _description = "CIUS GR"

    def _xml_format(self):
        return CIUS_GR

    def _export_invoice_filename(self, invoice):
        return f"{invoice.name.replace('/', '_')}_gr_peppol_cius.xml"

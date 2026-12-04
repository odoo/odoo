# -*- coding: utf-8 -*-
from odoo import models

from odoo.addons.account_edi_ubl_cii.ubl_format import XRECHNUNG


class AccountEdiXmlUbl_De(models.AbstractModel):
    _name = 'account.edi.xml.ubl_de'
    _inherit = "account.edi.ubl"
    _description = "BIS3 DE (XRechnung)"

    # -------------------------------------------------------------------------
    # EXPORT
    # -------------------------------------------------------------------------

    def _xml_format(self):
        return XRECHNUNG

    def _export_invoice_filename(self, invoice):
        return f"{invoice.name.replace('/', '_')}_xrechnung.xml"

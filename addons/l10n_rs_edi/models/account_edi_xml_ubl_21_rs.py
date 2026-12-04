from odoo import models

from odoo.addons.account_edi_ubl_cii.ubl_format.ubl_21 import ubl_21_document_type
from odoo.addons.l10n_rs_edi.tools.ubl_format import RS_EFAKTURA


class AccountEdiXmlUBL21RS(models.AbstractModel):
    _name = "account.edi.xml.ubl.rs"
    _inherit = 'account.edi.ubl'
    _description = "UBL 2.1 (RS eFaktura)"

    def _xml_format(self):
        return RS_EFAKTURA

    def _export_invoice_filename(self, invoice):
        return f"{invoice.name.replace('/', '_')}_ubl_21.xml"

    def _ubl_add_values_document_type(self, vals):
        # OVERRIDE account.edi.ubl
        # The kinds of UBL_21: a vendor bill is exported as the vendor's invoice.
        self._define_document_type(vals, ubl_21_document_type(vals['invoice']))

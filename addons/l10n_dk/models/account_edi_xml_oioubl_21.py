from odoo import models

from odoo.addons.account_edi_ubl_cii.ubl_format.ubl_21 import ubl_21_document_type
from odoo.addons.l10n_dk.tools.ubl_format import OIOUBL_21


class AccountEdiXmlOIOUBL21(models.AbstractModel):
    _name = "account.edi.xml.oioubl_21"
    _inherit = 'account.edi.ubl'
    _description = "OIOUBL 2.1"

    def _xml_format(self):
        return OIOUBL_21

    def _export_invoice_filename(self, invoice):
        return f"{invoice.name.replace('/', '_')}_oioubl_21.xml"

    def _ubl_add_values_document_type(self, vals):
        # OVERRIDE account.edi.ubl
        # The kinds of UBL_21: a vendor bill is exported as the vendor's invoice.
        self._define_document_type(vals, ubl_21_document_type(vals['invoice']))

    def _get_document_type_code_node(self, invoice, invoice_data):
        # EXTENDS account_edi_ubl_cii
        # http://www.datypic.com/sc/ubl20/e-cbc_DocumentTypeCode.html
        return {
            '_text': '380' if invoice.move_type == 'out_invoice' else '381',
            'listAgencyID': '6',
            'listID': 'UN/ECE 1001',
        }

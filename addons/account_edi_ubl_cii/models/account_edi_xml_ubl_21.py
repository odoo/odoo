from odoo import models

from odoo.addons.account_edi_ubl_cii.ubl_format.ubl_21 import UBL_21, ubl_21_document_type


class AccountEdiXmlUbl_21(models.AbstractModel):
    """ The generic UBL 2.1 builder: it exports `UBL_21`, and imports the UBL 2.0 to 2.3 documents of no
    known CIUS (see account.move._get_import_file_type).
    """
    _name = 'account.edi.xml.ubl_21'
    _inherit = 'account.edi.ubl'
    _description = "UBL 2.1"

    def _xml_format(self):
        return UBL_21

    def _export_invoice_filename(self, invoice):
        return f"{invoice.name.replace('/', '_')}_ubl_21.xml"

    def _ubl_add_values_document_type(self, vals):
        # OVERRIDE account.edi.ubl
        # The kinds of UBL_21: a vendor bill is exported as the vendor's invoice.
        self._define_document_type(vals, ubl_21_document_type(vals['invoice']))

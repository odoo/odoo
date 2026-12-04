from odoo import models

from odoo.addons.l10n_jo_edi.tools.ubl_format import (  # noqa: F401 (other modules import JO_MAX_DP from here)
    JO_MAX_DP,
    JO_UBL,
    tax_category_code,
)


class AccountEdiXmlUBL21JO(models.AbstractModel):
    """ The JoFotara invoice, exported by JO_UBL (see tools/ubl_format.py). """
    _name = 'account.edi.xml.ubl_21.jo'
    _inherit = 'account.edi.ubl'
    _description = 'UBL 2.1 (JoFotara)'

    def _xml_format(self):
        return JO_UBL

    def _export_invoice_filename(self, invoice):
        return f"{invoice.name.replace('/', '_')}_ubl_21.xml"

    def _ubl_add_values_document_type(self, vals):
        # OVERRIDE account.edi.ubl
        # The kinds of JO_UBL (see tools/ubl_format.py): a credit note is an Invoice too.
        self._define_document_type(vals, 'credit_note' if vals['invoice'].move_type == 'out_refund' else 'invoice')

    def _get_tax_category_code(self, customer, supplier, tax):
        # OVERRIDE account.edi.common
        return tax_category_code(tax)

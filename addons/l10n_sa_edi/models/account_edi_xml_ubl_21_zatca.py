from odoo import models

from odoo.addons.account_edi_ubl_cii.ubl_format import XmlContext
from odoo.addons.l10n_sa_edi.tools.ubl_format import ZATCA_UBL


class AccountEdiXmlUbl_21Zatca(models.AbstractModel):
    """ The ZATCA invoice, exported by ZATCA_UBL (see tools/ubl_format.py). """
    _name = 'account.edi.xml.ubl_21.zatca'
    _inherit = ['zatca.ubl.mixin', 'account.edi.ubl']
    _description = 'UBL 2.1 (ZATCA)'

    def _xml_format(self):
        return ZATCA_UBL

    def _ubl_add_values_document_type(self, vals):
        # OVERRIDE account.edi.ubl
        # The kinds of ZATCA_UBL (see tools/ubl_format.py): a credit or debit note is an Invoice too.
        invoice = vals['invoice']
        if invoice.debit_origin_id:
            document_type = 'debit_note'
        elif invoice.move_type == 'out_refund':
            document_type = 'credit_note'
        elif invoice._is_downpayment():
            document_type = 'prepayment_invoice'
        else:
            document_type = 'invoice'
        self._define_document_type(vals, document_type)

    def _l10n_sa_get_invoice_node(self, invoice):
        """ The document node of `invoice`, before it is rendered (see account.tools.dict_to_xml). """
        fmt = self._xml_format()
        return fmt.render(XmlContext(fmt, self, fmt.prepare(self, invoice)))

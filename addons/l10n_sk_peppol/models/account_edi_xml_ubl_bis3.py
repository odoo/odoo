from odoo import models


class AccountEdiXmlUBLBIS3(models.AbstractModel):
    _inherit = 'account.edi.xml.ubl_bis3'

    def _ubl_add_invoice_type_code_node(self, vals):
        super()._ubl_add_invoice_type_code_node(vals)

        if (
            self._is_document(vals, 'invoice')
            and vals['invoice']._is_downpayment()
            and vals['supplier'].country_code == 'SK'
        ):
            vals['document_node']['cbc:InvoiceTypeCode']['_text'] = 388

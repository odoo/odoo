from odoo import models


class AccountEdiXmlUBLBIS3(models.AbstractModel):
    _inherit = 'account.edi.xml.ubl_bis3'

    def _add_invoice_header_nodes(self, document_node, vals):
        # EXTENDS account_edi_ubl_cii
        super()._add_invoice_header_nodes(document_node, vals)

        # BT-7: date of the taxable supply (§ 74(1)(d) of the Slovak VAT Act)
        invoice = vals['invoice']
        if vals['supplier'].country_code == 'SK' and invoice.taxable_supply_date:
            document_node['cbc:TaxPointDate'] = {'_text': invoice.taxable_supply_date}

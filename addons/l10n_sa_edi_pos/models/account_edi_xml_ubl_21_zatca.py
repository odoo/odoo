from odoo import models


class AccountEdiXmlUBL21Zatca(models.AbstractModel):
    _inherit = "account.edi.xml.ubl_21.zatca"

    # FIXME: dead since odoo/odoo#254590: ZATCA_UBL reads the payment means of the invoice
    # (zatca.mixin._l10n_sa_get_payment_means_code), not of the builder. The invoice of a PoS order
    # is exported with the code 1 (instrument not defined). Moving this to account.move would give
    # 42 (bank account) for a card payment, not 48 (bank card).
    def _l10n_sa_get_payment_means_code(self, invoice):
        """
            Return payment means code to be used to set the value on the XML file
        """
        res = super()._l10n_sa_get_payment_means_code(invoice)
        if invoice.l10n_sa_invoice_type == 'simplified' and invoice.pos_order_ids.payment_ids:
            res = invoice.pos_order_ids.payment_ids[0].payment_method_id.type
        return res

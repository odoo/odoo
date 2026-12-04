from odoo import api, models

from odoo.addons.l10n_my_edi_pos.tools.ubl_format import MYINVOIS_POS_UBL


class AccountEdiXmlUBLMyInvoisMY(models.AbstractModel):
    _inherit = "account.edi.xml.ubl_myinvois_my"

    def _xml_format(self):
        return MYINVOIS_POS_UBL

    @api.model
    def _l10n_my_edi_get_refund_details(self, invoice):
        """
        Override in order to get the original document from the PoS order in case of refund of a
        PoS consolidated invoice.

        Note that by design, we consider that a refund done in a PoS is an actual refund and never a
        credit note.
        :param invoice: The credit note for which we want to get the refunded document.
        :return: A tuple, where the first parameter indicates if this credit note is a refund and the second the credited/refunded document.
        """
        if not invoice.pos_order_ids:
            return super()._l10n_my_edi_get_refund_details(invoice)  # the existing logic is enough.

        refunded_order = invoice.pos_order_ids[0].refunded_order_id
        consolidated_invoices = refunded_order._get_active_consolidated_invoice()
        return True, consolidated_invoices

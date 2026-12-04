from odoo import models


class AccountEdiUblOrder(models.AbstractModel):
    """ A builder of Peppol BIS Ordering 3 orders (sale.order, purchase.order): its UblFormat exports an
    order (see ubl_format/order.py), and its readers fill an order from one (see ubl_format/order_reading.py).

    * Documentation of the Order transaction (T01): https://docs.peppol.eu/poacc/upgrade-3/syntax/Order/tree/
    """
    _name = 'account.edi.ubl_order'
    _inherit = 'account.edi.ubl'
    _description = "UBL BIS Ordering 3"

    def _export_order(self, order):
        """ The UBL document of `order`, built by the format of the builder. """
        xml_content, _ctx = self._xml_export(self._xml_format(), order)
        return xml_content

    def _import_order_ubl(self, order, file_data, new):
        """ Fills `order` from the UBL document of `file_data`, with the readers of the format of the builder.
        This is the decoder of the order (see `_get_edi_decoder` of sale.order and purchase.order).
        """
        self._xml_format().import_document(self, order, file_data)

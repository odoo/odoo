from odoo import _, models
from odoo.tools.misc import format_date


class PosOrderReceipt(models.AbstractModel):
    _inherit = 'pos.order.receipt'

    def _order_receipt_generate_line_data(self):
        line_data = super()._order_receipt_generate_line_data()

        for line, data in zip(self._get_receipt_lines(), line_data):
            data['lot_names'] = False
            if line.pack_lot_ids:
                lot_label = _("Lot") if line.product_id.tracking == "lot" else _("SN")
                if line.product_id.tracking == 'lot' and len(line.pack_lot_ids) > 1:
                    data['lot_names'] = [
                        f"{lot_label} {lot_name} × {line.product_id.uom_id.round(qty):g}"
                        for lot_name, qty in line._get_qty_by_lot_name().items()
                    ]
                else:
                    data['lot_names'] = ["%s %s" % (lot_label, lot.lot_name) for lot in line.pack_lot_ids]

        return line_data

    def order_receipt_generate_data(self, basic_receipt=False):
        receipt_data = super().order_receipt_generate_data(basic_receipt)
        receipt_data['extra_data']['formated_shipping_date'] = format_date(self.env, self.shipping_date) if self.shipping_date else False
        return receipt_data

    def _generate_preparation_output_data(self, line, quantity):
        details = super()._generate_preparation_output_data(line, quantity)
        details['pack_lot_lines'] = []
        if line.pack_lot_ids:
            lot_label = _("Lot:") if line.product_id.tracking == "lot" else _("SN:")
            lots = ["%s %s" % (lot_label, lot.lot_name) for lot in line.pack_lot_ids]
            details['pack_lot_lines'] = lots
        return details

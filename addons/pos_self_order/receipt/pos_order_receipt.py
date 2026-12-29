# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, models


class PosOrderReceipt(models.AbstractModel):
    _inherit = 'pos.order.receipt'
    _description = 'Point of Sale Order Receipt Generator'

    def order_receipt_generate_data(self, basic_receipt=False):
        data = super().order_receipt_generate_data(basic_receipt)
        data['conditions']['from_self'] = self.source in ['mobile', 'kiosk']
        return data

    def order_receipt_generate_html(self, basic_receipt=False, printer_style=False):
        lang = self.self_ordering_lang_id.filtered('active').code
        order = self.with_context(lang=lang) if lang and self.env.lang != lang else self
        return super(PosOrderReceipt, order).order_receipt_generate_html(basic_receipt, printer_style)

    def _generate_preparation_receipt_data(self, order_change, is_split_per_product=False):
        data = super()._generate_preparation_receipt_data(order_change, is_split_per_product)
        if self.source not in ['mobile', 'kiosk']:
            return data

        for receipt in data:
            if self.source == 'mobile':
                receipt['extra_data']['prefix'] = _("Self Order")
            elif self.source == 'kiosk':
                receipt['extra_data']['prefix'] = _("Kiosk Order")

            receipt['extra_data']['employee_name'] = False

            if self.table_stand_number:
                receipt['extra_data']['order_label'] = _("Table Tracker %s", self.table_stand_number)
            elif not self.table_id:
                # Print only a customer name, not the generated table/tracking name repeated below
                receipt['extra_data']['order_label'] = self.floating_order_name if self.preset_id.identification in ('name', 'address') else False

            if not self.table_id and self.self_ordering_table_id:
                receipt['extra_data']['table_name'] = self.self_ordering_table_id.table_number if self.self_ordering_table_id else False
                receipt['extra_data']['floor_name'] = self.self_ordering_table_id.floor_id.name if self.self_ordering_table_id and self.self_ordering_table_id.floor_id else False

        return data

    def _generate_preparation_output_data(self, line, quantity):
        data = super()._generate_preparation_output_data(line, quantity)
        # The kiosk allocates courses without the restaurant option, see _allocate_self_order_courses
        if line.course_id and self.source == 'kiosk':
            data['group'] = {"name": line.course_id.name, "index": line.course_id.index}
        return data

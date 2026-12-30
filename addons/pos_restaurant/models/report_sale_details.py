# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.fields import Domain


class ReportPoint_Of_SaleReport_Saledetails(models.AbstractModel):
    _inherit = 'report.point_of_sale.report_saledetails'

    @api.model
    def get_sale_details(self, date_start=False, date_stop=False, config_ids=False, session_ids=False, **kwargs):
        data = super().get_sale_details(date_start, date_stop, config_ids, session_ids, **kwargs)
        domain = self._get_domain(date_start, date_stop, config_ids, session_ids, **kwargs)
        data['nbr_orders'] -= self.env['pos.order'].search_count(
            domain & Domain('split_origin_order_uuid', '!=', False) & Domain('state', '!=', 'cancel')
        )
        return data

    def _get_products_and_taxes_dict(self, line, products, taxes, currency):
        if line._is_split_payment_line():
            return products, taxes
        return super()._get_products_and_taxes_dict(line, products, taxes, currency)

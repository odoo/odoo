# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class ReportDeca(models.AbstractModel):
    # Reuses the goods data of the CMR report (stock/report/report_picking_cmr.py, see _get_pickings_data);
    # only the way pickings are grouped into documents differs.
    _name = 'report.l10n_es_stock.report_deca'
    _inherit = ['report.stock_fleet.report_cmr']
    _description = 'DeCA Report'

    def _get_report_values(self, docids, data=None):
        pickings = self.env['stock.picking'].browse(docids).filtered(lambda p: p.picking_type_id.code in ('outgoing', 'incoming'))
        kg_uom = self.env.ref('uom.product_uom_kgm')
        m3_uom = self.env.ref('uom.product_uom_cubic_meter')

        # One DeCA per destination and transport date: same delivery address, same consignee and same day
        def _get_deca_key(picking):
            consignee = picking.sale_id.partner_id if 'sale_id' in picking._fields and picking.sale_id else picking.partner_id
            scheduled_date = fields.Date.context_today(picking, picking.date_done or picking.scheduled_date)
            # Receipts and deliveries never share a DeCA
            return (picking.picking_type_code, picking.partner_id, consignee, scheduled_date)

        pickings_by_destination = pickings.grouped(_get_deca_key)
        pickings_data = [
            self._get_pickings_data(destination_pickings, kg_uom, m3_uom)
            for destination_pickings in pickings_by_destination.values()
        ]

        return {
            'docs': pickings,
            'pickings_data': pickings_data,
            'kg_uom_id': kg_uom,
            'm3_uom_id': m3_uom,
        }

    def _get_pickings_data(self, pickings, kg_uom, m3_uom):
        pickings_data = super()._get_pickings_data(pickings, kg_uom, m3_uom)
        if pickings[0].picking_type_code == 'incoming':
            company_partner = pickings[0].company_id.partner_id
            # Receipts invert the delivery addresses: the goods come from the "Receive From" contact to our warehouse
            pickings_data['sender_id'] = pickings[0].partner_id
            pickings_data['consignee_id'] = company_partner
            pickings_data['delivery_address'] = pickings[0].picking_type_id.warehouse_id.partner_id or company_partner
        pickings_data['company_id'] = pickings[0].company_id
        pickings_data['scheduled_date'] = fields.Date.context_today(pickings[0], pickings[0].date_done or pickings[0].scheduled_date)
        return pickings_data

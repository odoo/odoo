from odoo import models


class PosMakeInvoice(models.TransientModel):
    _inherit = 'pos.make.invoice'

    def _create_orders_picking(self, orders):
        for order in orders.filtered(lambda o: o.session_id.state != 'closed'):
            is_picking_created = order._should_create_picking_real_time()
            order.to_invoice = True
            if not is_picking_created and order._should_create_picking_real_time():
                order._create_order_picking()

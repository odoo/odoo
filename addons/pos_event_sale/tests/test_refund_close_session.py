# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.tests import tagged
from odoo.addons.point_of_sale.tests.common import CommonPosTest


@tagged('post_install', '-at_install')
class TestPoSEventRefund(CommonPosTest):

    def test_refunded_registration_stays_cancelled_after_closing(self):
        self.env.user.group_ids += self.env.ref('event.group_event_manager')
        self.pos_config_usd.open_ui()
        order, _ = self.create_backend_pos_order({
            'line_data': [{'product_id': self.ten_dollars_no_tax.product_variant_id.id}],
            'payment_data': [{'payment_method_id': self.bank_payment_method.id}],
        })
        registration = self.env['event.registration'].create({
            'event_id': self.env['event.event'].create({'name': 'Event'}).id,
            'name': 'Attendee',
            'pos_order_line_id': order.lines.id,
        })
        # Backend "Return Products", then pay the refund order
        refund = self.env['pos.order'].browse(order.refund()['res_id'])
        context = {'active_ids': refund.ids, 'active_id': refund.id}
        self.env['pos.make.payment'].with_context(**context).create({
            'payment_method_id': self.bank_payment_method.id,
        }).check()
        self.assertEqual(registration.state, 'cancel')

        order.session_id.close_session_from_ui()

        self.assertEqual(order.state, 'done')
        self.assertEqual(registration.state, 'cancel')

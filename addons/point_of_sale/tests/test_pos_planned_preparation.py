from datetime import datetime
from unittest.mock import patch

from freezegun import freeze_time

from odoo.tests import tagged

from odoo.addons.base.tests.test_ir_cron import CronMixinCase
from odoo.addons.point_of_sale.tests.common import CommonPosTest


@tagged('post_install', '-at_install')
class TestPosPlannedPreparation(CommonPosTest, CronMixinCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.preset_takeaway = cls.env['pos.preset'].create({
            'name': 'Takeaway',
            'use_timing': True,
            'interval_time': 20,
        })

    def _create_planned_order(self, preset_time, name):
        order, _refund = self.create_backend_pos_order({
            'order_data': {
                'preset_id': self.preset_takeaway.id,
                'preset_time': preset_time,
                'floating_order_name': name,
            },
            'line_data': [{'product_id': self.ten_dollars_no_tax.product_variant_id.id}],
        })
        return order

    def _send_to_preparation(self, order):
        self.env['pos.prep.order'].update_last_order_change(order)

    def test_planned_order_devices_are_warned_when_preparation_time_comes(self):
        """
        A planned order sent to preparation waits for its preparation time, one slot
        interval before its time, like on the preparation display. The devices of its
        config are warned when it comes, once.
        """
        PosOrder = self.env['pos.order']
        with freeze_time('2026-11-18 10:00:00'):
            order = self._create_planned_order('2026-11-18 11:00:00', 'Bob')
            cancelled_order = self._create_planned_order('2026-11-18 11:00:00', 'Alice')
            with self.capture_triggers('point_of_sale.ir_cron_process_pos_orders') as capture:
                self._send_to_preparation(order)
                self._send_to_preparation(cancelled_order)
            self.assertTrue(order.preparation_pending)
            self.assertEqual(capture.records.mapped('call_at'), [datetime(2026, 11, 18, 10, 40)] * 2)
            cancelled_order.state = 'cancel'

        with patch.object(self.env.registry['pos.config'], '_notify', autospec=True) as notify:
            def planned_order_alerts():
                return [call.args for call in notify.call_args_list if call.args[1] == 'PLANNED_PREPARATIONS_DUE']

            with freeze_time('2026-11-18 10:39:00'):
                PosOrder._process_due_planned_preparations()
                self.assertFalse(planned_order_alerts())

            with freeze_time('2026-11-18 10:40:00'):
                PosOrder._process_due_planned_preparations()
                self.assertEqual(planned_order_alerts(), [(order.config_id, 'PLANNED_PREPARATIONS_DUE', {
                    'orders': [{
                        'id': order.id,
                        'uuid': order.uuid,
                        'name': 'Bob',
                        'pos_reference': order.pos_reference,
                        'is_draft': True,
                    }],
                })])
                self.assertFalse(order.preparation_pending)
                self.assertFalse(cancelled_order.preparation_pending)

                PosOrder.sync_from_ui([{
                    'id': order.id,
                    'uuid': order.uuid,
                    'session_id': order.session_id.id,
                    'state': order.state,
                    'lines': [],
                    'payment_ids': [],
                    'preparation_pending': True,
                }])
                self.assertFalse(order.preparation_pending, "a device does not make a due order wait again")
                order.lines.qty = 2
                self._send_to_preparation(order)
                self.assertFalse(order.preparation_pending, "changes sent once the order is due do not wait")
                PosOrder._process_due_planned_preparations()
                self.assertEqual(len(planned_order_alerts()), 1)

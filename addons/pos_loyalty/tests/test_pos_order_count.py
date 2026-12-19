# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.pos_loyalty.tests.common import CommonPosLoyaltyTest
from odoo.tests.common import tagged


@tagged('-at_install', 'post_install')
class TestPosOrderCount(CommonPosLoyaltyTest):
    def _order(self, lines):
        return self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_lowe.id,
                'pricelist_id': self.partner_lowe.property_product_pricelist.id,
            },
            'line_data': [{
                'qty': 1,
                'product_id': self.twenty_dollars_no_tax.product_variant_id.id,
                **line,
            } for line in lines],
        })

    def test_pos_order_count_counts_each_order_once_per_reward(self):
        program = self.twenty_dollars_reward.program_id
        self._order([{'reward_id': self.twenty_dollars_reward.id}, {'reward_id': self.twenty_dollars_reward.id}])
        self._order([{'reward_id': self.twenty_dollars_reward.id}])
        self._order([{}])
        program.invalidate_recordset(['pos_order_count'])
        self.assertEqual(program.pos_order_count, 2)

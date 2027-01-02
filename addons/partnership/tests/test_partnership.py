# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import PartnershipCommon


@tagged('post_install', '-at_install')
class TestPartnership(PartnershipCommon):

    _test_user_groups = None  # FIXME list needed groups

    def test_sell_basic_partnership(self):
        self.sale_order_partnership.action_confirm()
        self.assertEqual(
            self.partner.grade_id,
            self.partnership_product.grade_id,
            "Selling the partnership should assign the grade to the partner",
        )
        self.assertEqual(
            self.partner.specific_property_product_pricelist,
            self.partnership_product.grade_id.default_pricelist_id,
            "Selling the partnership should assign the pricelist to the partner",
        )
        self.assertIn(
            'partnership', self.env['product.template']._get_saleable_tracking_types(),
            "Partnership products should be saleable",
        )

    def test_constrains_uniqueness_partnership_grade(self):
        partnership = self.env['product.product'].create({
            'name': 'Partnership',
            'type': 'service',
            'list_price': 100.00,
            'service_tracking': 'partnership',
            'grade_id': self.env['res.partner.grade'].create({'name': 'A+'}).id,
        })
        with self.assertRaises(ValidationError):
            # A sale order cannot contain partnership products assigning different grade levels
            self.sale_order_partnership.order_line = [Command.create({'product_id': partnership.id})]

# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@tagged('post_install', '-at_install')
class TestPosOrderLineTaxes(TestPoSCommon):
    """ Taxes after fiscal position on pos order lines."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.basic_config

        cls.fpos = cls.env['account.fiscal.position'].create({'name': 'FP'})
        cls.fpos_other = cls.env['account.fiscal.position'].create({'name': 'FP other'})
        cls.tax_10, cls.tax_15, cls.tax_20, cls.tax_25, cls.tax_other = cls.env['account.tax'].create([
            {'name': f'Tax {amount}', 'type_tax_use': 'sale', 'amount_type': 'percent', 'amount': amount}
            for amount in (10, 15, 20, 25, 30)
        ])
        # FP maps 10% -> 20%, the 'other' tax is restricted to another fiscal position
        cls.tax_20.write({
            'fiscal_position_ids': [Command.link(cls.fpos.id)],
            'original_tax_ids': [Command.link(cls.tax_10.id)],
        })
        cls.tax_other.fiscal_position_ids = [Command.link(cls.fpos_other.id)]

        cls.customer.property_account_position_id = cls.fpos
        cls.other_customer.property_account_position_id = cls.fpos_other

        cls.product_10 = cls.create_product('Product 10', cls.categ_basic, 100, tax_ids=cls.tax_10.ids)
        cls.product_15 = cls.create_product('Product 15', cls.categ_basic, 100, tax_ids=cls.tax_15.ids)

    def _sync_order(self, product, customer=False, draft=False):
        """ Create an order from the ui data, with the fiscal position of the
        customer. Like the frontend, the line holds the taxes after fiscal position. """
        order_data = self.create_ui_order_data([(product, 1)], customer=customer)
        if draft:
            order_data['state'] = 'draft'
        res = self.env['pos.order'].sync_from_ui([order_data])
        return self.env['pos.order'].browse(res['pos.order'][0]['id'])

    def test_tax_ids_is_frozen(self):
        """ Changing the tax mapping of a fiscal position must not alter the
        taxes of existing orders. """
        self.open_new_session()
        order = self._sync_order(self.product_10, customer=self.customer)
        self.assertEqual(order.state, 'paid')
        self.assertEqual(order.lines.tax_ids, self.tax_20)

        # FP now maps 10% -> 25%
        self.tax_20.write({'fiscal_position_ids': [Command.clear()], 'original_tax_ids': [Command.clear()]})
        self.tax_25.write({
            'fiscal_position_ids': [Command.link(self.fpos.id)],
            'original_tax_ids': [Command.link(self.tax_10.id)],
        })
        self.env.invalidate_all()
        self.assertEqual(order.state, 'paid')
        self.assertEqual(order.lines.tax_ids, self.tax_20)

        # changing the fiscal position of a processed order does not recompute
        order.fiscal_position_id = self.fpos_other
        self.assertEqual(order.lines.tax_ids, self.tax_20)
        order.fiscal_position_id = False
        self.assertEqual(order.lines.tax_ids, self.tax_20)

        # nor does it for a draft order: the taxes of its lines only change from the PoS
        draft_order = self._sync_order(self.product_10, customer=self.customer, draft=True)
        self.assertEqual(draft_order.state, 'draft')
        self.assertEqual(draft_order.lines.tax_ids, self.tax_25)
        draft_order.fiscal_position_id = False
        self.assertEqual(draft_order.lines.tax_ids, self.tax_25)

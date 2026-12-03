# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import Form, tagged

from odoo.addons.stock_account.tests.common import TestStockValuationCommon


@tagged('post_install', '-at_install')
class TestDropshipMargin(TestStockValuationCommon):

    _test_user_groups = (
        'sales_team.group_sale_salesman',  # sale.order margins are the subject
        'purchase.group_purchase_user',  # purchase order feeding the margin valuation
        'stock.group_stock_manager',  # dropship picking validation
        'product.group_product_manager',  # route and vendor price on the product
    )

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env['res.partner'].create({'name': 'Customer'})

    def test_dropship_fifo_purchase_price(self):
        """ Check that when the product is dropshipped, the purchase_price used is based on the unit
        price of the purchase order. A second dropship at 40 that is returned is deducted: 1 unit
        is delivered at 20 and 1 is still to deliver at the standard price of 10.
        """
        dropship_route = self.env.ref('stock_dropshipping.route_drop_shipping')
        self.product_fifo_auto.write({
            'seller_ids': [Command.create({'partner_id': self.vendor.id, 'price': 20})],
            'route_ids': [Command.link(dropship_route.id)]
        })
        # create and confirm SO and PO
        so = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({
                'product_id': self.product_fifo_auto.id,
                'product_uom_qty': 1.0,
            })],
        })
        so.action_confirm()
        po = self.env['purchase.order'].search([
            ('origin', '=', so.name),
            ('partner_id', '=', self.vendor.id),
        ], limit=1)
        po.button_confirm()

        # until dropship validation, purchase price of the sale order line is the product's standard price
        self.assertEqual(self.product_fifo_auto.standard_price, 10)
        self.assertEqual(so.order_line.purchase_price, 10)

        # after dropship validation, purchase price of the sale order line is the PO's unit cost
        so.picking_ids.button_validate()
        self.assertEqual(po.order_line.price_unit, 20)
        self.assertEqual(so.order_line.purchase_price, 20)

        self.product_fifo_auto.seller_ids.price = 40
        with Form(so) as so_form:
            with so_form.order_line.edit(0) as line:
                line.product_uom_qty = 2
        self.env['purchase.order'].search([('origin', '=', so.name), ('state', '=', 'draft')]).button_confirm()  # noqa: OLS03001
        dropship_2 = so.picking_ids.filtered(lambda picking: picking.state != 'done')
        dropship_2.button_validate()
        self._make_return(dropship_2.move_ids, 1)
        self.assertRecordValues(so.order_line, [{'qty_delivered': 1, 'purchase_price': 15}])

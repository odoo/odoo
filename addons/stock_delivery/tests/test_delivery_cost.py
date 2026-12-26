# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import common, Form

@common.tagged('post_install', '-at_install')
class TestDeliveryCost(common.TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_18 = cls.env['res.partner'].create({'name': 'My Test Customer'})
        cls.product_4 = cls.env['product.product'].create({'name': 'A product to deliver', 'weight': 1.0})
        cls.delivery_carrier = cls.env['delivery.carrier'].create({
            'name': 'Delivery Now Free Over 100',
            'fixed_price': 40,
            'delivery_type': 'in_house',
            'invoice_policy': 'real',
            'free_over': False,
        })

    def test_delivery_real_cost(self):
        """Ensure that the price is correctly set on the delivery line in the case of a Back Order
        """
        so = self.env['sale.order'].create({
            'partner_id': self.partner_18.id,
            'partner_invoice_id': self.partner_18.id,
            'partner_shipping_id': self.partner_18.id,
            'order_line': [(0, 0, {
                'name': 'PC Assamble + 2GB RAM',
                'product_id': self.product_4.id,
                'product_uom_qty': 2,
                'price_unit': 120.00,
            })],
        })

        delivery_wizard = Form(self.env['choose.delivery.carrier'].with_context({
            'default_order_id': so.id,
            'default_carrier_id': self.delivery_carrier.id,
        }))
        delivery_wizard.save().button_confirm()

        delivery_line = so.order_line.filtered('is_delivery')
        self.assertEqual(len(delivery_line), 1)
        self.assertEqual(
            delivery_line.price_unit,
            0,
            "The invoicing policy of the carrier is set to 'real cost' and that cost is not yet "
            "known, hence the 0 value"
        )
        so.action_confirm()

        picking = so.picking_ids[0]
        self.assertEqual(picking.carrier_id.id, so.carrier_id.id)
        picking.move_ids[0].quantity = 1.0
        self.assertGreater(picking.shipping_weight, 0.0)

        # Confirm picking for one quantiy and create a back order for the second
        picking.move_ids.picked = True
        picking._action_done()
        self.assertEqual(picking.carrier_price, 40.0)
        # Check that the delivery cost (previously set to 0) has been correctly updated
        self.assertEqual(delivery_line.price_unit, picking.carrier_price)

        # Confirm the back order
        bo = picking.backorder_ids
        bo.move_ids[0].quantity = 1.0
        self.assertGreater(bo.shipping_weight, 0.0)
        bo.move_ids.picked = True
        bo._action_done()
        self.assertEqual(bo.carrier_price, 40.0)

        new_delivery_line = so.order_line.filtered('is_delivery') - delivery_line
        self.assertEqual(len(new_delivery_line), 1)
        self.assertEqual(new_delivery_line.price_unit, bo.carrier_price)

    def test_delivery_real_cost_locked_so(self):
        """Real shipping cost must be pushed onto the delivery line after
        shipping when the SO is locked, while a regular write on the same
        protected fields must be blocked
        """
        self.env.user.group_ids += self.env.ref("sale.group_auto_done_setting")
        so = self.env['sale.order'].create({
            'partner_id': self.partner_18.id,
            'partner_invoice_id': self.partner_18.id,
            'partner_shipping_id': self.partner_18.id,
            'order_line': [(0, 0, {
                'name': 'PC Assemble + 2GB RAM',
                'product_id': self.product_4.id,
                'product_uom_qty': 1,
                'price_unit': 120.00,
            })],
        })

        delivery_wizard = Form(self.env['choose.delivery.carrier'].with_context({
            'default_order_id': so.id,
            'default_carrier_id': self.delivery_carrier.id,
        }))
        delivery_wizard.save().button_confirm()

        delivery_line = so.order_line.filtered('is_delivery')
        self.assertEqual(len(delivery_line), 1)
        self.assertEqual(delivery_line.price_unit, 0)
        so.action_confirm()
        self.assertTrue(so.locked)

        # Direct write on the locked delivery line (no context flag) must raise
        with self.assertRaises(UserError):
            delivery_line.write({'price_unit': 99.0})

        # Validating the picking sets the allow_delivery_cost_update context
        # so the real carrier price is written through the lock
        picking = so.picking_ids[0]
        picking.move_ids.quantity = 1.0
        picking.move_ids.picked = True
        picking._action_done()
        self.assertEqual(picking.carrier_price, 40.0)
        self.assertEqual(delivery_line.price_unit, picking.carrier_price)

    def test_delivery_real_cost_free_over_with_margins(self):
        """Margins must not be added to the real shipping cost once it is free."""
        self.delivery_carrier.write({'free_over': True, 'amount': 100, 'fixed_margin': 10})
        so = self.env['sale.order'].create({
            'partner_id': self.partner_18.id,
            'order_line': [Command.create({
                'product_id': self.product_4.id,
                'product_uom_qty': 1,
                'price_unit': 120.00,
            })],
        })
        delivery_wizard = Form(self.env['choose.delivery.carrier'].with_context({
            'default_order_id': so.id,
            'default_carrier_id': self.delivery_carrier.id,
        }))
        delivery_wizard.save().button_confirm()
        so.action_confirm()

        picking = so.picking_ids[0]
        picking.move_ids.quantity = 1.0
        picking.move_ids.picked = True
        picking._action_done()
        self.assertEqual(picking.carrier_price, 0.0)

    def test_delivery_real_cost_other_delivery_method(self):
        """The real cost of a picking shipped with another delivery method than the order's must not
        replace the estimated cost of the order's delivery method."""
        other_delivery_method = self.delivery_carrier.copy({
            'name': 'Other Delivery Method',
            'fixed_price': 25,
        })
        so = self.env['sale.order'].create({
            'partner_id': self.partner_18.id,
            'order_line': [Command.create({'product_id': self.product_4.id, 'product_uom_qty': 1})],
        })
        # Invoiced on the real cost: the delivery line is priced 0 until a picking is done.
        so.set_delivery_line(self.delivery_carrier, self.delivery_carrier.fixed_price)
        so.action_confirm()
        estimated_delivery_line = so.order_line.filtered('is_delivery')

        picking = so.picking_ids
        picking.carrier_id = other_delivery_method
        picking.move_ids.quantity = 1.0
        picking.move_ids.picked = True
        # Sends the picking to the shipper, then adds its real cost to the order.
        picking._action_done()

        self.assertEqual(estimated_delivery_line.price_unit, 0)
        self.assertRecordValues(so.order_line.filtered('is_delivery') - estimated_delivery_line, [
            {'name': 'Other Delivery Method', 'price_unit': 25},
        ])

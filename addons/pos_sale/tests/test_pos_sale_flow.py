# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import Form, tagged
from odoo.tools import format_date
from odoo.addons.payment.tests.common import PaymentCommon
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
<<<<<<< e5c6ca8d218c66ea36700b02b45e3fcede325d30
import uuid
||||||| 3e7e9bb969ca0561d3f94e994e30272911cdfbcd
from odoo.tests import Form
from odoo import fields, Command
from odoo.tools import format_date
=======
from odoo.addons.point_of_sale.tests.common import TestPoSCommon
from odoo.tests import Form
from odoo import fields, Command
from odoo.tools import format_date
>>>>>>> 60ca4018faeb1b3d1f5c8458472653130ad5ba7b


@tagged('post_install', '-at_install')
class TestPoSSale(TestPointOfSaleHttpCommon):
    @classmethod
    def get_default_groups(cls):
        groups = super().get_default_groups()
        return groups | cls.quick_ref('sales_team.group_sale_manager')

    def test_settle_order_with_kit(self):
        if not self.env["ir.module.module"].search([("name", "=", "mrp"), ("state", "=", "installed")]):
            self.skipTest("mrp module is required for this test")

        self.env.user.group_ids |= self.env.ref('mrp.group_mrp_user')
        self.kit = self.env['product.product'].create({
            'name': 'Pizza Chicken',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
        })

        self.component_a = self.env['product.product'].create({
            'name': 'Chicken',
            'is_storable': True,
            'available_in_pos': True,
            'uom_id': self.env.ref('uom.product_uom_gram').id,
            'lst_price': 10.0,
        })
        self.location = self.env['stock.location'].sudo().create({
            'name': 'Test location',
            'usage': 'internal',
        }).sudo(False)

        self.env['stock.quant']._update_available_quantity(self.component_a, self.location, 100000)

        bom_product_form = Form(self.env['mrp.bom'].sudo())
        if self.env.user._has_group('product.group_product_variant'):
            bom_product_form.product_id = self.kit
        bom_product_form.product_tmpl_id = self.kit.product_tmpl_id
        bom_product_form.product_qty = 1.0
        bom_product_form.type = 'phantom'
        with bom_product_form.bom_line_ids.new() as bom_line:
            bom_line.product_id = self.component_a
            bom_line.product_qty = 300.0
        self.bom_a = bom_product_form.save()

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': self.kit.id,
                'name': self.kit.name,
                'product_uom_qty': 10,
                'price_unit': self.kit.lst_price,
            })],
        })
        sale_order.action_confirm()
        picking = sale_order.picking_ids
        picking.move_ids.quantity = 300
        picking.move_ids.picked = True
        Form.from_action(self.env, picking.button_validate()).save().process()

        self.assertEqual(sale_order.order_line.qty_delivered, 1)

        self.pos_user.write({
            'group_ids': [
                (4, self.env.ref('stock.group_stock_user').id),
                (4, self.env.ref('sales_team.group_sale_salesman_all_leads').id),
                (4, self.env.ref('account.group_account_user').id),
                (4, self.env.ref('base.group_system').id), # FIXME refacto
            ]
        })
        self.main_pos_config.with_user(self.pos_user).open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSettleOrder', login="pos_user")

        #assert that sales order qty are correctly updated
        self.assertEqual(sale_order.order_line.qty_delivered, 3)
        self.assertEqual(sale_order.picking_ids[0].move_ids.product_qty, 2100) # 7 left to deliver => 300 * 7 = 2100
        self.assertEqual(sale_order.picking_ids[0].move_ids.quantity, 0)
        self.assertEqual(sale_order.picking_ids[1].move_ids.product_qty, 300)
        self.assertEqual(sale_order.picking_ids[1].move_ids.quantity, 300) # 1 delivered => 300 * 2 = 600

    def test_settle_order_with_incompatible_partner(self):
        """ If the partner of the sale order is not compatible with the current pos order,
            then a new pos order should be to settle the newly selected sale order.
        """

        product1 = self.env['product.product'].create({
            'name': 'product1',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10,
            'taxes_id': [Command.clear()],
        })
        product2 = self.env['product.product'].create({
            'name': 'product2',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 11,
            'taxes_id': [Command.clear()],
        })
        partner_1 = self.env['res.partner'].create({'name': 'Test Partner 1'})
        partner_2 = self.env['res.partner'].create({'name': 'Test Partner 2'})
        self.env['sale.order'].sudo().create({
            'partner_id': partner_1.id,
            'partner_shipping_id': partner_2.id,
            'order_line': [(0, 0, {'product_id': product1.id})],
        })
        self.env['sale.order'].sudo().create({
            'partner_id': partner_1.id,
            'partner_shipping_id': partner_1.id,
            'order_line': [(0, 0, {'product_id': product2.id})],
        })
        self.main_pos_config.open_ui()
        self.start_pos_tour('PosSettleOrderIncompatiblePartner', login="accountman")

    def test_settle_order_with_different_product(self):
        """This test create an order and settle it in the PoS. But only one of the product is delivered.
            And we need to make sure the quantity are correctly updated on the sale order.
        """
        #create 2 products
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
        })
        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
        })
        #create a sale order with 2 lines
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            }), (0, 0, {
                'product_id': product_b.id,
                'name': product_b.name,
                'product_uom_qty': 1,
                'price_unit': product_b.lst_price,
            }), (0, 0, {
                # Add this line to test that it should not cause any issue when settling this order.
                'name': 'section line',
                'display_type': 'line_section',
            })],
        })
        sale_order.action_confirm()

        self.assertEqual(sale_order.order_line[0].qty_delivered, 0)
        self.assertEqual(sale_order.order_line[1].qty_delivered, 0)

        self.main_pos_config.open_ui()
        self.main_pos_config.current_session_id.update_stock_at_closing = True
        self.start_pos_tour('PosSettleOrder2', login="accountman")

        sale_order = self.env['sale.order'].browse(sale_order.id)
        self.assertEqual(sale_order.order_line[0].qty_delivered, 1)
        self.assertEqual(sale_order.order_line[1].qty_delivered, 0)
        orderline_product_a = sale_order.order_line.filtered(lambda l: l.product_id.id == product_a.id)
        orderline_product_b = sale_order.order_line.filtered(lambda l: l.product_id.id == product_b.id)
        # nothing to deliver for product a because already handled in pos.
        self.assertEqual(orderline_product_a.move_ids.product_uom_qty, 0)
        # 1 item to deliver for product b.
        self.assertEqual(orderline_product_b.move_ids.product_uom_qty, 1)

    def test_downpayment_refund(self):
        #create a sale order
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 1,
                'price_unit': 100,
            })],
        })
        sale_order.action_confirm()
        #set downpayment product in pos config
        self.downpayment_product = self.env['product.product'].create({
            'name': 'Down Payment',
            'available_in_pos': True,
            'type': 'service',
        })
        self.main_pos_config.write({
            'down_payment_product_id': self.downpayment_product.id,
        })
        self.main_pos_config.open_ui()
        self.start_pos_tour('PosRefundDownpayment', login="accountman")
        self.assertEqual(len(sale_order.order_line), 3)
        self.assertEqual(sale_order.order_line[2].qty_invoiced, 0)
        self.assertEqual(sale_order.order_line[2].price_unit, 0)
        self.assertEqual(sale_order.amount_invoiced, 0)
        payment = self.env['sale.advance.payment.inv'].with_context(
            active_model='sale.order',
            active_ids=sale_order.ids,
            active_id=sale_order.id,
        ).create({
            'advance_payment_method': 'delivered',
        })
        payment.create_invoices()
        self.assertEqual(sale_order.invoice_ids.amount_untaxed, 100)

    def test_settle_order_unreserve_order_lines(self):
        #create a product category that use the closest location for the removal strategy
        self.removal_strategy = self.env['product.removal'].search([('method', '=', 'closest')], limit=1)
        self.product_category = self.env['product.category'].create({
            'name': 'Product Category',
            'removal_strategy_id': self.removal_strategy.id,
        })

        self.product = self.env['product.product'].create({
            'name': 'Product',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
            'taxes_id': False,
            'categ_id': self.product_category.id,
        })

        #create 2 stock location Shelf 1 and Shelf 2
        self.warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        self.shelf_1, self.shelf_2 = self.env['stock.location'].sudo().create([{
            'name': 'Shelf 1',
            'usage': 'internal',
            'location_id': self.warehouse.lot_stock_id.id,
        }, {
            'name': 'Shelf 2',
            'usage': 'internal',
            'location_id': self.warehouse.lot_stock_id.id,
        }]).sudo(False)

        quants = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product.id,
            'inventory_quantity': 2,
            'location_id': self.shelf_1.id,
        })
        quants |= self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product.id,
            'inventory_quantity': 5,
            'location_id': self.shelf_2.id,
        })
        quants.action_apply_inventory()

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'name': self.product.name,
                'product_uom_qty': 4,
                'price_unit': self.product.lst_price,
            })],
        })
        sale_order.action_confirm()

        self.assertEqual(sale_order.order_line.move_ids.move_line_ids[0].quantity, 2)
        self.assertEqual(sale_order.order_line.move_ids.move_line_ids[0].location_id.id, self.shelf_1.id)
        self.assertEqual(sale_order.order_line.move_ids.move_line_ids[1].quantity, 2)
        self.assertEqual(sale_order.order_line.move_ids.move_line_ids[1].location_id.id, self.shelf_2.id)

        self.main_pos_config.company_id.write({'point_of_sale_update_stock_quantities': 'real'})
        self.main_pos_config.open_ui()
        self.start_pos_tour('PosSettleOrderRealTime', login="accountman")
        self.main_pos_config.current_session_id.close_session_from_ui()
        pos_order = self.env['pos.order'].search([], order='id desc', limit=1)
        self.assertEqual(pos_order.picking_ids.move_line_ids[0].quantity, 2)
        self.assertEqual(pos_order.picking_ids.move_line_ids[0].location_id.id, self.shelf_1.id)
        self.assertEqual(pos_order.picking_ids.move_line_ids[1].quantity, 2)
        self.assertEqual(pos_order.picking_ids.move_line_ids[1].location_id.id, self.shelf_2.id)
        self.assertEqual(sale_order.order_line.move_ids.move_lines_count, 0)

    def test_settle_order_with_multistep_delivery(self):
        """This test create an order and settle it in the PoS. It also uses multistep delivery
            and we need to make sure that all the picking are cancelled if the order is fully delivered.
        """

        #get the warehouse
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        warehouse.sudo().delivery_steps = 'pick_pack_ship'

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
        })
        self.env['stock.quant']._update_available_quantity(product_a, warehouse.lot_stock_id, 1)

        #create a sale order with 2 lines
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })
        sale_order.action_confirm()

        self.assertEqual(sale_order.order_line[0].qty_delivered, 0)

        self.main_pos_config.open_ui()
        self.start_pos_tour('PosSettleOrder3', login="accountman")

        self.assertEqual(sale_order.order_line[0].qty_delivered, 1)
        self.assertEqual(sale_order.picking_ids.mapped('state'), ['cancel'])

    def test_pos_not_groupable_product(self):
        #Create a UoM Category that is not pos_groupable
        uom = self.env['uom.uom'].create({
            'name': 'Test',
        })
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
            'uom_id': uom.id,
        })
        #create a sale order with product_a
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 3.5,
                'price_unit': 8,  # manually set a different price than the lst_price
                'discount': 10,
            })],
        })
        self.assertEqual(sale_order.amount_total, 28.98)  # 3.5 * 8 * 1.15 * 90%
        self.main_pos_config.open_ui()
        self.start_pos_tour('PosSettleOrderNotGroupable', login="accountman")

    def test_import_lot_groupable_and_non_groupable(self):
        """
        Test importing a Sale Order in POS containing both groupable and non-groupable
        lot-tracked products, each with quantities exceeding available lots.
        Ensures the POS correctly handles lot selection and grouping behavior.
        """
        non_groupable_uom = self.env['uom.uom'].create({
            'name': 'Non groupable',
            'is_pos_groupable': False,
        })
        groupable_product, non_groupable_product = self.env['product.product'].create([{
            'name': name,
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
            'tracking': 'lot',
            'taxes_id': False,
        } for name in ('Groupable Product', 'Non Groupable Product')])
        non_groupable_product.uom_id = non_groupable_uom.id

        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        stock_location = warehouse.lot_stock_id
        non_groupable_lot, groupable_lot = self.env['stock.lot'].create([{
            'name': f'LOT {product.name}',
            'product_id': product.id,
            'company_id': self.env.company.id,
        } for product in (non_groupable_product, groupable_product)])
        self.env['stock.quant'].with_context(inventory_mode=True).create([{
            'product_id': lot.product_id.id,
            'inventory_quantity': 2,
            'location_id': stock_location.id,
            'lot_id': lot.id,
        } for lot in (non_groupable_lot, groupable_lot)]).action_apply_inventory()

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [
                Command.create({
                    'product_id': non_groupable_product.id,
                    'name': non_groupable_product.name,
                    'product_uom_qty': 3,
                }),
                Command.create({
                    'product_id': groupable_product.id,
                    'name': groupable_product.name,
                    'product_uom_qty': 3,
                }),
            ],
        })
        sale_order.action_confirm()
        self.assertEqual(sale_order.amount_total, 60)

        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_import_lot_groupable_and_non_groupable', login="accountman")

    def test_customer_notes(self):
        """This test create an order and settle it in the PoS. It also uses multistep delivery
            and we need to make sure that all the picking are cancelled if the order is fully delivered.
        """

        #create a sale order with 2 customer notes
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'note': 'Customer note 1',
            'order_line': [(0, 0, {
                'product_id': self.whiteboard_pen.product_variant_id.id,
                'name': self.whiteboard_pen.name,
                'product_uom_qty': 1,
                'price_unit': self.whiteboard_pen.product_variant_id.lst_price,
            }), (0, 0, {
                'name': 'Customer note 2',
                'display_type': 'line_note',
            }), (0, 0, {
                'name': 'Customer note 3',
                'display_type': 'line_note',
            })],
        })

        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        self.start_pos_tour('PosSettleOrderWithNote', login="accountman")

    def test_order_sales_count(self):
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id
        partner_1 = self.env['res.partner'].create({'name': 'Test Partner'})
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': partner_1.id,
            'pricelist_id': partner_1.property_product_pricelist.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.desk_pad.product_variant_id.id,
                'price_unit': self.desk_pad.product_variant_id.lst_price,
                'discount': 0.0,
                'qty': 1.0,
                'tax_ids': [],
                'price_subtotal': self.desk_pad.product_variant_id.lst_price,
                'price_subtotal_incl': self.desk_pad.product_variant_id.lst_price,
            })],
            'amount_total': self.desk_pad.product_variant_id.lst_price,
            'amount_tax': 0.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
            'last_order_preparation_change': '{}'
        })
        payment_context = {"active_ids": order.ids, "active_id": order.id}
        order_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': order.amount_total,
            'payment_method_id': current_session.payment_method_ids[0].id,
        })
        order_payment.with_context(**payment_context).check()

        current_session.close_session_from_ui()
        self.env.flush_all()
        self.env.user.group_ids += self.quick_ref('sales_team.group_sale_salesman')
        self.assertEqual(self.desk_pad.sales_count, 1)

    def test_untaxed_invoiced_amount(self):
        """Make sure that orders invoiced in the pos gets their untaxed invoiced
           amount updated accordingly"""

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
            'taxes_id': [],
        })

        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'available_in_pos': True,
            'lst_price': 5.0,
            'taxes_id': [],
        })

        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            }), (0, 0, {
                'product_id': product_b.id,
                'name': product_b.name,
                'product_uom_qty': 1,
                'price_unit': product_b.lst_price,
            })],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id

        pos_order = {
           'amount_paid': 10,
           'amount_return': 0,
           'amount_tax': 0,
           'amount_total': 10,
           'date_order': fields.Datetime.to_string(fields.Datetime.now()),
           'fiscal_position_id': False,
           'to_invoice': True,
           'partner_id': partner_test.id,
           'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
           'lines': [[0,
             0,
             {'discount': 0,
              'pack_lot_ids': [],
              'price_unit': 10,
              'product_id': product_a.id,
              'price_subtotal': 10,
              'price_subtotal_incl': 10,
              'sale_order_line_id': sale_order.order_line[0].id,
              'sale_order_origin_id': sale_order.id,
              'qty': 1,
              'tax_ids': []}]],
           'session_id': current_session.id,
           'payment_ids': [[0,
             0,
             {'amount': 10,
              'name': fields.Datetime.now(),
              'payment_method_id': self.main_pos_config.payment_method_ids[0].id}]],
           'user_id': self.env.uid,
            }

        self.env['pos.order'].sync_from_ui([pos_order])
        self.assertEqual(sale_order.order_line[0].untaxed_amount_invoiced, 10, "Untaxed invoiced amount should be 10")
        self.assertEqual(sale_order.order_line[1].untaxed_amount_invoiced, 0, "Untaxed invoiced amount should be 0")

    def test_order_does_not_remain_in_list(self):
        """Verify that a paid order doesn't remain in the orders list"""

        # Create a sale order
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': self.whiteboard_pen.product_variant_id.id,
                'name': self.whiteboard_pen.name,
                'product_uom_qty': 1,
                'price_unit': 100,
            })],
        })

        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosOrderDoesNotRemainInList', login="accountman")

    def test_settle_draft_order_service_product(self):
        """
        Checks that, when settling a draft order (quotation), the quantity set on the corresponding
        PoS order, for service products, is set correctly.
        """

        product_a = self.env['product.product'].create({
            'name': 'Test service product',
            'available_in_pos': True,
            'type': 'service',
            'invoice_policy': 'order',
            'lst_price': 50.0,
            'taxes_id': [],
        })

        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })

        self.assertEqual(sale_order.state, 'draft')

        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSettleDraftOrder', login="accountman")
        self.assertEqual(sale_order.state, 'sale')

    def test_settle_order_change_customer(self):
        """
        When settling an order, the price set on the sol shouldn't reset to
        the sale price of the product when changing customer.
        """
        self.product_a.lst_price = 150
        self.product_a.taxes_id = None
        self.product_a.available_in_pos = True
        self.product_a.name = 'Product A'
        self.env['res.partner'].create({'name': 'A Test Partner AAA'})
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner BBB'}).id,
            'order_line': [(0, 0, {
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 1,
                'price_unit': 100,
            })],
        })
        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSettleCustomPrice', login="accountman")

    def test_so_with_downpayment(self):
        self.product_a.available_in_pos = True
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [
                (0, 0, {
                    'name': self.product_a.name,
                    'product_id': self.product_a.id,
                    'product_uom_qty': 10.0,
                    'price_unit': 100,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()

        self.env['sale.advance.payment.inv'].sudo().create({
            'advance_payment_method': 'fixed',
            'fixed_amount': 20,
            'sale_order_ids': so.ids,
        }).create_invoices()
        # Invoice the delivered part from the down payment
        down_payment_invoices = so.invoice_ids
        down_payment_invoices.action_post()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.down_payment_product_id.write({'active': True})
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PoSSaleOrderWithDownpayment', login="accountman")

    def test_settle_so_without_downpayment_product(self):
        self.product_a.available_in_pos = True
        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({'product_id': self.product_a.id})],
        })
        so.action_confirm()
        self.env['sale.advance.payment.inv'].create({
            'advance_payment_method': 'fixed',
            'fixed_amount': 20,
            'sale_order_ids': so.ids,
        }).create_invoices()
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_settle_so_without_downpayment_product', login="accountman")

    def test_downpayment_with_taxed_product(self):
        tax_1 = self.env['account.tax'].create({
            'name': '10',
            'amount': 10,
        })

        tax_2 = self.env['account.tax'].create({
            'name': '5 incl',
            'amount': 5,
            'price_include_override': 'tax_included',
        })

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
            'taxes_id': [tax_1.id],
        })

        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'available_in_pos': True,
            'lst_price': 5.0,
            'taxes_id': [tax_2.id],
        })

        product_c = self.env['product.product'].create({
            'name': 'Product C',
            'available_in_pos': True,
            'lst_price': 15.0,
            'taxes_id': [],
        })
        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            }), (0, 0, {
                'product_id': product_b.id,
                'name': product_b.name,
                'product_uom_qty': 1,
                'price_unit': product_b.lst_price,
            }), (0, 0, {
                'product_id': product_c.id,
                'name': product_c.name,
                'product_uom_qty': 1,
                'price_unit': product_c.lst_price,
            })],
        })
        sale_order.action_confirm()

        self.downpayment_product = self.env['product.product'].create({
            'name': 'Down Payment',
            'available_in_pos': True,
            'type': 'service',
            'taxes_id': [],
        })
        self.main_pos_config.write({
            'down_payment_product_id': self.downpayment_product.id,
        })
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PoSDownPaymentLinesPerTax', login="accountman")

        # We check the content of the invoice to make sure Product A/B/C only appears only once
        invoice_pdf_content = str(self.env['pos.order'].search([]).account_move._get_invoice_legal_documents('pdf', allow_fallback=True).get('content'))
        self.assertEqual(invoice_pdf_content.count('Product A'), 1)
        self.assertEqual(invoice_pdf_content.count('Product B'), 1)
        self.assertEqual(invoice_pdf_content.count('Product C'), 1)

        downpayment_lines = sale_order.order_line.filtered(lambda l: l.product_id == self.downpayment_product)
        self.assertEqual(len(downpayment_lines), 3)
        for order_line in downpayment_lines:
            order_line = order_line.with_context(lang=partner_test.lang)
            self.assertIn(format_date(order_line.env, order_line.order_id.date_order), order_line.name)

    def test_settle_so_with_non_pos_groupable_uom(self):
        """
        For products with a non-groupable PoS UoM (e.g., Kg), ensure that when a SO
        uses another UoM (e.g., g), the PoS correctly displays the quantity converted
        back to the original UoM.
        """
        self.component_kg = self.env['product.product'].create({
            'name': 'Pomme de Terre',
            'is_storable': True,
            'available_in_pos': True,
            'taxes_id': False,
            'lst_price': 10.0,
            'uom_id': self.env.ref('uom.product_uom_kgm').id,
        })

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': self.component_kg.id,
                'name': self.component_kg.name,
                'product_uom_qty': 500,
                'product_uom_id': self.env.ref('uom.product_uom_gram').id,
                'price_unit': 0.01,
            })],
        })
        sale_order.action_confirm()

        self.start_pos_tour('test_settle_so_with_non_pos_groupable_uom')

    def test_settle_so_price_unit_not_rounded(self):
        lang = self.env['res.lang'].search([('code', '=', self.pos_user.lang)])
        lang.write({'thousands_sep': '.', 'decimal_point': ','})
        product = self.env['product.product'].create({
            'name': 'Cable',
            'available_in_pos': True,
            'taxes_id': False,
            'lst_price': 0.1838,
        })
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': product.id,
                'product_uom_qty': 100,
                'price_unit': 0.1838,
                'discount': 10,
            })],
        })
        self.assertEqual(sale_order.amount_total, 16.54)
        self.start_pos_tour('test_settle_so_price_unit_not_rounded')

    def test_settle_so_with_pos_downpayment(self):
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [
                (0, 0, {
                    'name': self.product_a.name,
                    'product_id': self.product_a.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 100,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()

        # Apply 10% down payment
        self.main_pos_config.open_ui()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PoSApplyDownpayment', login="accountman")

        invoice = so._create_invoices(final=True)
        invoice.action_post()
        self.assertEqual(invoice.amount_total, 90)

    def test_downpayment_invoice_line_name(self):
        """When a down payment is invoiced straight from the POS, the invoice is
        generated inside super().sync_from_ui, before the down-payment POS line
        gets linked to a sale order line. At that point sale_order_line_id is
        empty, so the invoice line name must not fall back to False (a False name
        breaks the UBL/e-invoice export)."""
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [
                (0, 0, {
                    'name': self.product_a.name,
                    'product_id': self.product_a.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 100,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()

        self.main_pos_config.open_ui()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.start_pos_tour('PoSApplyDownpaymentInvoice')

        pos_order = so.pos_order_line_ids.order_id
        invoice_line = pos_order.account_move.invoice_line_ids.filtered(
            lambda l: l.product_id == self.main_pos_config.down_payment_product_id)
        self.assertTrue(invoice_line, "The down payment should have been invoiced")
        self.assertTrue(invoice_line.name, "The down-payment invoice line must have a name")

    def test_ship_later_no_default(self):
        """ Verify that when settling an order the ship later is not activated by default"""
        product = self.env['product.product'].create({
            'name': 'Product',
            'available_in_pos': True,
            'lst_price': 10.0,
            'taxes_id': False,
        })

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product.id,
                'name': product.name,
                'product_uom_qty': 4,
                'price_unit': product.lst_price,
            })],
        })
        sale_order.action_confirm()
        self.main_pos_config.write({'ship_later': True})
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosShipLaterNoDefault', login="accountman")

    def test_order_sale_team(self):
        self.env['product.product'].create({
            'name': 'Test Product',
            'available_in_pos': True,
            'lst_price': 100.0,
            'taxes_id': False,
        })
        sale_team = self.env['crm.team'].create({'name': 'Test team'})
        self.main_pos_config.write({'crm_team_id': sale_team})
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSaleTeam', login="accountman")
        order = self.env['pos.order'].search([])
        self.assertEqual(len(order), 1)
        self.assertEqual(order.crm_team_id, sale_team)

    def test_show_orders_for_pos_currency_only(self):
        currency = self.env['res.currency'].create({
            'name': 'C',
            'symbol': 'C',
            'rounding': 0.01,
            'currency_unit_label': 'Curr',
            'rate': 1,
        })
        pricelist = self.env['product.pricelist'].create({
            'name': 'Pricelist Different Currency',
            'currency_id': currency.id,
        })
        product = self.env['product.product'].create({
            'name': 'Product',
            'available_in_pos': True,
            'lst_price': 10,
            'taxes_id': False,
        })
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product.id,
                'name': product.name,
                'product_uom_qty': 4,
                'price_unit': product.lst_price,
            })],
            'pricelist_id': pricelist.id
        })
        sale_order.action_confirm()
        self.main_pos_config.with_user(self.pos_admin).open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosOrdersListDifferentCurrency', login="pos_admin")

    def test_downpayment_amount_to_invoice(self):
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 100.0,
            'taxes_id': [],
        })
        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })
        sale_order.action_confirm()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PoSDownPaymentAmount', login="accountman")
        self.assertEqual(sale_order.amount_to_invoice, 80.0, "Downpayment amount not considered!")
        self.assertEqual(sale_order.amount_invoiced, 20.0, "Downpayment amount not considered!")

        self.assertEqual(sale_order.order_line[2].price_unit, 20)

        # Update delivered quantity of SO line
        sale_order.order_line[0].write({'qty_delivered': 1.0})

        # Let's do the invoice for the remaining amount
        self.env['sale.advance.payment.inv'].sudo().with_context({
            'active_model': 'sale.order',
            'active_ids': [sale_order.id],
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id,
        }).create({}).create_invoices()

        # Confirm all invoices
        sale_order.invoice_ids.action_post()
        self.assertEqual(sale_order.order_line[2].price_unit, 20)

    def test_settle_order_with_multistep_delivery_receipt(self):
        """This test create an order and settle it in the PoS. It also uses multistep delivery
            and we need to make sure that all the picking are cancelled if the order is fully delivered.
        """
        if not self.env["ir.module.module"].search([("name", "=", "purchase"), ("state", "=", "installed")]):
            self.skipTest("purchase module is required for this test")

        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        warehouse.delivery_steps = 'pick_pack_ship'
        warehouse.reception_steps = 'three_steps'
        self.env.ref('stock.route_warehouse0_mto').active = True
        route_buy = self.env.ref('purchase_stock.route_warehouse0_buy')
        route_mto = self.env.ref('stock.route_warehouse0_mto')
        route_mto.rule_ids.procure_method = 'mts_else_mto'
        self.partner_test = self.env['res.partner'].create({
            'name': 'Partner Test A',
            'is_company': True,
            'street': '77 Santa Barbara Rd',
            'city': 'Pleasant Hill',
            'country_id': self.env.ref('base.nl').id,
            'zip': '1105AA',
            'state_id': False,
            'email': 'acme.corp82@example.com',
            'phone': '(603)-996-3829',
        })

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
            'seller_ids': [(0, 0, {
                'partner_id': self.partner_test.id,
                'min_qty': 1.0,
                'price': 1.0,
            })],
            'route_ids': [(6, 0, [route_buy.id, route_mto.id])],
        })

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })
        sale_order.action_confirm()

        # We validate the purchase and receipt steps
        po = sale_order._get_purchase_orders()
        po.button_confirm()
        picking = po.picking_ids
        # validate the 3 picking in order
        picking.button_validate()
        picking = picking._get_next_transfers()
        picking.button_validate()
        picking = picking._get_next_transfers()
        picking.button_validate()

        self.main_pos_config.ship_later = True
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSettleOrder4', login="accountman")

        self.assertEqual(sale_order.picking_ids[0].state, 'cancel')
        self.assertEqual(sale_order.pos_order_line_ids.order_id.picking_ids.state, 'assigned')
        self.assertEqual(self.env['purchase.order.line'].search_count([('product_id', '=', product_a.id)]), 1)

    def test_pos_sale_warnings(self):
        self.env['res.partner'].create([
            {'name': 'A Test Customer 1', 'sale_warn_msg': 'Highly infectious disease'},
            {'name': 'A Test Customer 2', 'sale_warn_msg': 'Cannot afford our services'}
        ])
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSaleWarning', login="accountman")

    def test_downpayment_invoice(self):
        """This test check that users that don't have the pos user group can invoice downpayments"""
        self.env['res.partner'].create({'name': 'Test Partner AAA'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner BBB'}).id,
            'order_line': [(0, 0, {
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 1,
                'price_unit': 100,
                'tax_ids': False,
            })],
        })
        sale_order.action_confirm()

        self.env['sale.advance.payment.inv'].sudo().with_context({
            'active_model': 'sale.order',
            'active_ids': [sale_order.id],
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id,
        }).create({
            'advance_payment_method': 'fixed',
            'fixed_amount': 100,
        }).create_invoices()

        selected_groups = self.user.group_ids
        self.user.group_ids = self.env.ref('account.group_account_manager') + self.env.ref('sales_team.group_sale_salesman_all_leads')

        downpayment_line = sale_order.order_line.filtered(lambda l: l.is_downpayment and not l.display_type)
        downpayment_invoice = downpayment_line.order_id.order_line.invoice_lines.move_id
        downpayment_invoice.action_post()
        self.user.group_ids = selected_groups
        self.assertEqual(downpayment_line.price_unit, 100)

    def test_downpayment_invoice_link(self):
        # Test to check if the final invoice generated from an SO is correctly linked to the downpayment invoice.

        tax = self.env['account.tax'].create({
            'name': 'Base Tax',
            'amount': 15,
        })
        customer = self.env['res.partner'].create({'name': 'Test Partner A'})
        sale_orders = self.env['sale.order'].create([{
            'partner_id': customer.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 1,
                'price_unit': 100,
                'tax_ids': [tax.id],
            })],
        } for _ in range(2)])

        sale_orders.action_confirm()

        # CASE 1: downpayment generated in POS, invoice settled in backend
        sale_order = sale_orders[1]
        self.main_pos_config.open_ui()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.start_pos_tour('PoSApplyDownpaymentInvoice')

        downpayment_invoice = sale_order.pos_order_line_ids.order_id.account_move
        self.assertTrue(downpayment_invoice._is_downpayment())

        self.env['sale.advance.payment.inv'].with_context({
            'active_model': 'sale.order',
            'active_ids': [sale_order.id],
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id,
        }).create({}).create_invoices()

        final_invoice_downpayment_line = sale_order.invoice_ids.invoice_line_ids.filtered(lambda r: r.quantity < 0)

        self.assertEqual(
            final_invoice_downpayment_line._get_downpayment_lines(),
            downpayment_invoice.invoice_line_ids,
        )

        final_invoice_downpayment_line.move_id.action_post()
        self.assertEqual(sale_order.amount_to_invoice, 0.0)

        # CASE 2: downpayment generated in POS, invoice settled in POS
        sale_order = sale_orders[0]
        self.start_pos_tour('PoSApplyDownpaymentInvoice2')

        downpayment_invoice = sale_order.pos_order_line_ids.order_id.account_move
        self.assertTrue(downpayment_invoice._is_downpayment())

        self.start_pos_tour('PosSettleAndInvoiceOrder2')

        final_invoice_downpayment_line = sale_order.pos_order_line_ids[-1].order_id.account_move.invoice_line_ids.filtered(lambda r: r.quantity < 0)

        self.assertEqual(
            final_invoice_downpayment_line._get_downpayment_lines(),
            downpayment_invoice.invoice_line_ids,
        )
        for line in downpayment_invoice.invoice_line_ids.filtered(self.main_pos_config.down_payment_product_id.id == "product_id"):
            self.assertTrue(line.is_downpayment)

    def test_settle_order_ship_later_effect_on_so(self):
        """This test create an order, settle it in the PoS and ship it later.
            We need to make sure that the quantity delivered on the original sale is updated correctly,
            And that no picking is created for the original sale order, as the PoS picking delivers it.
        """

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
        })

        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'available_in_pos': True,
            'lst_price': 5.0,
        })

        partner_test = self.env['res.partner'].create({
            'name': 'Test Partner',
            'city': 'San Francisco',
            'state_id': self.env.ref('base.state_us_5').id,
            'country_id': self.env.ref('base.us').id,
            'zip': '94134',
            'street': 'Rue du burger',
        })

        sale_order_single = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })

        sale_order_multi = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            }), (0, 0, {
                'product_id': product_b.id,
                'name': product_b.name,
                'product_uom_qty': 1,
                'price_unit': product_b.lst_price,
            })],
        })
        self.assertEqual(sale_order_single.order_line[0].qty_delivered, 0)

        self.main_pos_config.ship_later = True
        self.main_pos_config.with_user(self.pos_user).open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSettleOrderShipLater', login="accountman")

        self.assertFalse(sale_order_single.picking_ids)
        self.assertEqual(len(sale_order_single.pos_order_line_ids.order_id.picking_ids), 1)
        self.assertEqual(sale_order_single.pos_order_line_ids.order_id.picking_ids.state, "assigned")

        # The pos order is being shipped later so the qty_delivered should still be 0
        self.assertEqual(sale_order_single.order_line[0].qty_delivered, 0)

        # We validate the delivery of the order, now the qty_delivered should be 1
        pickings = sale_order_single.pos_order_line_ids.order_id.picking_ids
        pickings.move_ids.quantity = 1
        pickings.button_validate()
        self.assertEqual(sale_order_single.order_line[0].qty_delivered, 1)

        # multi line order checks
        self.assertEqual(sale_order_multi.order_line[0].qty_delivered, 0)
        self.assertEqual(sale_order_multi.order_line[1].qty_delivered, 0)

        self.assertFalse(sale_order_multi.picking_ids)
        self.assertEqual(len(sale_order_multi.pos_order_line_ids.order_id.picking_ids), 1)
        self.assertEqual(sale_order_multi.pos_order_line_ids.order_id.picking_ids.state, "assigned")

    def test_draft_pos_order_linked_sale_order(self):
        """This test create an order and settle it in the PoS. It will let the PoS order in draft state.
           As the order is still in draft state it shouldn't have impact on invoiced qty of the linked sale order.
        """

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
        })

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner BBB'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSettleOrder5', login="accountman")
        self.assertEqual(sale_order.order_line.qty_invoiced, 0)
        self.assertEqual(sale_order.order_line.qty_delivered, 0)

    def test_settle_quotation_delivered_qty(self):
        """ Test if a quotation (unconfirmed sale order) is settled in the PoS, the delivered quantity is updated correctly """

        product1 = self.env['product.product'].create({
            'name': 'product1',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10,
            'taxes_id': [Command.clear()],
        })
        partner_1 = self.env['res.partner'].create({'name': 'Test Partner 1'})
        order = self.env['sale.order'].sudo().create({
            'partner_id': partner_1.id,
            'order_line': [Command.create({'product_id': product1.id})],
        })
        self.main_pos_config.open_ui()
        self.start_pos_tour('PoSSettleQuotation', login="accountman")
        self.assertEqual(order.order_line.qty_delivered, 1)

    def test_edit_invoice_with_pos_order(self):
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id
        partner_1 = self.env['res.partner'].create({'name': 'Test Partner'})

        pos_order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': partner_1.id,
            'pricelist_id': partner_1.property_product_pricelist.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.desk_pad.product_variant_id.id,
                'price_unit': self.desk_pad.product_variant_id.lst_price,
                'discount': 0.0,
                'qty': 1.0,
                'tax_ids': [],
                'price_subtotal': self.desk_pad.product_variant_id.lst_price,
                'price_subtotal_incl': self.desk_pad.product_variant_id.lst_price,
            })],
            'amount_total': self.desk_pad.product_variant_id.lst_price,
            'amount_tax': 0.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
            'last_order_preparation_change': '{}'
        })

        # generate an invoice for pos order
        res = pos_order.action_pos_order_invoice()
        self.assertIn('res_id', res, "Invoice should be created")
        self.assertEqual(res['res_id'], pos_order.account_move.id)

        invoice = pos_order.account_move
        self.assertEqual(invoice.state, 'posted')

        # when clicking on draft button, it must keep posted because if the pos is open
        # we cannot cancel the invoice.
        invoice.button_draft()
        self.assertEqual(invoice.state, 'posted')

    def test_pos_order_and_invoice_amounts(self):
        payment_term = self.env['account.payment.term'].create({
            'name': "early_payment_term",
            'discount_percentage': 10,
            'discount_days': 10,
            'early_discount': True,
            'early_pay_discount_computation': 'mixed',
            'line_ids': [Command.create({
                'value': 'percent',
                'nb_days': 0,
                'value_amount': 100,
            })]
        })
        partner_test = self.env['res.partner'].create({
            'name': 'AAA - Test Partner invoice',
            'property_payment_term_id': payment_term.id,
        })

        tax = self.env['account.tax'].create({
            'name': 'Tax 10%',
            'amount': 10,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
        })
        test_product = self.env['product.product'].create({
            'name': 'Product Test',
            'available_in_pos': True,
            'list_price': 1000,
            'taxes_id': [(6, 0, [tax.id])],
        })

        self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [
                Command.create({
                    'product_id': test_product.id,
                    'price_unit': test_product.lst_price,
                }),
            ],
        })

        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'POSSalePaymentScreenInvoiceOrder', login="accountman")

        order = self.env['pos.order'].search([('partner_id', '=', partner_test.id)], limit=1)
        self.assertTrue(order)
        self.assertEqual(order.partner_id, partner_test)

        invoice = self.env['account.move'].search([('invoice_origin', '=', order.pos_reference)], limit=1)
        self.assertTrue(invoice)
        self.assertFalse(invoice.invoice_payment_term_id)

        self.assertAlmostEqual(order.amount_total, invoice.amount_total, places=2, msg="Order and Invoice amounts do not match.")

    def test_settle_cancelled_sale_order(self):
        """When settling a cancelled (reset to draft) SO in PoS,
        the PoS picking should include moves for its products."""

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
            'taxes_id': [Command.clear()],
        })
        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 20.0,
            'taxes_id': [Command.clear()],
        })
        partner = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [
                Command.create({'product_id': product_a.id, 'product_uom_qty': 1}),
                Command.create({'product_id': product_b.id, 'product_uom_qty': 1}),
            ],
        })
        sale_order.action_confirm()
        sale_order._action_cancel()
        sale_order.action_draft()

        self.main_pos_config.open_ui()
        self.start_pos_tour('test_settle_cancelled_sale_order', login="accountman")

        pos_order = sale_order.pos_order_line_ids.order_id
        pos_shipped_products = pos_order.picking_ids.filtered(lambda p: p.state == 'done').move_ids.product_id
        self.assertEqual(pos_shipped_products, product_a | product_b)

    def test_settle_order_with_lot(self):
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        stock_location = warehouse.lot_stock_id
        product = self.env['product.product'].create({
            'name': 'Product A',
            'tracking': 'serial',
            'is_storable': True,
            'lst_price': 10,
        })

        lot1 = self.env['stock.lot'].create({
            'name': '1001',
            'product_id': product.id,
            'company_id': self.env.company.id,
        })
        lot2 = self.env['stock.lot'].create({
            'name': '1002',
            'product_id': product.id,
            'company_id': self.env.company.id,
        })

        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': product.id,
            'inventory_quantity': 1,
            'location_id': stock_location.id,
            'lot_id': lot1.id
        }).action_apply_inventory()
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': product.id,
            'inventory_quantity': 1,
            'location_id': stock_location.id,
            'lot_id': lot2.id
        }).action_apply_inventory()

        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [
                (0, 0, {
                    'name': 'section line',
                    'display_type': 'line_section',
                }),
                (0, 0, {
                    'product_id': product.id,
                    'name': product.name,
                    'product_uom_qty': 2,
                    'price_unit': product.lst_price,
                })
            ],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'test_settle_order_with_lot', login="accountman")

    def test_down_payment_displayed(self):
        """
        Tests that a down payment for a Sale Order will be displayed and applied when settling the order
        """
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'lst_price': 10.0,
        })
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })]
        })
        so.action_confirm()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_down_payment_displayed', login="accountman")

    def test_full_down_payment_so_still_listed(self):
        """
        Tests that a Sale Order fully paid by a down payment in the PoS is still listed, so it can be settled
        """
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'lst_price': 10.0,
        })
        so = self.env['sale.order'].sudo().create({
            'name': 'Full Down Payment SO',
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })]
        })
        so.action_confirm()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_full_down_payment_so_still_listed', login="accountman")

    def test_zero_and_negative_so_listed(self):
        """
        Tests that Sale Orders with a zero or negative total are listed in the PoS, so they can be settled
        """
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'lst_price': 10.0,
            'taxes_id': False,
        })
        partner = self.env['res.partner'].create({'name': 'Test Partner'})
        zero_so, negative_so, return_so = self.env['sale.order'].sudo().create([{
            'name': name,
            'partner_id': partner.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': qty,
                'price_unit': price_unit,
                'tax_ids': False,
            })],
        } for name, qty, price_unit in [('Zero SO', 1, 0.0), ('Negative SO', 1, -10.0), ('Return SO', -1, 10.0)]])
        (zero_so | negative_so | return_so).action_confirm()
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_zero_and_negative_so_listed', login="accountman")

        for sale_order, amount, source_usage in [
            (zero_so, 0.0, 'internal'),
            (negative_so, -10.0, 'internal'),
            (return_so, -10.0, 'customer'),
        ]:
            pos_order = sale_order.order_line.pos_order_line_ids.order_id
            self.assertEqual(pos_order.state, 'paid')
            self.assertEqual(pos_order.amount_total, amount)
            self.assertEqual(sum(pos_order.payment_ids.mapped('amount')), amount)
            self.assertEqual(pos_order.picking_ids.location_id.usage, source_usage)
            self.assertEqual(pos_order.picking_ids.state, 'done')
            self.assertEqual(sale_order.invoice_status, 'invoiced')
            self.assertEqual(sale_order.order_line.qty_delivered, sale_order.order_line.product_uom_qty)

        session = self.main_pos_config.current_session_id
        session.close_session_from_ui()
        self.assertEqual(session.state, 'closed')

    def test_full_down_payment_so_listed_with_draft_deduction(self):
        """
        Tests that a draft PoS order deducting the down payment does not hide the Sale Order
        """
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'lst_price': 10.0,
        })
        so = self.env['sale.order'].sudo().create({
            'name': 'Full Down Payment SO',
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })]
        })
        so.action_confirm()
        down_payment_product = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.down_payment_product_id = down_payment_product
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_full_down_payment_so_still_listed', login="accountman")
        down_payment_line = so.order_line.filtered(lambda l: l.is_downpayment and not l.display_type)
        self.env['pos.order'].create({
            'session_id': self.main_pos_config.current_session_id.id,
            'pos_reference': 'Order 00001-001-0001',
            'lines': [(0, 0, {
                'product_id': product_a.id,
                'price_unit': 10.0,
                'qty': 1.0,
                'price_subtotal': 10.0,
                'price_subtotal_incl': 10.0,
                'sale_order_origin_id': so.id,
                'sale_order_line_id': so.order_line.filtered(lambda l: l.product_id == product_a).id,
            }), (0, 0, {
                'product_id': down_payment_product.id,
                'price_unit': 10.0,
                'qty': -1.0,
                'price_subtotal': -10.0,
                'price_subtotal_incl': -10.0,
                'sale_order_origin_id': so.id,
                'sale_order_line_id': down_payment_line.id,
            })],
            'amount_total': 0.0,
            'amount_tax': 0.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })
        self.assertEqual(so.amount_unpaid, 0)
        self.start_pos_tour('test_full_down_payment_so_listed_with_draft_deduction', login="accountman")

    def test_settled_full_down_payment_so_not_listed(self):
        """
        Tests that a Sale Order fully paid by a down payment is no longer listed once settled in the PoS,
        even when an already delivered line keeps it not fully invoiced
        """
        product_a, free_product = self.env['product.product'].create([{
            'name': 'Product A',
            'type': 'service',
            'lst_price': 10.0,
        }, {
            'name': 'Free Product',
            'lst_price': 0.0,
        }])
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            }), (0, 0, {
                'product_id': free_product.id,
                'product_uom_qty': 1,
                'price_unit': 0.0,
            })]
        })
        so.action_confirm()
        picking = self.env['stock.picking'].search([('origin', '=', so.name)])
        picking.move_ids.quantity = 1
        picking.button_validate()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_settled_full_down_payment_so_not_listed', login="accountman")
        self.assertEqual(so.amount_unpaid, 0)
        self.assertEqual(so.invoice_status, 'to invoice')

    def test_amount_to_invoice(self):
        """
        Checks that the amount to invoice is updated correctly when paying an order in the PoS
        """

        product_a = self.env["product.product"].create(
            {
                "name": "Test service product",
                "available_in_pos": True,
                "type": "service",
                "invoice_policy": "order",
                "lst_price": 100.0,
                "taxes_id": [],
            }
        )

        partner_test = self.env["res.partner"].create({"name": "Test Partner"})

        sale_order = self.env["sale.order"].sudo().create(
            {
                "partner_id": partner_test.id,
                "order_line": [Command.create(
                        {
                            "product_id": product_a.id,
                            "name": product_a.name,
                            "product_uom_qty": 1,
                            "price_unit": product_a.lst_price,
                        },
                    )
                ],
            }
        )
        self.main_pos_config.open_ui()
        order_data = {
            "amount_paid": 100,
            "amount_tax": 0,
            "amount_return": 0,
            "amount_total": 100,
            "session_id": self.main_pos_config.current_session_id.id,
            "date_order": fields.Datetime.to_string(fields.Datetime.now()),
            "fiscal_position_id": False,
            "lines": [
                Command.create({
                    "discount": 0,
                    "pack_lot_ids": [],
                    "price_unit": 100.0,
                    "product_id": self.product_a.id,
                    "price_subtotal": 100.0,
                    "price_subtotal_incl": 100.0,
                    "tax_ids": [],
                    "sale_order_line_id": sale_order.order_line[0].id,
                    "sale_order_origin_id": sale_order.id,
                    "qty": 1,
                }),
            ],
            "name": "Order 12345-123-1234",
            "partner_id": self.partner_a.id,
            "sequence_number": 2,
            "payment_ids": [
                    Command.create({
                        "amount": 100,
                        "name": fields.Datetime.now(),
                        "payment_method_id": self.main_pos_config.payment_method_ids[0].id,
                    }),
            ],
            "uuid": "12345-123-1234",
            "last_order_preparation_change": "{}",
            "user_id": self.env.uid,
            "to_invoice": True,
        }
        self.assertEqual(sale_order.amount_to_invoice, 100.0, "Amount to invoice should be 100.0")
        self.env['pos.order'].sync_from_ui([order_data])
        self.assertEqual(sale_order.amount_to_invoice, 0.0, "Amount to invoice should be 0.0")

    def test_payment_terms_with_early_discount(self):
        """Make sure that orders invoiced in the pos do not use payment terms with early discount"""

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
            'taxes_id': [],
        })

        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        payment_terms = self.env['account.payment.term'].create({
            'name': "Test Payment Term",
            'early_discount': True,
            'line_ids': [(0, 0, {
                'value': 'percent',
                'value_amount': 100,
                'nb_days': 45,
            })]
        })

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'payment_term_id': payment_terms.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id

        pos_order = {'amount_paid': 10,
           'amount_return': 0,
           'amount_tax': 0,
           'amount_total': 10,
           'date_order': fields.Datetime.to_string(fields.Datetime.now()),
           'fiscal_position_id': False,
           'to_invoice': True,
           'partner_id': partner_test.id,
           'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
           'lines': [[0,
             0,
             {'discount': 0,
              'pack_lot_ids': [],
              'price_unit': 10,
              'product_id': product_a.id,
              'price_subtotal': 10,
              'price_subtotal_incl': 10,
              'sale_order_line_id': sale_order.order_line[0].id,
              'sale_order_origin_id': sale_order.id,
              'qty': 1,
              'tax_ids': []}]],
           'name': 'Order 00044-003-0014',
           'session_id': current_session.id,
           'sequence_number': self.main_pos_config.journal_id.id,
           'payment_ids': [[0,
             0,
             {'amount': 10,
              'name': fields.Datetime.now(),
              'payment_method_id': self.main_pos_config.payment_method_ids[0].id}]],
           'uuid': '00044-003-0014',
           'user_id': self.env.uid}

        pos_order_id = self.env['pos.order'].sync_from_ui([pos_order])['pos.order'][0]['id']
        pos_order = self.env['pos.order'].browse(pos_order_id)
        self.assertFalse(pos_order.account_move.invoice_payment_term_id)

    def test_sale_order_fp_different_from_partner_one(self):
        """
        Tests that the fiscal position of the sale order is not the same as the partner's fiscal position.
        The PoS should always use the fiscal position of the sale order when settling it.
        """
        self.env.user.group_ids += self.quick_ref('sales_team.group_sale_salesman')
        tax = self.env['account.tax'].create({
            'name': 'Base Tax',
            'amount': 15,
        })
        fp_1 = self.env['account.fiscal.position'].create({
            'name': "Partner FP",
        })
        fp_2 = self.env['account.fiscal.position'].create({
            'name': "Sale Order FP",
        })
        tax_override_1 = self.env['account.tax'].create({
            'name': 'Tax Override 1',
            'amount': 100,
            'amount_type': 'percent',
            'fiscal_position_ids': [fp_1.id],
            'original_tax_ids': [tax.id],
        })
        tax_override_2 = self.env['account.tax'].create({
            'name': 'Tax Override 2',
            'amount': 0,
            'amount_type': 'percent',
            'fiscal_position_ids': [fp_2.id],
            'original_tax_ids': [tax.id],
        })
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
            'taxes_id': [tax.id],
        })
        partner_test = self.env['res.partner'].create({
            'name': 'Test Partner',
            'property_account_position_id': fp_1.id,
        })
        sale_a = self.env['sale.order'].create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })]
        })
        sale_b = self.env['sale.order'].create({
            'partner_id': partner_test.id,
            'fiscal_position_id': fp_2.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })]
        })
        self.main_pos_config.write({
            'tax_regime_selection': True,
            'default_fiscal_position_id': False,
        })
        self.assertEqual(sale_a.fiscal_position_id, fp_1, "Sale order should have the fiscal position of the partner")
        self.assertEqual(sale_a.amount_total, 20, "Sale order amount should be 20 with the tax override 1")
        self.assertEqual(sale_a.amount_untaxed, 10, "Sale order untaxed amount should be 10 with the tax override 1")
        self.assertEqual(sale_b.fiscal_position_id, fp_2, "Sale order should have the fiscal position set on the sale order")
        self.assertEqual(sale_b.amount_total, 10, "Sale order amount should be 10 with the tax override 2")
        self.assertEqual(sale_b.amount_untaxed, 10, "Sale order untaxed amount should be 10 with the tax override 2")
        self.start_pos_tour("test_sale_order_fp_different_from_partner_one", login="accountman")

        pos_order_a = self.env['pos.order'].search([('fiscal_position_id', '=', fp_1.id)], limit=1, order='id desc')
        pos_order_b = self.env['pos.order'].search([('fiscal_position_id', '=', fp_2.id)], limit=1, order='id desc')
        self.assertEqual(pos_order_a.amount_total, 20, "PoS order amount should be 20 with the tax override 1")
        self.assertEqual(pos_order_a.amount_tax, 10, "PoS order untaxed amount should be 10 with the tax override 1")
        self.assertEqual(pos_order_a.lines[0].tax_ids, tax_override_1, "PoS order should have the tax override 1")
        self.assertEqual(pos_order_b.amount_total, 10, "PoS order amount should be 10 with the tax override 2")
        self.assertEqual(pos_order_b.amount_tax, 0, "PoS order untaxed amount should be 10 with the tax override 2")
        self.assertEqual(pos_order_b.lines[0].tax_ids, tax_override_2, "PoS order should have the tax override 2")

    def test_quantity_updated_settle(self):
        """
        Tests that the quantity is updated when partially settling an order, so that the
        settle displays the right amount that still needs to be settled.
        """
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'lst_price': 10.0,
        })
        self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 5,
                'price_unit': product_a.lst_price,
            })]
        })
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_quantity_updated_settle', login="accountman")

    def test_settle_order_with_different_uom(self):
        """Verify that a qty has changed according to UOM"""
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
        })
        test_partner = self.env['res.partner'].create({'name': 'Test Partner'})
        # Create a sale order
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': test_partner.id,
            'order_line': [Command.create({
                    'product_id': product_a.id,
                    'name': product_a.name,
                    'product_uom_qty': 1,
                    'product_uom_id':  self.env.ref('uom.product_uom_dozen').id,
                    'price_unit': product_a.lst_price,
                })]
        })
        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        self.start_pos_tour('PoSSettleQuotation', login="accountman")
        pos_order = self.env['pos.order'].search([('partner_id', '=', test_partner.id)], limit=1)

        self.assertEqual(pos_order.lines[0].qty, 12.0, "quantity should be 12.0")
        self.assertEqual(pos_order.lines[0].price_unit, sale_order.order_line.price_unit / 12)
        self.assertEqual(pos_order.amount_total, sale_order.amount_total)

        session = self.main_pos_config.current_session_id
        session.close_session_from_ui()
        self.assertEqual(session.state, 'closed')

    def test_multiple_lots_sale_order(self):
        self.product = self.env['product.product'].create({
            'name': 'Product',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
            'taxes_id': False,
            'categ_id': self.product_category.id,
            'tracking': 'lot',
        })

        self.warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        self.shelf_1 = self.env['stock.location'].create({
            'name': 'Shelf 1',
            'usage': 'internal',
            'location_id': self.warehouse.lot_stock_id.id,
        })
        self.shelf_2 = self.env['stock.location'].create({
            'name': 'Shelf 2',
            'usage': 'internal',
            'location_id': self.warehouse.lot_stock_id.id,
        })

        lot_1001, lot_1002 = self.env['stock.lot'].create([{
                'name': '1001',
                'product_id': self.product.id,
                'location_id': self.shelf_1.id,
            },
            {
                'name': '1002',
                'product_id': self.product.id,
                'location_id': self.shelf_2.id,
            },
            ])
        quants = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product.id,
            'inventory_quantity': 1,
            'location_id': self.shelf_1.id,
            'lot_id': lot_1001.id,
        })
        quants |= self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product.id,
            'inventory_quantity': 2,
            'location_id': self.shelf_2.id,
            'lot_id': lot_1002.id
        })
        quants |= self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product.id,
            'inventory_quantity': 3,
            'location_id': self.shelf_2.id,
            'lot_id': lot_1001.id,
        })
        quants.action_apply_inventory()

        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [Command.create({
                'product_id': self.product.id,
                'name': self.product.name,
                'product_uom_qty': 6,
                'price_unit': self.product.lst_price,
            })],
        })
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_multiple_lots_sale_order_1', login="accountman")
        sale_order.action_confirm()
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_multiple_lots_sale_order_2', login="accountman")
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_multiple_lots_sale_order_3', login="accountman")
        self.main_pos_config.current_session_id.action_pos_session_close()
        picking = sale_order.pos_order_line_ids.order_id.picking_ids
        self.assertEqual(picking.move_ids.quantity, 6)
        self.assertEqual(len(picking.move_ids.move_line_ids), 3)
        self.assertRecordValues(picking.move_ids.move_line_ids, [
            {'lot_id': lot_1001.id, 'quantity': 3, 'location_id': self.shelf_2.id},
            {'lot_id': lot_1001.id, 'quantity': 1, 'location_id': self.shelf_1.id},
            {'lot_id': lot_1002.id, 'quantity': 2, 'location_id': self.shelf_2.id},
        ])

    def test_selected_partner_quotation_loading(self):
        """
        Tests that when a partner is selected in the PoS, then a quotation for this partner is loaded
        """
        self.env.user.group_ids += self.quick_ref('sales_team.group_sale_salesman')
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
        })
        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'available_in_pos': True,
            'lst_price': 5.0,
        })
        partner_1 = self.env['res.partner'].create({'name': 'A Test Partner 1'})
        partner_2 = self.env['res.partner'].create({'name': 'A Test Partner 2'})
        self.env['sale.order'].create({
            'partner_id': partner_1.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })]
        })
        self.env['sale.order'].create({
            'partner_id': partner_2.id,
            'order_line': [(0, 0, {
                'product_id': product_b.id,
                'product_uom_qty': 2,
                'price_unit': product_b.lst_price,
            })]
        })
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_selected_partner_quotation_loading', login="accountman")

    def test_ecommerce_paid_order_is_hidden_in_pos(self):
        """
        Tests that a Sale Order fully paid via a payment.transaction (eCommerce)
        does not appear in the list of orders fetched by the Point of Sale.
        """
        self.env.user.group_ids += self.quick_ref('sales_team.group_sale_salesman')
        partner_1 = self.env['res.partner'].create({'name': 'A Test Partner 1'})
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': partner_1.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 2,
                'price_unit': product_a.lst_price
            })]
        })
        provider = self.env['payment.provider'].create({
            'name': 'Test',
        })
        transaction = self.env['payment.transaction'].create({
            'provider_id': provider.id,
            'payment_method_id': self.env.ref('payment.payment_method_unknown').id,
            'amount': sale_order.amount_total,
            'currency_id': sale_order.currency_id.id,
            'partner_id': sale_order.partner_id.id,
            'sale_order_ids': [(6, 0, [sale_order.id])],
        })
        transaction._set_done()
        sale_order.invalidate_recordset(['transaction_ids'])

        self.assertEqual(
            sale_order.amount_unpaid, 0.0,
            "The amount_unpaid for the SO should be 0 after a successful transaction."
        )
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_ecommerce_paid_order_is_hidden_in_pos', login="accountman")

    def test_ecommerce_unpaid_order_is_shown_in_pos(self):
        """
        Tests that a Sale Order fully paid via a payment.transaction (eCommerce)
        does not appear in the list of orders fetched by the Point of Sale.
        """
        self.env.user.group_ids += self.quick_ref('sales_team.group_sale_salesman')
        partner_1 = self.env['res.partner'].create({'name': 'A Test Partner 1'})
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': partner_1.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 2,
                'price_unit': product_a.lst_price
            })]
        })
        self.assertEqual(
            sale_order.amount_unpaid, sale_order.amount_total,
            "The amount_unpaid for the SO should not be 0 if there are no transactions."
        )
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_ecommerce_unpaid_order_is_shown_in_pos', login="accountman")

    def test_backend_settle_refund(self):
        """Make sure that sale orders settled in PoS and refunded in the backend get their invoiced quantity updated correctly."""

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
            'taxes_id': [],
        })

        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id

        pos_order = {
           'amount_paid': 10,
           'amount_return': 0,
           'amount_tax': 0,
           'amount_total': 10,
           'date_order': fields.Datetime.to_string(fields.Datetime.now()),
           'fiscal_position_id': False,
           'to_invoice': True,
           'partner_id': partner_test.id,
           'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
           'lines': [[0,
             0,
             {'discount': 0,
              'pack_lot_ids': [],
              'price_unit': 10,
              'product_id': product_a.id,
              'price_subtotal': 10,
              'price_subtotal_incl': 10,
              'sale_order_line_id': sale_order.order_line[0].id,
              'sale_order_origin_id': sale_order.id,
              'qty': 1,
              'tax_ids': []}]],
           'name': 'Order 00044-003-0014',
           'session_id': current_session.id,
           'sequence_number': self.main_pos_config.journal_id.id,
           'payment_ids': [[0,
             0,
             {'amount': 10,
              'name': fields.Datetime.now(),
              'payment_method_id': self.main_pos_config.payment_method_ids[0].id}]],
           'user_id': self.env.uid,
           'uuid': str(uuid.uuid4()),
            }

        data = self.env['pos.order'].sync_from_ui([pos_order])
        self.assertEqual(sale_order.order_line.qty_invoiced, 1)
        pos_order_id = data['pos.order'][0]['id']
        pos_order_record = self.env['pos.order'].browse(pos_order_id)
        refund_action = pos_order_record.refund()
        refund = self.env['pos.order'].browse(refund_action['res_id'])
        payment_context = {"active_ids": refund.ids, "active_id": refund.id}
        refund_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': refund.amount_total,
            'payment_method_id': self.bank_payment_method.id,
        })

        self.env.flush_all()
        refund_payment.with_context(**payment_context).check()
        self.assertEqual(sale_order.order_line.qty_invoiced, 0)
        self.assertEqual(sale_order.order_line.qty_delivered, 0)

    def test_settle_order_with_multiple_uom(self):
        """ Verify that a sale order with multiple UoM can be settled from the PoS."""
        uom_a, uom_b = self.env['uom.uom'].create([{
            "name": "UoM A"
        }, {
            "name": "UoM B"
        }])

        product_a, product_b = self.env['product.product'].create([{
            "name": "Product A",
            "available_in_pos": True,
            "is_storable": True,
            "lst_price": 10.0,
            "uom_id": uom_a.id,
            "taxes_id": [],
        }, {
            "name": "Product B",
            "available_in_pos": True,
            "is_storable": True,
            "lst_price": 20.0,
            "uom_id": uom_b.id,
            "taxes_id": [],
        }])

        sale_order = self.env["sale.order"].sudo().create({
            "partner_id": self.env['res.partner'].create({'name': 'Test Partner'}).id,
            "order_line": [
                (0, 0, {
                    "product_id": product_a.id,
                    "name": product_a.name,
                    "product_uom_qty": 2,
                    "product_uom_id": uom_a.id,
                    "price_unit": product_a.lst_price,
                }),
                (0, 0, {
                    "product_id": product_b.id,
                    "name": product_b.name,
                    "product_uom_qty": 3,
                    "product_uom_id": uom_b.id,
                    "price_unit": product_b.lst_price,
                }),
            ],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        self.start_pos_tour('PoSSettleQuotation', login="accountman")

    def test_settle_groupable_lot_total_amount(self):
        groupable_uom_unit = self.env['uom.uom'].create({
            'name': 'Groupable Unit',
            'is_pos_groupable': True,
        })

        groupable_uom_dozens = self.env['uom.uom'].create({
            'name': 'Groupable Dozens',
            'relative_factor': 12,
            'relative_uom_id': groupable_uom_unit.id,
        })

        self.product = self.env['product.product'].create({
            'name': 'Product',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 1.0,
            'taxes_id': False,
            'categ_id': self.product_category.id,
            'tracking': 'lot',
            'uom_id': groupable_uom_unit.id,
        })

        self.warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)

        self.shelf = self.env['stock.location'].create({
            'name': 'Shelf 1',
            'usage': 'internal',
            'location_id': self.warehouse.lot_stock_id.id,
        })

        quants = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product.id,
            'inventory_quantity': 10_000,
            'location_id': self.shelf.id,
            'lot_id': self.env['stock.lot'].create({
                'name': '1001',
                'product_id': self.product.id,
                'location_id': self.shelf.id,
            }).id,
        })

        quants.action_apply_inventory()

        sale_order = self.env['sale.order'].create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'name': self.product.name,
                'product_uom_qty': 1,
                'product_uom_id': groupable_uom_dozens.id,
                'price_unit': 12.0,
            })],
        })

        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_settle_groupable_lot_total_amount', login="accountman")

    def test_refund_ship_later_qty_delivered(self):
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        warehouse.delivery_steps = 'pick_pack_ship'
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 5,
                'price_unit': self.product_a.lst_price,
                'product_uom_id': self.product_a.uom_id.id
            })],
        })
        sale_order.action_confirm()

        self.main_pos_config.ship_later = True
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id

        pos_order = {
           'amount_paid': self.product_a.lst_price * 5,
           'amount_return': 0,
           'amount_tax': 0,
           'amount_total': self.product_a.lst_price * 5,
           'company_id': self.env.company.id,
           'date_order': fields.Datetime.to_string(fields.Datetime.now()),
           'fiscal_position_id': False,
           'to_invoice': True,
           'partner_id': self.partner_a.id,
           'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
           'lines': [[0,
             0,
             {'discount': 0,
              'pack_lot_ids': [],
              'price_unit': self.product_a.lst_price,
              'product_id': self.product_a.id,
              'price_subtotal': self.product_a.lst_price * 5,
              'price_subtotal_incl': self.product_a.lst_price * 5,
              'sale_order_line_id': sale_order.order_line[0].id,
              'sale_order_origin_id': sale_order.id,
              'qty': 5,
              'tax_ids': []}]],
           'name': 'Order 00044-003-0014',
           'session_id': current_session.id,
           'sequence_number': self.main_pos_config.journal_id.id,
           'payment_ids': [[0,
             0,
             {'amount': self.product_a.lst_price * 5,
              'name': fields.Datetime.now(),
              'payment_method_id': self.main_pos_config.payment_method_ids[0].id}]],
           'user_id': self.env.uid,
           'uuid': str(uuid.uuid4()),
        }

        data = self.env['pos.order'].sync_from_ui([pos_order])
        pos_order_id = data['pos.order'][0]['id']
        pos_order_record = self.env['pos.order'].browse(pos_order_id)

        pos_order_refund = {
           'amount_paid': -self.product_a.lst_price * 3,
           'amount_return': 0,
           'amount_tax': 0,
           'amount_total': -self.product_a.lst_price * 3,
           'company_id': self.env.company.id,
           'date_order': fields.Datetime.to_string(fields.Datetime.now()),
           'fiscal_position_id': False,
           'to_invoice': True,
           'partner_id': self.partner_a.id,
           'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
           'lines': [[0,
             0,
             {'discount': 0,
              'pack_lot_ids': [],
              'price_unit': self.product_a.lst_price,
              'product_id': self.product_a.id,
              'price_subtotal': -self.product_a.lst_price * 3,
              'price_subtotal_incl': -self.product_a.lst_price * 3,
              'refund_orderline_ids': [],
              'refunded_orderline_id': pos_order_record.lines[0].id,
              'qty': -3,
              'tax_ids': []}]],
           'name': 'Order 00044-003-0014',
           'session_id': current_session.id,
           'sequence_number': self.main_pos_config.journal_id.id,
           'payment_ids': [[0,
             0,
             {'amount': -self.product_a.lst_price * 3,
              'name': fields.Datetime.now(),
              'payment_method_id': self.main_pos_config.payment_method_ids[0].id}]],
           'user_id': self.env.uid,
           'uuid': str(uuid.uuid4()),
           'shipping_date': '2023-01-01',
        }
        data = self.env['pos.order'].sync_from_ui([pos_order_refund])
        self.assertEqual(sale_order.order_line.qty_invoiced, 2)
        pos_order_refund_id = data['pos.order'][1]['id']
        pos_order_refund_record = self.env['pos.order'].browse(pos_order_refund_id)
        self.assertEqual(sale_order.order_line.qty_delivered, 5)
        for picking in pos_order_refund_record.picking_ids:
            picking.button_validate()
        self.assertEqual(sale_order.order_line.qty_delivered, 2)

    def test_amount_unpaid_with_downpayment_and_credit_note(self):
        """ Test that amount_unpaid is well calculated when a downpayment is not made in the PoS """
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 1,
                'price_unit': 500,
                'tax_ids': False,
            })],
        })
        sale_order.action_confirm()

        context = {
            'active_model': 'sale.order',
            'active_ids': [sale_order.id],
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id,
        }

        payment = self.env['sale.advance.payment.inv'].with_context(context).create({
            'advance_payment_method': 'fixed',
            'fixed_amount': 300,
        })
        res = payment.create_invoices()
        invoice = self.env['account.move'].browse(res['res_id'])
        invoice.action_post()

        self.assertEqual(sale_order.amount_unpaid, 200.0)

        credit_note = invoice._reverse_moves()
        credit_note.action_post()

        self.assertEqual(sale_order.amount_unpaid, 500.0)

        payment = self.env['sale.advance.payment.inv'].with_context(context).create({
            'advance_payment_method': 'delivered',
        })
        res = payment.create_invoices()
        invoice = self.env['account.move'].browse(res['res_id'])
        invoice.action_post()

        self.assertEqual(sale_order.amount_unpaid, 0.0)

    def test_settle_changed_price_with_lots(self):
        """
        Tests that when we change the price of a line in the quotation, it will not be reverted when
        settling it through the PoS
        """
        partner = self.env['res.partner'].create({'name': 'Test Partner'})
        product_lot_tracked = self.env['product.product'].create({
            'name': 'Settle Lots',
            'available_in_pos': True,
            'lst_price': 100.0,
            'taxes_id': False,
            'tracking': 'lot',
        })
        self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [
                (0, 0, {
                    'product_id': product_lot_tracked.id,
                    'product_uom_qty': 1,
                    'price_unit': 120.0,
                }),
                (0, 0, {
                    'product_id': product_lot_tracked.id,
                    'product_uom_qty': 1,
                    'price_unit': 60.0,
                })
            ]
        })
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_settle_changed_price_with_lots', login="accountman")

    def test_settled_line_price_is_not_crossed_out(self):
        """
        The french module crosses out the price when the cashier changed it. The
        price of a settled line comes from the sale order, so it must not be
        crossed out.
        """
        if not self.env["ir.module.module"].search([("name", "=", "l10n_fr_pos_cert"), ("state", "=", "installed")]):
            self.skipTest("l10n_fr_pos_cert module is required for this test")
        self.main_pos_config.company_id.sudo().country_id = self.env.ref('base.fr')
        product = self.env['product.product'].create({
            'name': 'Test Product',
            'available_in_pos': True,
            'lst_price': 100.0,
            'taxes_id': False,
        })
        self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [(0, 0, {
                'product_id': product.id,
                'product_uom_qty': 1,
                'price_unit': product.lst_price,
            })],
        })
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_settled_line_price_is_not_crossed_out', login="accountman")

    def test_advance_payment_with_extra_lines(self):
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [
                (0, 0, {
                    'name': self.product_a.name,
                    'product_id': self.product_a.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 100,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()
        self.product_a.write({'available_in_pos': True})

        # Apply 10% down payment and add a product to the PoS order
        self.main_pos_config.open_ui()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'PoSApplyDownpaymentWithExtraLine', login="accountman")
        self.assertEqual(so.amount_unpaid, 90)

    def test_settle_so_custom_attribute_value(self):
        """When settling a sale order (e.g. from the website) in POS, free-text custom
        attribute values must appear in the orderline's product name via
        constructFullProductName, not just the placeholder (e.g. 'Custom').
        Also verifies that no-variant attribute values are preserved on the POS order line.
        """
        attr = self.env['product.attribute'].create({
            'name': 'Inscription',
            'create_variant': 'no_variant',
        })
        attr_value = self.env['product.attribute.value'].create({
            'name': 'Custom',
            'attribute_id': attr.id,
            'is_custom': True,
        })
        attr_addon = self.env['product.attribute'].create({'name': 'Addon', 'create_variant': 'no_variant'})
        attr_addon_val = self.env['product.attribute.value'].create({'name': 'Gift Wrap', 'attribute_id': attr_addon.id})
        product_tmpl = self.env['product.template'].create({
            'name': 'Custom Product',
            'available_in_pos': True,
            'type': 'service',
            'list_price': 10.0,
            'taxes_id': [],
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': attr.id,
                    'value_ids': [Command.link(attr_value.id)],
                }),
                Command.create({
                    'attribute_id': attr_addon.id,
                    'value_ids': [Command.set([attr_addon_val.id])]
                }),
            ],
        })
        ptav = product_tmpl.attribute_line_ids.filtered(
            lambda l: l.attribute_id == attr
        ).product_template_value_ids
        addon_ptav = product_tmpl.attribute_line_ids.filtered(
            lambda l: l.attribute_id == attr_addon
        ).product_template_value_ids
        product = product_tmpl.product_variant_ids[0]

        sale_order = self.env['sale.order'].create({
            'partner_id': self.env['res.partner'].create({'name': 'Website Customer'}).id,
            'order_line': [Command.create({
                'product_id': product.id,
                'product_uom_qty': 1,
                'price_unit': 10.0,
                'product_no_variant_attribute_value_ids': [Command.set(addon_ptav.ids)],
                'product_custom_attribute_value_ids': [Command.create({
                    'custom_product_template_attribute_value_id': ptav.id,
                    'custom_value': 'Value',
                })],
            })],
        })
        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        self.start_pos_tour('test_settle_so_custom_attribute_value', login="accountman")

    def test_settle_so_archived_attribute(self):
        attr = self.env['product.attribute'].create({
            'name': 'Archived Size',
            'create_variant': 'no_variant',
        })
        attr_values = self.env['product.attribute.value'].create([
            {'name': 'S', 'attribute_id': attr.id},
            {'name': 'M', 'attribute_id': attr.id},
        ])
        product_tmpl = self.env['product.template'].create({
            'name': 'Archived Attr Product',
            'available_in_pos': True,
            'type': 'service',
            'list_price': 10.0,
            'taxes_id': [],
            'attribute_line_ids': [Command.create({
                'attribute_id': attr.id,
                'value_ids': [Command.set(attr_values.ids)],
            })],
        })

        sale_order = self.env['sale.order'].create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [Command.create({
                'product_id': product_tmpl.product_variant_ids[0].id,
                'product_uom_qty': 1,
                'price_unit': 10.0,
            })],
        })
        sale_order.action_confirm()

        # Simulate what Odoo does when you delete an attribute line that is already
        # referenced by a sale order: it archives the line instead of deleting it.
        attr_line = product_tmpl.with_context(active_test=False).attribute_line_ids
        attr_line.write({'active': False})

        # Also archive the product.attribute itself (worst case: triggers the crash
        # because the archived attribute won't be loaded at PoS startup).
        attr.write({'active': False})

        self.main_pos_config.open_ui()
        self.start_pos_tour('test_settle_so_archived_attribute', login="accountman")

    def test_amount_unpaid_with_refund_pos_order(self):
        product = self.env['product.product'].create({
            'name': 'Refund Test Product',
            'available_in_pos': True,
            'lst_price': 100.0,
            'taxes_id': [],
        })
        partner = self.env['res.partner'].create({'name': 'Refund Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner.id,
            'order_line': [(0, 0, {
                'product_id': product.id,
                'name': product.name,
                'product_uom_qty': 1,
                'price_unit': product.lst_price,
                'tax_ids': [],
            })],
        })
        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id

        pos_order_data = {
            'amount_paid': 100.0,
            'amount_return': 0.0,
            'amount_tax': 0.0,
            'amount_total': 100.0,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'to_invoice': False,
            'partner_id': partner.id,
            'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
            'lines': [[0, 0, {
                'discount': 0,
                'pack_lot_ids': [],
                'price_unit': 100.0,
                'product_id': product.id,
                'price_subtotal': 100.0,
                'price_subtotal_incl': 100.0,
                'sale_order_line_id': sale_order.order_line[0].id,
                'sale_order_origin_id': sale_order.id,
                'qty': 1,
                'tax_ids': [],
            }]],
            'name': 'Order Refund-Test-0001',
            'session_id': current_session.id,
            'sequence_number': 1,
            'payment_ids': [[0, 0, {
                'amount': 100.0,
                'name': fields.Datetime.now(),
                'payment_method_id': self.main_pos_config.payment_method_ids[0].id,
            }]],
            'user_id': self.env.uid,
            'uuid': str(uuid.uuid4()),
        }

        data = self.env['pos.order'].sync_from_ui([pos_order_data])
        pos_order_record = self.env['pos.order'].browse(data['pos.order'][0]['id'])

        self.assertEqual(
            sale_order.amount_unpaid, 0.0,
            "amount_unpaid should be 0 after the sale order is fully paid through POS",
        )

        # Backend refund: _prepare_refund_values sets is_refund=True and
        # _compute_amount_line_all produces a positive price_subtotal_incl.
        refund_action = pos_order_record.refund()
        refund_order = self.env['pos.order'].browse(refund_action['res_id'])

        self.assertTrue(
            refund_order.is_refund,
            "Refund order created via refund() must have is_refund=True",
        )
        self.assertAlmostEqual(
            refund_order.lines[0].price_subtotal_incl, 100.0,
            msg="Refund line price_subtotal_incl is positive (sign is absorbed into qty by is_refund logic)",
        )

        payment_context = {'active_ids': refund_order.ids, 'active_id': refund_order.id}
        self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': refund_order.amount_total,
            'payment_method_id': self.bank_payment_method.id,
        }).with_context(**payment_context).check()

        self.assertEqual(
            sale_order.amount_unpaid, 100.0,
            "amount_unpaid must equal amount_total after a full POS refund; "
            "a positive refund line must be treated as negative in the computation",
        )

    def test_refund_ship_later_qty_delivered_backend(self):
        "This test make sure that an order refunded in the backend has correct qty_delivered/invoiced on the original sale order"
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        warehouse.delivery_steps = 'pick_pack_ship'

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 5,
                'price_unit': self.product_a.lst_price,
            })],
        })
        sale_order.action_confirm()

        self.main_pos_config.ship_later = True
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id

        pos_order = {
           'amount_paid': self.product_a.lst_price * 5,
           'amount_return': 0,
           'amount_tax': 0,
           'amount_total': self.product_a.lst_price * 5,
           'company_id': self.env.company.id,
           'date_order': fields.Datetime.to_string(fields.Datetime.now()),
           'fiscal_position_id': False,
           'to_invoice': True,
           'partner_id': self.partner_a.id,
           'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
           'lines': [[0,
             0,
             {'discount': 0,
              'pack_lot_ids': [],
              'price_unit': self.product_a.lst_price,
              'product_id': self.product_a.id,
              'price_subtotal': self.product_a.lst_price * 5,
              'price_subtotal_incl': self.product_a.lst_price * 5,
              'sale_order_line_id': sale_order.order_line[0].id,
              'sale_order_origin_id': sale_order.id,
              'qty': 5,
              'tax_ids': []}]],
           'name': 'Order 00044-003-0014',
           'session_id': current_session.id,
           'sequence_number': self.main_pos_config.journal_id.id,
           'payment_ids': [[0,
             0,
             {'amount': self.product_a.lst_price * 5,
              'name': fields.Datetime.now(),
              'payment_method_id': self.main_pos_config.payment_method_ids[0].id}]],
           'user_id': self.env.uid,
           'uuid': str(uuid.uuid4()),
        }

        data = self.env['pos.order'].sync_from_ui([pos_order])
        pos_order_id = data['pos.order'][0]['id']
        pos_order_record = self.env['pos.order'].browse(pos_order_id)
        self.assertEqual(sale_order.order_line.qty_delivered, 5)
        self.assertEqual(sale_order.order_line.qty_invoiced, 5)
        pos_order_refund_record = pos_order_record._refund()
        payment_context = {"active_ids": pos_order_refund_record.ids, "active_id": pos_order_refund_record.id}
        order_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': -5000,
            'payment_method_id': self.bank_payment_method.id
        })
        order_payment.with_context(**payment_context).check()
        for picking in pos_order_refund_record.picking_ids:
            picking.button_validate()
        self.assertEqual(sale_order.order_line.qty_delivered, 0)
        self.assertEqual(sale_order.order_line.qty_invoiced, 0)

    def test_settle_quotation_reordering_rule(self):
        """ Settling a quotation in the PoS should not make the reordering rule
        replenish the demand twice (once for the PoS picking, once for the SO delivery).
        """
        warehouse = self.main_pos_config.warehouse_id
        reserve_location = self.env['stock.location'].create({
            'name': 'Reserve',
            'location_id': warehouse.view_location_id.id,
        })
        replenish_route = self.env['stock.route'].create({
            'name': 'Replenish from Reserve',
            'product_selectable': True,
            'rule_ids': [Command.create({
                'name': 'Reserve -> Stock',
                'action': 'pull',
                'picking_type_id': warehouse.int_type_id.id,
                'location_src_id': reserve_location.id,
                'location_dest_id': warehouse.lot_stock_id.id,
                'procure_method': 'make_to_stock',
            })],
        })
        product = self.env['product.product'].create({
            'name': 'Product with reordering rule',
            'is_storable': True,
            'available_in_pos': True,
            'lst_price': 10.0,
        })
        self.env['stock.quant']._update_available_quantity(product, warehouse.lot_stock_id, 10.0)
        # Keep the settled quantity below the min: otherwise the replenishment is linked to the SO
        # reference and gets cancelled along with the SO delivery, which would hide the extra demand.
        self.env['stock.warehouse.orderpoint'].create({
            'product_id': product.id,
            'location_id': warehouse.lot_stock_id.id,
            'route_id': replenish_route.id,
            'product_min_qty': 7.0,
            'product_max_qty': 10.0,
            'trigger': 'auto',
        })

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': product.id,
                'product_uom_qty': 4.0,
                'price_unit': 10.0,
            })],
        })

        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id
        self.env['pos.order'].sync_from_ui([{
            'amount_paid': 40.0,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 40.0,
            'company_id': self.env.company.id,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'partner_id': self.partner_a.id,
            'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
            'lines': [Command.create({
                'discount': 0,
                'pack_lot_ids': [],
                'price_unit': 10.0,
                'product_id': product.id,
                'price_subtotal': 40.0,
                'price_subtotal_incl': 40.0,
                'sale_order_line_id': sale_order.order_line.id,
                'sale_order_origin_id': sale_order.id,
                'qty': 4.0,
                'tax_ids': [],
            })],
            'name': 'Order 00044-003-0015',
            'session_id': current_session.id,
            'sequence_number': 1,
            'payment_ids': [Command.create({
                'amount': 40.0,
                'name': fields.Datetime.now(),
                'payment_method_id': self.main_pos_config.payment_method_ids[0].id,
            })],
            'user_id': self.env.uid,
            'uuid': str(uuid.uuid4()),
        }])
        # The reordering rules are triggered by the PoS pickings when closing the session
        current_session.close_session_from_ui()

        self.assertEqual(sale_order.state, 'sale')
        self.assertEqual(sale_order.order_line.qty_delivered, 4.0)
        replenishment_moves = self.env['stock.move'].search([
            ('product_id', '=', product.id),
            ('location_id', '=', reserve_location.id),
            ('state', '!=', 'cancel'),
        ])
        # The PoS order brought the stock from 10 to 6: 4 units are needed to reach the max of the reordering rule
        self.assertEqual(sum(replenishment_moves.mapped('product_uom_qty')), 4.0)

    def test_downpayment_goods_product_no_stock_move(self):
        """ A down payment paid in the PoS is not a delivery: even when the down payment
        product is a goods product, no stock move should be created for its sale order line.
        """
        self.main_pos_config.down_payment_product_id = self.env['product.product'].create({
            'name': 'Down Payment Goods',
            'type': 'consu',
            'available_in_pos': True,
            'taxes_id': False,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'product_uom_qty': 1.0,
                'price_unit': 100.0,
                'tax_ids': False,
            })],
        })
        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id
        self.env['pos.order'].sync_from_ui([{
            'amount_paid': 20.0,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 20.0,
            'company_id': self.env.company.id,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'partner_id': self.partner_a.id,
            'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
            'lines': [Command.create({
                'discount': 0,
                'pack_lot_ids': [],
                'price_unit': 20.0,
                'product_id': self.main_pos_config.down_payment_product_id.id,
                'price_subtotal': 20.0,
                'price_subtotal_incl': 20.0,
                'sale_order_origin_id': sale_order.id,
                'qty': 1.0,
                'tax_ids': [],
            })],
            'name': 'Order 00044-003-0016',
            'session_id': current_session.id,
            'sequence_number': 1,
            'payment_ids': [Command.create({
                'amount': 20.0,
                'name': fields.Datetime.now(),
                'payment_method_id': self.main_pos_config.payment_method_ids[0].id,
            })],
            'user_id': self.env.uid,
            'uuid': str(uuid.uuid4()),
        }])

        downpayment_line = sale_order.order_line.filtered('is_downpayment')
        self.assertTrue(downpayment_line.pos_order_line_ids)
        self.assertFalse(downpayment_line.move_ids)

    def test_pos_downpayment_deducted_once_by_final_invoice(self):
        """ A PoS down payment must be deducted by the first final invoice only. """
        self.main_pos_config.down_payment_product_id = self.env.ref('pos_sale.default_downpayment_product')
        self.product_a.invoice_policy = 'delivery'
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'product_uom_qty': 1.0,
                'price_unit': 100.0,
                'tax_ids': False,
            })],
        })
        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id
        self.env['pos.order'].sync_from_ui([{
            'amount_paid': 100.0,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 100.0,
            'company_id': self.env.company.id,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'partner_id': self.partner_a.id,
            'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
            'lines': [Command.create({
                'discount': 0,
                'pack_lot_ids': [],
                'price_unit': 100.0,
                'product_id': self.main_pos_config.down_payment_product_id.id,
                'price_subtotal': 100.0,
                'price_subtotal_incl': 100.0,
                'sale_order_origin_id': sale_order.id,
                'qty': 1.0,
                'tax_ids': [],
            })],
            'name': 'Order 00044-003-0017',
            'session_id': current_session.id,
            'sequence_number': 1,
            'payment_ids': [Command.create({
                'amount': 100.0,
                'name': fields.Datetime.now(),
                'payment_method_id': self.main_pos_config.payment_method_ids[0].id,
            })],
            'user_id': self.env.uid,
            'uuid': str(uuid.uuid4()),
        }])
        product_line = sale_order.order_line.filtered(lambda l: l.product_id == self.product_a)
        downpayment_line = sale_order.order_line.filtered(lambda l: l.is_downpayment and not l.display_type)
        self.assertEqual(downpayment_line.qty_invoiced, 1.0)
        self.assertEqual(downpayment_line.qty_to_invoice, -1.0)

        product_line.qty_delivered = 1.0
        invoice = sale_order._create_invoices(final=True)
        self.assertEqual(invoice.amount_total, 0.0)
        # Draft final invoice already deducts it
        self.assertEqual(downpayment_line.qty_invoiced, 0.0)
        self.assertEqual(downpayment_line.qty_to_invoice, 0.0)
        invoice.action_post()
        self.assertEqual(downpayment_line.qty_invoiced, 0.0)
        self.assertEqual(downpayment_line.qty_to_invoice, 0.0)
        with self.assertRaises(UserError):
            sale_order._create_invoices(final=True)

        product_line.qty_delivered = 0.0
        credit_note = sale_order._create_invoices(final=True)
        self.assertEqual(credit_note.move_type, 'out_refund')
        self.assertEqual(credit_note.amount_total, 100.0)
        self.assertFalse(credit_note.invoice_line_ids.filtered('is_downpayment'))

        # Cancelled final invoice gives the down payment back
        credit_note.button_cancel()
        invoice.button_draft()
        invoice.button_cancel()
        self.assertEqual(downpayment_line.qty_invoiced, 1.0)
        self.assertEqual(downpayment_line.qty_to_invoice, -1.0)

    def test_variant_popup_qty_free(self):
        """
        Tests that the variant popup will correctly display the qty_free instead
        of the qty_remaining, like the other popups.
        """
        warehouse_2 = self.env['stock.warehouse'].create({
            'name': 'Warehouse 2',
            'code': 'WH2',
            'company_id': self.env.company.id,
        })
        color = self.env['product.attribute'].create({
            'name': 'Color',
            'create_variant': 'always',
        })
        black, white = self.env['product.attribute.value'].create([
            {'name': 'Black', 'attribute_id': color.id},
            {'name': 'White', 'attribute_id': color.id}
        ])
        product_template = self.env['product.template'].create({
            'name': 'Color Product',
            'available_in_pos': True,
            'is_storable': True,
            'tracking': 'lot',
            'attribute_line_ids': [Command.create({
                'attribute_id': color.id,
                'value_ids': [Command.set([black.id, white.id])]
            })]
        })

        black_product = product_template.product_variant_ids.filtered(
            lambda p: black in p.product_template_attribute_value_ids.product_attribute_value_id
        )
        lot_black = self.env['stock.lot'].create({
            'name': 'LOT1',
            'product_id': black_product.id,
            'company_id': self.env.company.id,
        })
        self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': black_product.id,
            'inventory_quantity': 50,
            'location_id': warehouse_2.lot_stock_id.id,
            'lot_id': lot_black.id,
        }).action_apply_inventory()

        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'warehouse_id': warehouse_2.id,
            'order_line': [Command.create({
                'product_id': black_product.id,
                'product_uom_qty': 50,
                'price_unit': 15.0,
            })]
        })
        sale_order.action_confirm()
        self.main_pos_config.with_user(self.pos_user).open_ui()
        self.start_pos_tour('test_variant_popup_qty_free', login="pos_user")


@tagged('post_install', '-at_install')
class TestPoSSalePayment(TestPointOfSaleHttpCommon, PaymentCommon):

    def test_pos_settle_so_with_downpayment(self):
        """Ensure that the POS correctly handles Sale Orders where a down payment was processed
        via a payment transaction with the automatic invoicing setting enabled.
        """
        self.product_a.available_in_pos = True
        self.env['ir.config_parameter'].sudo().set_param('sale.automatic_invoice', 'True')
        self.partner_a.email = "test.customer@example.com"
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [(0, 0, {
                'product_id': self.product_a.id,
                'product_uom_qty': 1,
                'price_unit': self.product_a.lst_price,
            })],
            'require_payment': True,
            'prepayment_percent': 0.3,
        })
        # Manual downpayment invoice
        down_payment = self.env['sale.advance.payment.inv'].sudo().create({
            'advance_payment_method': 'fixed',
            'fixed_amount': 50,
            'sale_order_ids': sale_order.ids,
        })
        down_payment.create_invoices()
        down_payment_invoices = sale_order.invoice_ids
        down_payment_invoices.action_post()
        # Online payment transaction for 30% downpayment
        tx = self._create_transaction(
                flow='direct',
                amount=sale_order.amount_total * sale_order.prepayment_percent,
                sale_order_ids=[sale_order.id],
                state='done',
                reference='Test Transaction',
            )
        tx._set_done()
        tx._post_process()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_pos_settle_so_with_downpayment', login="accountman")
<<<<<<< 157874aad3aebef5bc9268de6e17530641107e31

    def test_pos_downpayment_sale_invoice_creation(self):
        account = self.env['account.account'].create({'name': 'Test Downpayment Income Account',
                                                      'code': '12345',
                                                      'account_type': "income"})
        downpayment_product = self.env['product.product'].create({'name': 'Test Down Payment (POS)',
                                                                  "available_in_pos": False,
                                                                  'standard_price': 0.00,
                                                                  'list_price': 0.00,
                                                                  'weight': 0.00,
                                                                  'type': 'service',
                                                                  'purchase_ok': False,
                                                                  'property_account_income_id': account.id
                                                                  })

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [
                (0, 0, {
                    'name': self.product_a.name,
                    'product_id': self.product_a.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 100,
                    'tax_ids': False,
                })],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        self.main_pos_config.down_payment_product_id = downpayment_product
        self.start_pos_tour('PoSApplyDownpaymentInvoice')
        invoice = sale_order._create_invoices(final=True)
        invoice.action_post()

        downpayment_invoice = sale_order.pos_order_line_ids.order_id.account_move
        self.assertTrue(downpayment_invoice._is_downpayment())

        final_invoice_downpayment_line = sale_order.invoice_ids.invoice_line_ids.filtered(lambda r: r.quantity < 0)

        self.assertEqual(
            final_invoice_downpayment_line._get_downpayment_lines(),
            downpayment_invoice.invoice_line_ids,
        )

        downpayment_invoice_lines = downpayment_invoice.invoice_line_ids.filtered(self.main_pos_config.down_payment_product_id.id == "product_id")
        self.assertTrue(downpayment_invoice_lines.is_downpayment)
        self.assertEqual(downpayment_invoice_lines.account_id.id, account.id)

        so_downpayment_lines = invoice.invoice_line_ids.filtered('is_downpayment')
        self.assertTrue(so_downpayment_lines.is_downpayment)
        self.assertEqual(so_downpayment_lines.account_id.id, account.id)

    def test_amount_unpaid_invoice_linked_to_online_deposit(self):
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'product_uom_qty': 1,
                'price_unit': 1000,
                'tax_ids': False,
            })],
        })
        sale_order.action_confirm()
        tx = self._create_transaction(flow='direct', amount=300, sale_order_ids=[sale_order.id], state='done')
        tx._post_process()
        self.assertEqual(sale_order.amount_unpaid, 700)

        invoice = sale_order._create_invoices()
        invoice.action_post()
        self.assertEqual(invoice.transaction_ids, tx)
        self.assertEqual(sale_order.amount_unpaid, 0)

    def test_settled_so_invoice_keeps_so_customer_reference(self):
        self.main_pos_config.open_ui()
        product = self.desk_pad.product_variant_id
        partner = self.env['res.partner'].create({'name': 'Test Partner Ref'})

        def _settled_invoice(client_order_ref):
            so = self.env['sale.order'].sudo().create({
                'partner_id': partner.id,
                'client_order_ref': client_order_ref,
                'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 1})],
            })
            so.action_confirm()
            pos_order = self.env['pos.order'].create({
                'company_id': self.env.company.id,
                'session_id': self.main_pos_config.current_session_id.id,
                'partner_id': partner.id,
                'lines': [Command.create({
                    'product_id': product.id, 'price_unit': product.lst_price, 'qty': 1.0,
                    'tax_ids': [], 'price_subtotal': product.lst_price,
                    'price_subtotal_incl': product.lst_price,
                    'sale_order_line_id': so.order_line[0].id,
                    'sale_order_origin_id': so.id,
                })],
                'amount_total': product.lst_price, 'amount_tax': 0.0,
                'amount_paid': 0.0, 'amount_return': 0.0,
                'last_order_preparation_change': '{}',
            })
            pos_order.action_pos_order_invoice()
            return so, pos_order, pos_order.account_move

        so, pos_order, invoice = _settled_invoice('CUSTOMER-PO-12345')
        self.assertEqual(invoice.ref, 'CUSTOMER-PO-12345')
        self.assertEqual(invoice.invoice_origin, so.name)
        self.assertIn(pos_order, invoice.pos_order_ids)

        so, _, invoice = _settled_invoice(client_order_ref=False)
        self.assertEqual(invoice.ref, so.name)

    def test_consolidated_invoice_mixed_pos_and_so_orders(self):
        self.main_pos_config.open_ui()
        product = self.desk_pad.product_variant_id
        partner = self.env['res.partner'].create({'name': 'Test Partner Mixed Consolidated'})

        so = self.env['sale.order'].sudo().create({
            'partner_id': partner.id,
            'client_order_ref': 'PO-MIXED-999',
            'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 1})],
        })
        so.action_confirm()

        pos_order_so = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': partner.id,
            'pos_reference': 'Order 00099-001-0001',
            'lines': [Command.create({
                'product_id': product.id, 'price_unit': product.lst_price, 'qty': 1.0,
                'tax_ids': [], 'price_subtotal': product.lst_price,
                'price_subtotal_incl': product.lst_price,
                'sale_order_line_id': so.order_line[0].id,
                'sale_order_origin_id': so.id,
            })],
            'amount_total': product.lst_price, 'amount_tax': 0.0,
            'amount_paid': 0.0, 'amount_return': 0.0,
            'last_order_preparation_change': '{}',
        })

        pos_order_pos_only = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': partner.id,
            'pos_reference': 'Order 00099-001-0002',
            'lines': [Command.create({
                'product_id': product.id, 'price_unit': product.lst_price, 'qty': 1.0,
                'tax_ids': [], 'price_subtotal': product.lst_price,
                'price_subtotal_incl': product.lst_price,
            })],
            'amount_total': product.lst_price, 'amount_tax': 0.0,
            'amount_paid': 0.0, 'amount_return': 0.0,
            'last_order_preparation_change': '{}',
        })

        invoice = (pos_order_so | pos_order_pos_only)._generate_pos_order_invoice()
        self.assertEqual(invoice.ref, 'PO-MIXED-999')
        self.assertIn(so.name, invoice.invoice_origin)
        self.assertIn('Order 00099-001-0002', invoice.invoice_origin)
        self.assertEqual(set(invoice.pos_order_ids.ids), {pos_order_so.id, pos_order_pos_only.id})
||||||| e5c6ca8d218c66ea36700b02b45e3fcede325d30
=======


@odoo.tests.tagged('post_install', '-at_install')
class TestPosSaleAccount(TestPoSCommon):
    def test_repair_cogs(self):
        if not self.env['ir.module.module'].search([('name', '=', 'repair'), ('state', '=', 'installed')], limit=1):
            self.skipTest("Only tested with repair module installed")

        self.config = self.basic_config
        self.product1 = self.create_product('Product Fifo', self.categ_anglo, 10.0, 7.0)

        # start inventory with 10 items for each product
        self.adjust_inventory([self.product1], [2])

        # change cost(standard_price) of anglo products
        # then set inventory from 7 -> 10
        self.product1.write({'standard_price': 10.0})
        self.adjust_inventory([self.product1], [3])

        self.output_account = self.categ_anglo.property_stock_account_output_categ_id
        self.expense_account = self.categ_anglo.property_account_expense_categ_id
        self.valuation_account = self.categ_anglo.property_stock_valuation_account_id

        repair_type = self.env['stock.warehouse'].search([], limit=1).repair_type_id
        repair = self.env['repair.order'].create({
            'partner_id': self.partner.id,
            'picking_type_id': repair_type.id,
            'move_ids': [
                (0, 0, {
                    'repair_line_type': 'add',
                    'product_id': self.product1.id,
                    'product_uom_qty': 1,
                })
            ],
        })
        repair.action_repair_start()
        repair.action_repair_end()
        sale_order = self.env['sale.order'].browse(repair.action_create_sale_order()['res_id'])

        self.basic_config.open_ui()
        current_session = self.basic_config.current_session_id

        pos_order = {
            'amount_paid': 20,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 20,
            'company_id': self.env.company.id,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'to_invoice': True,
            'partner_id': self.partner.id,
            'pricelist_id': False,
            'lines': [[0,
                       0,
                       {'discount': 0,
                        'pack_lot_ids': [],
                        'price_unit': 20,
                        'product_id': self.product1.id,
                        'price_subtotal': 20,
                        'price_subtotal_incl': 20,
                        'sale_order_line_id': sale_order.order_line[0].id,
                        'sale_order_origin_id': sale_order.id,
                        'qty': 1,
                        'tax_ids': []}]],
            'name': 'Order 00044-003-0014',
            'session_id': current_session.id,
            'sequence_number': self.basic_config.journal_id.id,
            'payment_ids': [[0,
                             0,
                             {'amount': 20,
                              'name': fields.Datetime.now(),
                              'payment_method_id': self.basic_config.payment_method_ids[0].id}]],
            'user_id': self.env.uid,
            'uuid': str(uuid.uuid4()),
        }
        self.env['pos.order'].sync_from_ui([pos_order])
        invoice = sale_order.order_line.pos_order_line_ids.order_id.account_move
        cogs = invoice.line_ids.filtered(lambda line: line.display_type == 'cogs')
        self.assertEqual(len(cogs), 2)
        self.assertEqual(cogs.filtered(lambda l: l.account_id == self.output_account).credit, 7.0)
>>>>>>> e0d97d2c17200208d5f0054a33b836d0be0aa3aa

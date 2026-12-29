# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from odoo import fields, Command
from odoo.exceptions import UserError, AccessError
from odoo.tests import tagged
from odoo.addons.sale_purchase.tests.common import TestCommonSalePurchaseNoChart


@tagged('-at_install', 'post_install')
class TestSalePurchase(TestCommonSalePurchaseNoChart):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.company_data_2 = cls.setup_other_company()

        # create a generic Sale Order with 2 classical products and a purchase service
        SaleOrder = cls.env['sale.order']
        cls.analytic_plan = cls.env['account.analytic.plan'].create({'name': 'Plan Test'})
        cls.test_analytic_account_1, cls.test_analytic_account_2 = cls.env['account.analytic.account'].create([
            {
                'name': 'analytic_account_test_1',
                'plan_id': cls.analytic_plan.id,
            }, {
                'name': 'analytic_account_test_2',
                'plan_id': cls.analytic_plan.id,
            },
        ])
        cls.sale_order_1 = SaleOrder.create({
            'partner_id': cls.partner_a.id,
            'partner_invoice_id': cls.partner_a.id,
            'partner_shipping_id': cls.partner_a.id,
        })
        cls.sol1_service_deliver = cls.env['sale.order.line'].create({
            'product_id': cls.company_data['product_service_delivery'].id,
            'product_uom_qty': 1,
            'order_id': cls.sale_order_1.id,
            'tax_ids': False,
        })
        cls.sol1_product_order = cls.env['sale.order.line'].create({
            'product_id': cls.company_data['product_order_no'].id,
            'product_uom_qty': 2,
            'order_id': cls.sale_order_1.id,
            'tax_ids': False,
        })
        cls.sol1_service_purchase_1 = cls.env['sale.order.line'].create({
            'product_id': cls.service_purchase_1.id,
            'product_uom_qty': 4,
            'order_id': cls.sale_order_1.id,
            'tax_ids': False,
        })

        cls.sale_order_2 = SaleOrder.create({
            'partner_id': cls.partner_a.id,
            'partner_invoice_id': cls.partner_a.id,
            'partner_shipping_id': cls.partner_a.id,
        })
        cls.sol2_product_deliver = cls.env['sale.order.line'].create({
            'product_id': cls.company_data['product_delivery_no'].id,
            'product_uom_qty': 5,
            'order_id': cls.sale_order_2.id,
            'tax_ids': False,
        })
        cls.sol2_service_order = cls.env['sale.order.line'].create({
            'product_id': cls.company_data['product_service_order'].id,
            'product_uom_qty': 6,
            'order_id': cls.sale_order_2.id,
            'tax_ids': False,
        })
        cls.sol2_service_purchase_2 = cls.env['sale.order.line'].create({
            'product_id': cls.service_purchase_2.id,
            'product_uom_qty': 7,
            'order_id': cls.sale_order_2.id,
            'tax_ids': False,
        })

    def test_sale_create_purchase(self):
        """ Confirming 2 sales orders with a service that should create two PO, then cancelling the PO should shedule 1 next activity per SO """
        self.sale_order_1.action_confirm()
        self.sale_order_2.action_confirm()

        purchase_order = self.env['purchase.order'].search([('partner_id', '=', self.service_purchase_1.seller_ids.partner_id.id), ('state', '=', 'draft')])
        purchase_lines_so1 = self.env['purchase.order.line'].search([('sale_line_id', 'in', self.sale_order_1.order_line.ids)])
        purchase_line1 = purchase_lines_so1[0]

        purchase_lines_so2 = self.env['purchase.order.line'].search([('sale_line_id', 'in', self.sale_order_2.order_line.ids)])
        purchase_line2 = purchase_lines_so2[0]

        self.assertEqual(len(purchase_order), 2, "Two PO should have been created, from the 2 Sales orders")
        self.assertEqual(len(purchase_order.order_line), 2, "The purchase order should have 2 lines")
        self.assertIn(self.sale_order_1.name, purchase_order[1].origin, "The PO should have SO 1 in its source documents")
        self.assertIn(self.sale_order_2.name, purchase_order[0].origin, "The PO should have SO 2 in its source documents")
        self.assertEqual(len(purchase_lines_so1), 1, "Only one SO line from SO 1 should have create a PO line")
        self.assertEqual(len(purchase_lines_so2), 1, "Only one SO line from SO 2 should have create a PO line")
        self.assertEqual(len(purchase_order.activity_ids), 0, "No activity should be scheduled on the PO")
        self.assertEqual(set(purchase_order.mapped('state')), {'draft'}, "The created PO should be in draft state.")

        self.assertNotEqual(purchase_line1.product_id, purchase_line2.product_id, "The 2 PO line should have different products")
        self.assertEqual(purchase_line1.product_id, self.sol1_service_purchase_1.product_id, "The create PO line must have the same product as its mother SO line")
        self.assertEqual(purchase_line2.product_id, self.sol2_service_purchase_2.product_id, "The create PO line must have the same product as its mother SO line")

        self.assertEqual(purchase_line1.price_unit, self.service_purchase_1.seller_ids.price, "Unit price should be taken from the vendor line")
        self.assertEqual(purchase_line2.price_unit, self.service_purchase_2.seller_ids.price, "Unit price should be taken from the vendor line")
        self.assertEqual(purchase_line1.discount, self.service_purchase_1.seller_ids.discount, "Discount should be taken from the vendor line")

        purchase_order.button_cancel()

        self.assertEqual(len(self.sale_order_1.activity_ids), 1, "One activity should be scheduled on the SO 1 since the PO has been cancelled")
        self.assertEqual(self.sale_order_1.user_id, self.sale_order_1.activity_ids[0].user_id, "The activity should be assigned to the SO responsible")

        self.assertEqual(len(self.sale_order_2.activity_ids), 1, "One activity should be scheduled on the SO 2 since the PO has been cancelled")
        self.assertEqual(self.sale_order_2.user_id, self.sale_order_2.activity_ids[0].user_id, "The activity should be assigned to the SO responsible")

    def test_uom_conversion(self):
        """ Test generated PO use the right UoM according to product configuration """
        self.service_purchase_2.seller_ids.uom_id = self.env.ref('uom.product_uom_unit')
        self.sale_order_2.action_confirm()
        purchase_line = self.env['purchase.order.line'].search([('sale_line_id', '=', self.sol2_service_purchase_2.id)])  # only one line

        self.assertTrue(purchase_line, "The SO line should generate a PO line")
        self.assertEqual(purchase_line.uom_id, self.service_purchase_2.seller_ids.uom_id, "The UoM on the purchase line should be the one from the product configuration")
        self.assertNotEqual(purchase_line.uom_id, self.sol2_service_purchase_2.product_uom_id, "As the product configuration, the UoM on the SO line should still be different from the one on the PO line")
        self.assertEqual(purchase_line.product_qty, self.sol2_service_purchase_2.product_uom_qty * 12, "The quantity from the SO should be converted with th UoM factor on the PO line")

    def test_no_supplier(self):
        """ Test confirming SO with product with no supplier raise Error """
        # delete the suppliers
        self.service_purchase_1.seller_ids.unlink()
        # confirm the SO should raise UserError
        with self.assertRaises(UserError):
            self.sale_order_1.action_confirm()

    def test_copy_service_tracking_subcontract(self):
        """ Duplicating a 'Subcontracting RFQ' service must not raise, as its vendors are not copied """
        template_copy = self.service_purchase_1.product_tmpl_id.copy()
        self.assertFalse(template_copy.seller_ids)
        self.assertEqual(template_copy.service_tracking, 'no')

    def test_reconfirm_sale_order(self):
        """ Confirm SO, cancel it, then re-confirm it should not regenerate a purchase line """
        self.sale_order_1.action_confirm()

        purchase_order = self.env['purchase.order'].search([('partner_id', '=', self.service_purchase_1.seller_ids.partner_id.id), ('state', '=', 'draft')])
        purchase_lines = self.env['purchase.order.line'].search([('sale_line_id', 'in', self.sale_order_1.order_line.ids)])
        purchase_line = purchase_lines[0]

        self.assertEqual(len(purchase_lines), 1, "Only one purchase line should be created on SO confirmation")
        self.assertEqual(len(purchase_order), 1, "One purchase order should have been created on SO confirmation")
        self.assertEqual(len(purchase_order.order_line), 1, "Only one line on PO, after SO confirmation")
        self.assertEqual(purchase_order, purchase_lines.order_id, "The generated purchase line should be in the generated purchase order")
        self.assertEqual(purchase_order.state, 'draft', "Generated purchase should be in draft state")
        self.assertEqual(purchase_line.price_unit, self.service_purchase_1.seller_ids.price, "Purchase line price is the one from the supplier")
        self.assertEqual(purchase_line.product_qty, self.sol1_service_purchase_1.product_uom_qty, "Quantity on SO line is not the same on the purchase line (same UoM)")

        self.sale_order_1._action_cancel()

        self.assertEqual(len(purchase_order.activity_ids), 1, "One activity should be scheduled on the PO since a SO has been cancelled")

        purchase_order = self.env['purchase.order'].search([('partner_id', '=', self.service_purchase_1.seller_ids.partner_id.id), ('state', '=', 'draft')])
        purchase_lines = self.env['purchase.order.line'].search([('sale_line_id', 'in', self.sale_order_1.order_line.ids)])
        purchase_line = purchase_lines[0]

        self.assertEqual(len(purchase_lines), 1, "Always one purchase line even after SO cancellation")
        self.assertTrue(purchase_order, "Always one purchase order even after SO cancellation")
        self.assertEqual(len(purchase_order.order_line), 1, "Still one line on PO, even after SO cancellation")
        self.assertEqual(purchase_order, purchase_lines.order_id, "The generated purchase line should still be in the generated purchase order")
        self.assertEqual(purchase_order.state, 'draft', "Generated purchase should still be in draft state")
        self.assertEqual(purchase_line.price_unit, self.service_purchase_1.seller_ids.price, "Purchase line price is still the one from the supplier")
        self.assertEqual(purchase_line.product_qty, self.sol1_service_purchase_1.product_uom_qty, "Quantity on SO line should still be the same on the purchase line (same UoM)")

        self.sale_order_1.action_draft()
        self.sale_order_1.action_confirm()

        purchase_order = self.env['purchase.order'].search([('partner_id', '=', self.service_purchase_1.seller_ids.partner_id.id), ('state', '=', 'draft')])
        purchase_lines = self.env['purchase.order.line'].search([('sale_line_id', 'in', self.sale_order_1.order_line.ids)])
        purchase_line = purchase_lines[0]

        self.assertEqual(len(purchase_lines), 1, "Still only one purchase line should be created even after SO reconfirmation")
        self.assertEqual(len(purchase_order), 1, "Still one purchase order should be after SO reconfirmation")
        self.assertEqual(len(purchase_order.order_line), 1, "Only one line on PO, even after SO reconfirmation")
        self.assertEqual(purchase_order, purchase_lines.order_id, "The generated purchase line should be in the generated purchase order")
        self.assertEqual(purchase_order.state, 'draft', "Generated purchase should be in draft state")
        self.assertEqual(purchase_line.price_unit, self.service_purchase_1.seller_ids.price, "Purchase line price is the one from the supplier")
        self.assertEqual(purchase_line.product_qty, self.sol1_service_purchase_1.product_uom_qty, "Quantity on SO line is not the same on the purchase line (same UoM)")

    def test_update_ordered_sale_quantity(self):
        """ Test the purchase order behovior when changing the ordered quantity on the sale order line.
            Increase of qty on the SO
            - If PO is draft ['draft', 'sent', 'to approve'] : increase the quantity on the PO
            - If PO is confirmed ['purchase', 'cancel'] : create a new PO

            Decrease of qty on the SO
            - If PO is draft  ['draft', 'sent', 'to approve'] : next activity on the PO
            - If PO is confirmed ['purchase', 'cancel'] : next activity on the PO
        """
        self.sale_order_1.action_confirm()

        purchase_order = self.env['purchase.order'].search([('partner_id', '=', self.service_purchase_1.seller_ids.partner_id.id), ('state', '=', 'draft')])
        purchase_lines = self.env['purchase.order.line'].search([('sale_line_id', 'in', self.sale_order_1.order_line.ids)])
        purchase_line = purchase_lines[0]

        self.assertEqual(purchase_order.state, 'draft', "The created purchase should be in draft state")
        self.assertFalse(purchase_order.activity_ids, "There is no activities on the PO")
        self.assertEqual(purchase_line.product_qty, self.sol1_service_purchase_1.product_uom_qty, "Quantity on SO line is not the same on the purchase line (same UoM)")

        # increase the ordered quantity on sale line
        self.sol1_service_purchase_1.write({'product_uom_qty': self.sol1_service_purchase_1.product_uom_qty + 12})  # product_uom_qty = 16
        self.assertEqual(purchase_line.product_qty, self.sol1_service_purchase_1.product_uom_qty, "The quantity of draft PO line should be increased as the one from the sale line changed")

        sale_line_old_quantity = self.sol1_service_purchase_1.product_uom_qty

        # decrease the ordered quantity on sale line
        self.sol1_service_purchase_1.write({'product_uom_qty': self.sol1_service_purchase_1.product_uom_qty - 3})  # product_uom_qty = 13
        self.assertEqual(len(purchase_order.activity_ids), 1, "One activity should have been created on the PO")
        self.assertEqual(purchase_order.activity_ids.user_id, purchase_order.user_id, "Activity assigned to PO responsible")
        self.assertEqual(purchase_order.activity_ids.state, 'today', "Activity is for today, as it is urgent")

        # confirm the PO
        purchase_order.button_confirm()

        # decrease the ordered quantity on sale line
        self.sol1_service_purchase_1.write({'product_uom_qty': self.sol1_service_purchase_1.product_uom_qty - 5})  # product_uom_qty = 8

        self.env.invalidate_all()  # Note: creating a second activity will not refresh the cache

        self.assertEqual(purchase_line.product_qty, sale_line_old_quantity, "The quantity on the PO line should not have changed.")
        self.assertEqual(len(purchase_order.activity_ids), 2, "a second activity should have been created on the PO")
        self.assertEqual(purchase_order.activity_ids.mapped('user_id'), purchase_order.user_id, "Activities assigned to PO responsible")
        self.assertEqual(purchase_order.activity_ids.mapped('state'), ['today', 'today'], "Activities are for today, as it is urgent")

        # increase the ordered quantity on sale line
        delta = 8
        self.sol1_service_purchase_1.write({'product_uom_qty': self.sol1_service_purchase_1.product_uom_qty + delta})  # product_uom_qty = 16

        self.assertEqual(purchase_line.product_qty, sale_line_old_quantity, "The quantity on the PO line should not have changed.")
        self.assertEqual(len(purchase_order.activity_ids), 2, "Always 2 activity on confirmed the PO")

        purchase_order2 = self.env['purchase.order'].search([('partner_id', '=', self.service_purchase_1.seller_ids.partner_id.id), ('state', '=', 'draft')])
        purchase_lines = self.env['purchase.order.line'].search([('sale_line_id', 'in', self.sale_order_1.order_line.ids)])
        purchase_lines2 = purchase_lines.filtered(lambda pol: pol.order_id == purchase_order2)
        purchase_line2 = purchase_lines2[0]

        self.assertTrue(purchase_order2, "A second PO is created by increasing sale quantity when first PO is confirmed")
        self.assertEqual(purchase_order2.state, 'draft', "The second PO is in draft state")
        self.assertNotEqual(purchase_order, purchase_order2, "The 2 PO are different")
        self.assertEqual(len(purchase_lines), 2, "The same Sale Line has created 2 purchase lines")
        self.assertEqual(len(purchase_order2.order_line), 1, "The 2nd PO has only one line")
        self.assertEqual(purchase_line2.sale_line_id, self.sol1_service_purchase_1, "The 2nd PO line came from the SO line sol1_service_purchase_1")
        self.assertEqual(purchase_line2.product_qty, delta, "The quantity of the new PO line is the quantity added on the Sale Line, after first PO confirmation")

    def test_pol_description(self):
        """
        test cases when product names are different from how the vendor refers to, which is allowed
        """
        service = self.env['product.product'].create({
            'name': 'Super Product',
            'type': 'service',
            'service_tracking': 'subcontract',
            'seller_ids': [(0, 0, {
                'partner_id': self.partner_vendor_service.id,
                'min_qty': 1,
                'price': 10,
                'product_code': 'C01',
                'product_name': 'Name01',
                'sequence': 1,
            })]
        })

        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [
                (0, 0, {
                    'name': service.name,
                    'product_id': service.id,
                    'product_uom_qty': 1,
                })
            ],
        })
        so.action_confirm()

        po = self.env['purchase.order'].search([('partner_id', '=', self.partner_vendor_service.id)], order='id desc', limit=1)
        self.assertEqual(po.order_line.label, "[C01] Name01")

    def test_pol_custom_attribute(self):
        """
         test that custom atributes are passed from the SO the PO for service products
        """
        # Setup service product variants
        product_attribute = self.env['product.attribute'].create({
            'name': 'product attribute',
            'display_type': 'radio',
            'create_variant': 'always'
        })

        product_attribute_value = self.env['product.attribute.value'].create({
            'name': 'single product attribute value',
            'is_custom': True,
            'attribute_id': product_attribute.id
        })

        product_attribute_line = self.env['product.template.attribute.line'].create({
            'attribute_id': product_attribute.id,
            'product_tmpl_id': self.service_purchase_1.product_tmpl_id.id,
            'value_ids': [Command.link(product_attribute_value.id)]
        })

        custom_value = "test"

        # create and confirm SO
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [
                Command.create({
                    'product_id': self.service_purchase_1.id,
                    'product_uom_qty': 1,
                    'product_custom_attribute_value_ids': [
                        Command.create({
                            'custom_product_template_attribute_value_id': product_attribute_line.product_template_value_ids.id,
                            'custom_value': custom_value,
                        })
                    ],
                })
            ],
        })
        sale_order.action_confirm()
        pol = sale_order._get_purchase_orders().order_line
        self.assertEqual(pol.name, f"{product_attribute.name}: {product_attribute_value.name}: {custom_value}")

    def test_service_tracking_subcontract_multi_company_validation(self):
        """ Test the service tracking 'subcontract' in a multi-company environment.

        Since 'service_tracking' is non-company-dependent field:
        1. Setting it to 'subcontract' in Company 1 applies it globally.
        2. A Vendor (seller_ids) must be defined for each company where the product is sold.
        3. If sold in Company 1 (with vendor), a PO should be created.
        4. If sold in Company 2 (without vendor), an Error should be raised.
        """
        company_1 = self.env.company
        company_2 = self.company_data_2['company']
        self.env.user.company_ids += company_2
        self.assertTrue(self.service_purchase_1.service_tracking == 'subcontract')
        self.assertTrue(self.service_purchase_1.with_company(company_2).service_tracking == 'subcontract')
        order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'company_id': company_2.id,
            'order_line': [
                Command.create({
                    'product_id': self.service_purchase_1.id,
                    'product_uom_qty': 1,
                })
            ]
        })
        # FIXME: there is some sort of multi-company misconfiguration with the permissions that require a sudo here
        # for this test to run. Issue doesn't occur when running test locally => probably some other module is messing
        # with the permissions and/or there's an issue with the subsidiary setup
        with self.assertRaises(UserError):
            order.sudo().with_company(company_1).action_confirm()

        order2 = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'company_id': company_1.id,
            'order_line': [
                Command.create({
                    'product_id': self.service_purchase_1.id,
                    'product_uom_qty': 1,
                })
            ]
        })

        # FIXME: same sudo issue as above
        order2.sudo().with_company(company_2).action_confirm()
        self.assertTrue(order2.purchase_order_count)

    def test_service_tracking_subcontract_branch_tax_propagation(self):
        """
        Ensure that SO/PO of a branch can use root company's taxes
        """
        branch = self.env['res.company'].create({
            'name': "Branch Company",
            'parent_id': self.env.company.id,
        })
        self.env.user.company_id = branch
        service_product = self.env['product.product'].create({
            'name': "Branch Out-sourced Service",
            'standard_price': 200.0,
            'type': 'service',
            'invoice_policy': 'delivery',
            'taxes_id': self.company_data['default_tax_sale'],
            'supplier_taxes_id': self.company_data['default_tax_purchase'],
            'service_tracking': 'subcontract',
            'seller_ids': [Command.create({
                'partner_id': self.partner_b.id,
                'min_qty': 1,
                'price': 100,
            })],
        })
        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': service_product.id,
            })],
        })
        self.assertEqual(so.order_line.tax_ids, self.company_data['default_tax_sale'])
        so.action_confirm()
        self.assertEqual(so.order_line.purchase_line_ids.tax_ids, self.company_data['default_tax_purchase'])

    def test_sale_purchase_forecasted_stock_without_stock(self):
        """ Test available and forecasted qty in SO line widget """
        if self.env['ir.module.module']._get('stock').state == 'installed':
            self.skipTest("Stock is installed, can't test stock without stock flow.")  # Will still run in single app build

        # Setup: Create a product with qty on hand and SO line with that product
        self.product.qty_available = 25  # consu product
        self.product.is_storable = True
        self.assertEqual(self.product.virtual_available, 25)  # Makes sure no PO or SO impacting forecasted
        sale_order_1, sale_order_2 = self.env['sale.order'].create([{
            'partner_id': self.partner_a.id,
            'commitment_date': fields.Datetime.now() + timedelta(days=2),
            'order_line': [
                Command.create({
                    'product_id': self.product.id,
                    'product_uom_qty': 10,
                })
            ]}, {
            'partner_id': self.partner_a.id,
                'commitment_date': fields.Datetime.now() + timedelta(days=12),  # After PO below
                'order_line': [
                    Command.create({
                        'product_id': self.product.id,
                        'product_uom_qty': 20,
                    })
                ]
        }])

        po = self.env['purchase.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'name': self.product_a.name,
                'product_id': self.product.id,
                'product_qty': 50,
                'date_planned': fields.Datetime.now() + timedelta(days=10)
            })],
        })

        self.assertEqual(sale_order_1.order_line[0].qty_delivered, 0.0)
        self.assertEqual(sale_order_1.order_line[0].qty_available_today, 25.0)
        self.assertEqual(self.product.outgoing_qty, 0.0)

        # confirming order 1 should show up on incoming qty ANd forecasted at_date
        sale_order_1.action_confirm()
        self.env.invalidate_all()
        self.assertEqual(self.product.outgoing_qty, 10.0)
        self.assertEqual(sale_order_1.order_line[0].virtual_available_at_date, 15.0)
        self.assertEqual(sale_order_2.order_line[0].virtual_available_at_date, 15.0)
        self.assertEqual(sale_order_2.order_line[0].qty_available_today, 15.0)  # 25 on_hand - 10 reserved

        # Validating purchase should show up on incoming qty ANd forecasted at_date ONLY on SOs with date > day + 10
        po.button_confirm()
        self.env.invalidate_all()
        self.assertEqual(self.product.incoming_qty, 50.0)
        self.assertEqual(sale_order_1.order_line[0].virtual_available_at_date, 15.0)
        self.assertEqual(sale_order_2.order_line[0].virtual_available_at_date, 65.0)
        self.assertEqual(sale_order_2.order_line[0].qty_available_today, 15.0)

        # confirming order 2 should show up on incoming qty ANd forecasted at_date ONLY on SOs with date > day + 12
        sale_order_2.action_confirm()
        self.env.invalidate_all()
        self.assertEqual(self.product.outgoing_qty, 30.0)
        self.assertEqual(sale_order_1.order_line[0].virtual_available_at_date, 15.0)
        self.assertEqual(sale_order_2.order_line[0].virtual_available_at_date, 45.0)
        self.assertEqual(sale_order_2.order_line[0].qty_available_today, 0.0)  # 25 on_hand - 30 reserved, min 0

        sale_order_1.deliver_sold_quantity()
        sale_order_1._create_invoices().action_post()
        self.env.invalidate_all()
        self.assertEqual(self.product.qty_available, 15.0)  # 25 on_hand - 10 sold
        self.assertEqual(self.product.outgoing_qty, 20.0)  # 30 outgoing - 10 sold
        self.assertEqual(sale_order_2.order_line[0].qty_available_today, 0.0)  # 15 on_hand - 20 reserved, min 0
        self.assertEqual(sale_order_2.order_line[0].virtual_available_at_date, 45.0)

        po.action_receive()
        po.action_create_invoice()
        po.invoice_ids.invoice_date = fields.Date.today()
        po.invoice_ids.action_post()
        self.env.invalidate_all()
        self.assertEqual(self.product.qty_available, 65.0)  # 15 on_hand + 50 received
        self.assertEqual(self.product.incoming_qty, 0)
        self.assertEqual(sale_order_2.order_line[0].qty_available_today, 45.0)
        self.assertEqual(sale_order_2.order_line[0].virtual_available_at_date, 45.0)

        sale_order_2.deliver_sold_quantity()
        sale_order_2._create_invoices().action_post()
        self.env.invalidate_all()
        self.assertEqual(self.product.qty_available, 45.0)  # 65 on_hand - 20 sold
        self.assertEqual(self.product.outgoing_qty, 0.0)

        self.product.is_storable = False  # revert to original state

    def test_purchase_service_qty_increase_with_uom_conversion(self):
        """Ensure that increasing the quantity of a service-to-purchase product
        with different Sales UoM and Purchase UoM correctly computes the qty
        in the Purchase Order.

        Case:
        - SO created with 1 dozen → PO = 12 units
        - SO increased to 2 dozen → new PO should be 12 units
        """
        self.service_purchase_2.seller_ids.uom_id = self.env.ref('uom.product_uom_unit')
        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [
                Command.create({
                    'name': self.service_purchase_2.name,
                    'product_id': self.service_purchase_2.id,
                    'product_uom_qty': 1,
                    'product_uom_id': self.env.ref('uom.product_uom_dozen').id,
                })
            ],
        })
        so.action_confirm()
        # Case 1: initial confirmation with 1 dozen
        po_1 = so._get_purchase_orders()
        self.assertEqual(po_1.order_line.product_qty, 12, "Initial PO should have 12 units (1 dozen  from SOL converted to PO uom)")
        po_1.button_confirm()
        # Case 2: increase SO quantity to 2 dozen
        so.order_line.product_uom_qty = 2
        po_2 = so._get_purchase_orders() - po_1
        self.assertEqual(po_2.order_line.product_qty, 12, "The quantity on the SO line should be converted to the purchase UoM.")

    def test_purchase_service_qty_second_increase_on_draft_po(self):
        """ Increasing the SO line qty twice after the first PO is confirmed
        should only add the increase to the draft PO line, not the full SO qty.
        """
        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.service_purchase_1.id,
                'product_uom_qty': 5,
            })],
        })
        so.action_confirm()
        po_1 = so._get_purchase_orders()
        self.assertEqual(po_1.order_line.product_qty, 5)
        po_1.button_confirm()

        so.order_line.product_uom_qty = 8
        po_2 = so._get_purchase_orders() - po_1
        self.assertEqual(po_2.order_line.product_qty, 3)

        so.order_line.product_uom_qty = 10
        self.assertEqual(so._get_purchase_orders(), po_1 | po_2, "No new PO should be created while the last one is still a draft")
        self.assertEqual(po_2.order_line.product_qty, 5, "Only the increase should be added on the draft PO line")
        self.assertEqual(sum(so.order_line.purchase_line_ids.mapped('product_qty')), 10, "The purchased qty should match the sold qty")

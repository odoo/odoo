# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import odoo
<<<<<<< 3031f8ba3a8bad66cdbbe3186c85a03521cca16c
||||||| 3625f61d09138dbf51c182e4010f5fb023557478
from odoo.addons.point_of_sale.tests.common import TestPoSCommon
=======
from odoo import Command
from odoo.addons.point_of_sale.tests.common import TestPoSCommon
>>>>>>> fb3610e6cbb6a9ffb72d716fbb579b34232df8fd
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@odoo.tests.tagged('post_install', '-at_install')
class TestPoSSaleReport(TestPointOfSaleHttpCommon):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.pos_user.write({
            'group_ids': [
                (4, cls.env.ref('sales_team.group_sale_salesman_all_leads').id),
            ]
        })

        cls.config = cls.basic_config
        cls.product0 = cls.create_product('Product 0', cls.categ_basic, 0.0, 0.0)
        cls.partner_1 = cls.env['res.partner'].create({'name': 'Test Partner 1'})
        # Ensure that adding a uom to the product with a factor != 1
        # does not cause an error in weight and volume calculation
        cls.uom_reference = cls.env['uom.uom'].create({
            'name': 'Reference Unit',
            'relative_factor': 1,
        })
        cls.uom_dozen = cls.env['uom.uom'].create({
            'name': 'Dozen',
            'relative_factor': 12,
            'relative_uom_id': cls.uom_reference.id,
        })
        cls.product0.uom_id = cls.uom_dozen

    def test_weight_and_volume(self):
        self.product0.lst_price = 10
        self.product0.product_tmpl_id.weight = 3
        self.product0.product_tmpl_id.volume = 4

        self.open_new_session()
        session = self.pos_session
        orders = []

        # Process two orders
        orders.append(self.create_ui_order_data([(self.product0, 3), (self.product0, 3)]))
        orders.append(self.create_ui_order_data([(self.product0, 1)]))
        self.env['pos.order'].sync_from_ui(orders)
        # Duplicate the first line of the first order

        session.close_session_from_ui()

        # PoS Orders have negative IDs to avoid conflict, so reports[0] will correspond to the newest order
        reports = self.env['sale.report'].sudo().search([('product_id', '=', self.product0.id)], order='id', limit=2)
        self.assertEqual(reports[0].weight, 3)
        self.assertEqual(reports[0].volume, 4)
        self.assertEqual(reports[1].weight, 18)
        self.assertEqual(reports[1].volume, 24)

    def test_refund_line_report_prices_sign(self):
        test_product = self.env['product.product'].create({
            'name': 'Test Product',
            'list_price': 10.00,
            'taxes_id': False,
            'available_in_pos': True,
        })
        self.main_pos_config.with_user(self.pos_user).open_ui()
        current_session = self.main_pos_config.current_session_id

        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'refund_multiple_products_amounts_compliance', login="pos_user")

        closing_data = current_session.get_closing_control_data()
        cash_details = closing_data['default_cash_details']
        expected_cashbox_amount = cash_details['payment_amount']
        cash_pm = self.main_pos_config._get_cash_payment_method()
        current_session.close_session_from_ui({
            cash_pm.id: expected_cashbox_amount,
        })
        self.assertEqual(current_session.state, 'closed')

        report = self.env['sale.report'].sudo().search([('product_id', '=', test_product.id), ('name', 'ilike', '% REFUND')], order='id', limit=1)
        self.assertEqual(report.product_uom_qty, -2)
        self.assertEqual(report.price_subtotal, report.product_uom_qty * test_product.list_price)
        self.assertEqual(report.price_total, report.price_subtotal)

    def test_weight_and_volume_product_variant(self):
        colors = ['red', 'blue']
        prod_attr = self.env['product.attribute'].create({'name': 'Color', 'create_variant': 'dynamic'})
        prod_attr_values = self.env['product.attribute.value'].create([{'name': color, 'attribute_id': prod_attr.id, 'sequence': 1} for color in colors])

        uom_unit = self.env.ref('uom.product_uom_unit')
        product_template = self.env['product.template'].create({
            'name': 'Sofa',
            'uom_id': uom_unit.id,
            'attribute_line_ids': [(0, 0, {
                'attribute_id': prod_attr.id,
                'value_ids': [(6, 0, prod_attr_values.ids)]
            })]
        })
        prod_tmpl_attrs = self.env['product.template.attribute.value'].search([
            ('attribute_line_id', '=', product_template.attribute_line_ids.id),
            ('product_attribute_value_id', 'in', prod_attr_values.ids)
        ])

        product_1 = product_template._create_product_variant(prod_tmpl_attrs[0])
        product_1.weight = 1
        product_1.volume = 1

        product_2 = product_template._create_product_variant(prod_tmpl_attrs[1])
        product_2.weight = 2
        product_2.volume = 2

        self.open_new_session()
        session = self.pos_session

        order = self.create_ui_order_data([(product_1, 3), (product_2, 3)])
        self.env['pos.order'].sync_from_ui([order])

        session.close_session_from_ui()

        report = self.env['sale.report'].sudo().search([('product_id', '=', product_1.id)], order='id', limit=1)
        self.assertEqual(report.weight, 3)
        self.assertEqual(report.weight, 3)
        report = self.env['sale.report'].sudo().search([('product_id', '=', product_2.id)], order='id', limit=1)
        self.assertEqual(report.weight, 6)
        self.assertEqual(report.weight, 6)

    def test_different_shipping_address(self):
        product = self.create_product('Product', self.categ_basic, 1, 1)
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.customer.id,
            'partner_shipping_id': self.other_customer.id,
            'order_line': [(0, 0, {
                'product_id': product.id,
            })],
        })
        self.open_new_session()

        data = self.create_ui_order_data([(product, 1)], {}, self.customer, True)
        data['lines'][0][2]['sale_order_origin_id'] = sale_order.id
        data['lines'][0][2]['sale_order_line_id'] = sale_order.order_line[0].id
        order_ids = self.env['pos.order'].sync_from_ui([data])

        move_id = self.env['account.move'].browse(order_ids['pos.order'][0]['account_move'])
        self.assertEqual(move_id.partner_id.id, self.customer.id)
        self.assertEqual(move_id.partner_shipping_id.id, self.other_customer.id)

    def test_pos_sale_margin_report(self):
        product1 = self.create_product('Product 1', self.categ_basic, 150, standard_price=50)
        self.open_new_session()
        session = self.pos_session

        self.env['pos.order'].create({
            'session_id': session.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': product1.id,
                'price_unit': 450,
                'discount': 5.0,
                'qty': 1.0,
                'price_subtotal': 150,
                'price_subtotal_incl': 150,
                'total_cost': 50,
            })],
            'amount_total': 150.0,
            'amount_tax': 0.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })

        # PoS Orders have negative IDs to avoid conflict, so reports[0] will correspond to the newest order
        reports = self.env['sale.report'].sudo().search([('product_id', '=', product1.id)], order='id')

        self.assertEqual(reports[0].margin, 100)

    def test_pos_sale_margin_report_refund_sign(self):
        product = self.create_product('Refund Product', self.categ_basic, 150, standard_price=75)

        self.open_new_session()
        self.env['pos.order'].create({
            'session_id': self.pos_session.id,
            'is_refund': True,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': product.id,
                'price_unit': 150,
                'qty': -1.0,
                'price_subtotal': 150,
                'price_subtotal_incl': 150,
                'total_cost': -75,
            })],
            'amount_total': -150.0,
            'amount_tax': 0.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })

        reports = self.env['sale.report'].sudo().search([('product_id', '=', product.id)], order='id')
        self.assertEqual(reports[0].margin, -75)
        self.assertAlmostEqual(reports[0].margin_percent, 0.5)
        self.assertEqual(reports[0].purchase_price, -75)

    def test_refund_and_resettle_sale_order_qty(self):
        """ Settling a SO in PoS, refunding it and settling it again must not
        cancel out the SO quantity in the sales report.
        """

        def get_pos_order_with_so(sale_order):
            data = self.create_ui_order_data([(self.product0, 1)])
            data['lines'][0][2]['sale_order_origin_id'] = sale_order.id
            data['lines'][0][2]['sale_order_line_id'] = sale_order.order_line[0].id
            order_ids = self.env['pos.order'].sync_from_ui([data])
            return self.env['pos.order'].browse(order_ids['pos.order'][0]['id'])

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_1.id,
            'order_line': [Command.create({'product_id': self.product0.id, 'product_uom_qty': 1})],
        })
        sale_order.action_confirm()
        self.open_new_session()
        pos_order = get_pos_order_with_so(sale_order)
        refund_order = self.env['pos.order'].browse(pos_order.refund()['res_id'])
        self.assertFalse(refund_order.lines.sale_order_line_id)

        get_pos_order_with_so(sale_order)
        self.env.flush_all()
        reports = self.env['sale.report'].sudo().search([('product_id', '=', self.product0.id)])
        self.assertEqual(sum(reports.mapped('product_uom_qty')), 1)

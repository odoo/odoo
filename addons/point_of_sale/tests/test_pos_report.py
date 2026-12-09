# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

import odoo

from odoo import Command
from odoo.addons.point_of_sale.tests.common import TestPoSCommon

@odoo.tests.tagged('post_install', '-at_install')
class TestReportSession(TestPoSCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.basic_config

    def test_report_session(self):

        self.tax1 = self.env['account.tax'].create({
            'name': 'Tax 1',
            'amount': 10,
            'price_include_override': 'tax_included',
        })
        self.product1 = self.create_product('Product A', self.categ_basic, 110, self.tax1.id)

        self.config.open_ui()
        self.res_users_partner_manager_user = self.env['res.users'].create({
            'name': "Product Manager",
            'login': "products",
            'email': "productmanager@yourcompany.com",
            'group_ids': [(6, 0, [self.env.ref('product.group_product_manager').id])],
        })
        session_id = self.config.current_session_id.id
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': session_id,
            'partner_id': self.partner_a.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.product1.id,
                'price_unit': 110,
                'discount': 0,
                'qty': 1,
                'tax_ids': [[6, False, [self.tax1.id]]],
                'price_subtotal': 100,
                'price_subtotal_incl': 110,
            })],
            'pricelist_id': self.config.pricelist_id.id,
            'amount_paid': 110.0,
            'amount_total': 110.0,
            'amount_tax': 10.0,
            'amount_return': 0.0,
            'to_invoice': False,
        })

        self.make_payment(order, self.bank_split_pm1, 60)
        self.make_payment(order, self.bank_pm1, 50)

        self.config.current_session_id.close_session_from_ui()

        # PoS Orders have negative IDs to avoid conflict, so reports[0] will correspond to the newest order
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=[session_id])
        # self.assertEqual(bank_payment[0]['cash_moves'][0]['amount'], 40)  TODO WAN
        self.assertEqual(report['products_info']['total'], 100, "Total amount of products should be 100, as we want total without tax")
        self.assertEqual(report['products'][0]['products'][0]['base_amount'], 100, "Base amount of product should be 100, as we want price without tax")
        self.assertEqual(report['products'][0]['total'], 100, "Category total should be 100, as it is tax excluded")
        self.assertEqual(report['products'][0]['total_paid'], 110, "Category total paid should be 110, as it matches the price paid for its products")

    def test_report_session_2(self):

        self.product1 = self.create_product('Product A', self.categ_basic, 100)

        self.config.open_ui()
        session_id_1 = self.config.current_session_id.id
        order_info = {'company_id': self.env.company.id,
                      'session_id': session_id_1,
                      'partner_id': self.partner_a.id,
                      'lines': [(0, 0, {
                          'name': "OL/0001",
                          'product_id': self.product1.id,
                          'price_unit': 100,
                          'discount': 0,
                          'qty': 1,
                          'tax_ids': [],
                          'price_subtotal': 100,
                          'price_subtotal_incl': 100,
                      })],
                      'pricelist_id': self.config.pricelist_id.id,
                      'amount_paid': 100.0,
                      'amount_total': 100.0,
                      'amount_tax': 0.0,
                      'amount_return': 0.0,
                      'to_invoice': False,
                      }

        order = self.env['pos.order'].create(order_info)
        self.make_payment(order, self.bank_pm1, 100)

        order = self.env['pos.order'].create(order_info)
        self.make_payment(order, self.cash_pm1, 100)

        self.config.current_session_id.close_session_from_ui()

        self.config.open_ui()
        session_id_2 = self.config.current_session_id.id
        order_info['session_id'] = session_id_2
        order = self.env['pos.order'].create(order_info)
        self.make_payment(order, self.bank_pm1, 100)

        order = self.env['pos.order'].create(order_info)
        self.make_payment(order, self.cash_pm1, 100)

        self.config.current_session_id.close_session_from_ui()

        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details()
        for payment in report['payments']:
            session_name = self.env['pos.session'].browse(payment['session']).name
            payment_method_name = self.env['pos.payment.method'].browse(payment['id']).name
            self.assertEqual(payment['name'], payment_method_name + " " + session_name)

        pdf = self.env['ir.actions.report']._render_qweb_pdf('point_of_sale.sale_details_report', res_ids=session_id_2)
        self.assertTrue(pdf)

    def test_report_listing(self):
        product1 = self.create_product('Product 1', self.categ_basic, 150)
        product2 = self.create_product('Product 2', self.categ_basic, 150)

        cash_payment_method = self.env['pos.payment.method'].create({
            'name': 'Cash',
            'type': 'cash',
            'receivable_account_id': self.company_data['default_account_receivable'].id,
            'journal_id': self.company_data['default_journal_cash'].id,
            'company_id': self.env.company.id,
        })
        bank_payment_method = self.env['pos.payment.method'].create({
            'name': 'Bank',
            'type': 'bank',
            'journal_id': self.company_data['default_journal_bank'].id,
            'receivable_account_id': self.company_data['default_account_receivable'].id,
            'company_id': self.env.company.id,
        })
        self.config.write({'payment_method_ids': [(5, 0), (4, bank_payment_method.id), (4, cash_payment_method.id)]})

        self.open_new_session()
        session = self.pos_session

        self.tax_sale_a['amount'] = 10
        order = self.env['pos.order'].create({
            'session_id': session.id,
            'lines': [(0, 0, {
                'name': "TR/0001",
                'product_id': product1.id,
                'price_unit': 150,
                'discount': 0,
                'qty': 1.0,
                'price_subtotal': 150,
                'tax_ids': [(6, 0, self.tax_sale_a.ids)],
                'price_subtotal_incl': 165,
            }), (0, 0, {
                'name': "TR/0001",
                'product_id': product2.id,
                'price_unit': 150,
                'discount': 0,
                'qty': 1.0,
                'price_subtotal': 150,
                'tax_ids': [(6, 0, self.tax_sale_a.ids)],
                'price_subtotal_incl': 165,
            })],
            'amount_total': 330.0,
            'amount_tax': 30.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })
        payment_context = {"active_ids": order.ids, "active_id": order.id}

        order_payment = self.env['pos.make.payment'].with_context(**payment_context).create([{
            'amount': am,
            'payment_method_id': pm
        } for am in [65, 100] for pm in [cash_payment_method.id, bank_payment_method.id]])
        for payment in order_payment:
            payment.with_context(**payment_context).check()

        order_report_lines = self.env['report.pos.order'].sudo().search([('order_id', '=', order.id)])

        # the 2 lines of the order, reported once per payment method that settled it
        self.assertEqual(len(order_report_lines), 4)
        self.assertEqual(order_report_lines.mapped('payment_method_id'), cash_payment_method | bank_payment_method)

        for report_line in order_report_lines:
            # each method paid 165 of the 330 of the order, so it carries half of every line
            self.assertEqual(report_line.price_total, 82.5)

        # the split changes nothing to what the order weighs in the report
        self.assertEqual(sum(order_report_lines.mapped('price_total')), 330.0)
        self.assertEqual(sum(order_report_lines.mapped('product_qty')), 2)
        self.assertEqual(sum(order_report_lines.mapped('nbr_lines')), 2)

        order_report_lines_count_product1 = self.env['report.pos.order'].sudo().search_count([('product_id', '=', product1.id)])
        order_report_lines_count_product2 = self.env['report.pos.order'].sudo().search_count([('product_id', '=', product2.id)])

        self.assertEqual(order_report_lines_count_product1, 2)
        self.assertEqual(order_report_lines_count_product2, 2)

    def test_report_session_3(self):
        self.product1 = self.create_product('Product A', self.categ_basic, 100)
        self.config.open_ui()
        session_id = self.config.current_session_id.id
        order_info = {'company_id': self.env.company.id,
                'session_id': session_id,
                'partner_id': self.partner_a.id,
                'lines': [(0, 0, {
                    'name': "OL/0001",
                    'product_id': self.product1.id,
                    'price_unit': 0,
                    'discount': 0,
                    'qty': 14.9,
                    'tax_ids': [],
                    'price_subtotal': 0,
                    'price_subtotal_incl': 0,
                })],
                'pricelist_id': self.config.pricelist_id.id,
                'amount_paid': 0.0,
                'amount_total': 0.0,
                'amount_tax': 0.0,
                'amount_return': 0.0,
                'to_invoice': False,
                }
        order = self.env['pos.order'].create(order_info)
        self.make_payment(order, self.bank_pm1, 0)
        order_info['lines'][0][2]['qty'] =  59.7
        order = self.env['pos.order'].create(order_info)
        self.make_payment(order, self.bank_pm1, 0)
        self.config.current_session_id.close_session_from_ui()
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details()
        self.assertEqual(report['products'][0]['products'][0]['quantity'], 74.6, "Quantity of product should be 74.6, as we want the sum of the quantity of the two orders")

    def test_report_bank_expected_different_than_counted(self):
        """
        Test that in the pos session report, the difference between the expected and counted bank payment is correct.
        Test both with a default outstanding account on the payment and without.
        """
        self.tax1 = self.env['account.tax'].create({
            'name': 'Tax 1',
            'amount': 10,
            'price_include_override': 'tax_included',
        })
        self.product1 = self.create_product('Product A', self.categ_basic, 100, self.tax1.id)

        self.bank_pm1.outstanding_account_id = self.outstanding_bank.id
        self.config.open_ui()

        session1_id = self.config.current_session_id.id
        order1 = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': session1_id,
            'partner_id': self.partner_a.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.product1.id,
                'price_unit': 100,
                'discount': 0,
                'qty': 1,
                'tax_ids': [[6, False, [self.tax1.id]]],
                'price_subtotal': 100,
                'price_subtotal_incl': 100,
            })],
            'pricelist_id': self.config.pricelist_id.id,
            'amount_paid': 100.0,
            'amount_total': 100.0,
            'amount_tax': 10.0,
            'amount_return': 0.0,
            'to_invoice': False,
        })

        self.make_payment(order1, self.bank_pm1, 100)

        self.config.current_session_id.close_session_from_ui(
            payment_method_closing={self.bank_pm1.id: 80})
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=[session1_id])
        self.assertEqual(report['payments'][1]['money_difference'], -20)

        self.bank_pm1.outstanding_account_id = False
        self.config.open_ui()

        session2_id = self.config.current_session_id.id
        order2 = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': session2_id,
            'partner_id': self.partner_a.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.product1.id,
                'price_unit': 100,
                'discount': 0,
                'qty': 1,
                'tax_ids': [[6, False, [self.tax1.id]]],
                'price_subtotal': 100,
                'price_subtotal_incl': 100,
            })],
            'pricelist_id': self.config.pricelist_id.id,
            'amount_paid': 100.0,
            'amount_total': 100.0,
            'amount_tax': 10.0,
            'amount_return': 0.0,
            'to_invoice': False,
        })

        self.make_payment(order2, self.bank_pm1, 100)

        self.config.current_session_id.close_session_from_ui(
            payment_method_closing={self.bank_pm1.id: 80})
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=[session2_id])
        self.assertEqual(report['payments'][1]['money_difference'], -20)

    def test_report_session_4(self):
        self.tax1 = self.env['account.tax'].create({
            'name': 'Tax 1',
            'amount': 10,
            'price_include': True,
        })

        self.tax2 = self.env['account.tax'].create({
            'name': 'Tax 2',
            'amount': 15,
            'price_include': True,
        })
        self.product1 = self.create_product('Product A', self.categ_basic, 125, self.tax1.id)

        self.config.open_ui()
        session_id = self.config.current_session_id.id
        order_info = {
            'company_id': self.env.company.id,
            'session_id': session_id,
            'partner_id': self.partner_a.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.product1.id,
                'price_unit': 125,
                'discount': 0,
                'qty': 1,
                'tax_ids': [[6, False, [self.tax1.id, self.tax2.id]]],
                'price_subtotal': 100,
                'price_subtotal_incl': 125,
            })],
            'pricelist_id': self.config.pricelist_id.id,
            'amount_paid': 125.0,
            'amount_total': 156.25,
            'amount_tax': 25.0,
            'amount_return': 0.0,
            'to_invoice': False,
        }
        order = self.env['pos.order'].create(order_info)
        self.make_payment(order, self.bank_pm1, 156.25)
        self.config.current_session_id.close_session_from_ui()
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details()
        self.assertEqual(report["taxes_info"]["base_amount"], 100, "Base amount should be equal to 100")

    def test_report_session_category_qty_round(self):
        self.config.open_ui()
        session_id_1 = self.config.current_session_id.id
        quantities = [12.45, 88.21, 45.09, 7.33, 56.12, 92.84, 31.56, 19.47, 64.91, 5.02, 77.38, 41.65, 23.19, 99.72, 10.88]
        products = [self.create_product(f'Product {i}', self.categ_basic, 100) for i in range(len(quantities))]
        total = sum(quantities)
        order_info = [{
            'company_id': self.env.company.id,
            'session_id': session_id_1,
            'partner_id': self.partner_a.id,
            'lines': [(0, 0, {
                'name': f"OL/{str(i).zfill(4)}",
                'product_id': product.id,
                'price_unit': 1,
                'discount': 0,
                'qty': qty,
                'tax_ids': [],
                'price_subtotal': qty,
                'price_subtotal_incl': qty,
                }) for i, (product, qty) in enumerate(zip(products, quantities), 1)],
            'pricelist_id': self.config.pricelist_id.id,
            'amount_paid': total,
            'amount_total': total,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': False,
        } for _ in range(5)]

        for order_data in order_info:
            order = self.env['pos.order'].create(order_data)
            self.make_payment(order, self.bank_pm1, order.amount_total)

        session = self.config.current_session_id
        session.close_session_from_ui()
        self.assertEqual(session.state, 'closed', "Session should be closed")
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details()
        self.assertAlmostEqual(report['products'][0]['qty'], 675.82 * 5)  # The test create 5 orders
        self.assertAlmostEqual(report['products'][0]['total'], 675.82 * 5)  # The test create 5 orders

    def test_session_report_with_fp_and_discount(self):
        fiscal_position = self.env['account.fiscal.position'].create({
            'name': 'Fiscal Position 10% to 20%',
        })
        self.tax1 = self.env['account.tax'].create({
            'name': 'Tax 1 - 10%',
            'type_tax_use': 'sale',
            'amount_type': 'percent',
            'amount': 10,
        })
        self.tax2 = self.env['account.tax'].create({
            'name': 'Tax 2 - 20%',
            'type_tax_use': 'sale',
            'amount_type': 'percent',
            'amount': 20,
            'fiscal_position_ids': [Command.link(fiscal_position.id)],
            'original_tax_ids': [Command.link(self.tax1.id)],
        })
        self.product1 = self.create_product('Vanela Gathiya', self.categ_basic, 100, self.tax1.id)
        self.config.open_ui()
        session_id = self.config.current_session_id
        order_info = {
            'company_id': self.env.company.id,
            'session_id': session_id.id,
            'fiscal_position_id': fiscal_position.id,
            'partner_id': self.partner_a.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.product1.id,
                'price_unit': 100,
                'discount': 10,
                'qty': 1,
                'tax_ids': [[6, False, [self.tax1.id]]],
                'price_subtotal': 90,
                'price_subtotal_incl': 108,
            })],
            'amount_paid': 108.0,
            'amount_total': 108.0,
            'amount_tax': 18.0,
            'amount_return': 0.0,
            'to_invoice': False,
        }
        order = self.env['pos.order'].create(order_info)
        self.assertEqual(order.lines[0].tax_ids_after_fiscal_position.id, self.tax2.id)
        self.make_payment(order, self.bank_pm1, 108.0)
        session_id.close_session_from_ui()
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details()
        self.assertEqual(report["discount_amount"], 12.0, "Discount amount should be equal to 12.0")
        self.assertEqual(report["taxes_info"]["base_amount"], 90.0, "Base amount should be equal to 90.0")

    def test_session_report_discount_with_refund(self):
        """A refunded discount must be subtracted, not added, in the report."""
        product = self.create_product('Discounted Book', self.categ_basic, 100)
        self.config.open_ui()
        session = self.config.current_session_id

        # Sell 2 units at 10% discount: subtotal 200 -> 180, discount 20.
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': session.id,
            'partner_id': self.partner_a.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': product.id,
                'price_unit': 100,
                'discount': 10,
                'qty': 2,
                'tax_ids': [],
                'price_subtotal': 180,
                'price_subtotal_incl': 180,
            })],
            'amount_paid': 180.0,
            'amount_total': 180.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': False,
        })
        self.make_payment(order, self.bank_pm1, 180.0)

        # Fully refund the order: refund line has negative qty, positive subtotal.
        order.refund()
        refund = session.order_ids.filtered(lambda o: o.state == 'draft')
        self.assertEqual(refund.lines[0].discount, 10)
        self.assertEqual(refund.lines[0].qty, -2)
        self.assertEqual(refund.lines[0].price_subtotal_incl, 180)
        self.make_payment(refund, self.bank_pm1, -180.0)

        session.close_session_from_ui()
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details()

        # Sale discount is 200 - 180 = 20; the refund must cancel it out.
        self.assertEqual(
            report["discount_amount"], 0.0,
            "A fully refunded discounted line must net its discount to zero",
        )

    def test_session_report_refund_amounts_sign(self):
        """Refund amounts must all have the same sign, positive in the refund sections."""
        tax = self.env['account.tax'].create({'name': 'Tax 25', 'amount': 25})
        taxed_product = self.create_product('Taxed Product', self.categ_basic, 100, tax_ids=tax.ids)
        untaxed_product = self.create_product('Untaxed Product', self.categ_basic, 50)
        self.config.open_ui()
        session = self.config.current_session_id

        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': session.id,
            'partner_id': self.partner_a.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': taxed_product.id,
                'price_unit': 100,
                'qty': 1,
                'tax_ids': [(6, 0, tax.ids)],
                'price_subtotal': 100,
                'price_subtotal_incl': 125,
            }), (0, 0, {
                'name': "OL/0002",
                'product_id': untaxed_product.id,
                'price_unit': 50,
                'qty': 1,
                'tax_ids': [],
                'price_subtotal': 50,
                'price_subtotal_incl': 50,
            })],
            'amount_paid': 175.0,
            'amount_total': 175.0,
            'amount_tax': 25.0,
            'amount_return': 0.0,
            'to_invoice': False,
        })
        self.make_payment(order, self.bank_pm1, 175.0)

        order.refund()
        refund = session.order_ids.filtered(lambda o: o.state == 'draft')
        self.make_payment(refund, self.bank_pm1, -175.0)

        session.close_session_from_ui()
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=session.ids)

        def get_amounts(products):
            return {
                product['product_name']: (product['base_amount'], product['total_paid'])
                for category in products
                for product in category['products']
            }
        # `total_paid` depends on the localization (tax included in l10n_be_pos_blackbox)
        sold_amounts = get_amounts(report['products'])
        self.assertEqual({name: amounts[0] for name, amounts in sold_amounts.items()}, {'Taxed Product': 100.0, 'Untaxed Product': 50.0})
        self.assertEqual(get_amounts(report['refund_products']), sold_amounts)
        self.assertEqual(report['refund_info']['total'], 150.0)

    def test_report_header_reflects_actual_order_sessions(self):
        """A date-range report whose orders span multiple sessions (e.g. one
        closed and one still open) must show state='multiple' rather than
        displaying the closed session's name as if it were a single-session Z
        report.
        """
        product = self.create_product('Test Product', self.categ_basic, 100)
        order_vals = {
            'company_id': self.env.company.id,
            'pricelist_id': self.config.pricelist_id.id,
            'partner_id': self.partner_a.id,
            'lines': [(0, 0, {
                'name': 'OL/0001',
                'product_id': product.id,
                'price_unit': 100,
                'discount': 0,
                'qty': 1,
                'tax_ids': [],
                'price_subtotal': 100,
                'price_subtotal_incl': 100,
            })],
            'amount_paid': 100.0,
            'amount_total': 100.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': False,
        }

        # Session 1: open, create an order, close.
        self.config.open_ui()
        session1 = self.config.current_session_id
        order1 = self.env['pos.order'].create({**order_vals, 'session_id': session1.id})
        self.make_payment(order1, self.bank_pm1, 100)
        session1.close_session_from_ui()

        # Session 2: open, create an order, intentionally leave open.
        self.config.open_ui()
        session2 = self.config.current_session_id
        session2.set_opening_control(0, None)
        order2 = self.env['pos.order'].create({**order_vals, 'session_id': session2.id})
        self.make_payment(order2, self.bank_pm1, 100)

        # Run the report via date range (config_ids only, no session_ids).
        # Both sessions' orders fall in the default date range (today).
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(
            config_ids=self.config.ids,
        )

        self.assertEqual(report['state'], 'multiple',
            "Header state must be 'multiple' when orders span more than one session")
        self.assertFalse(report['session_name'],
            "session_name must be False when orders come from multiple sessions")
        self.assertEqual(report['nbr_orders'], 2,
            "Both sessions' orders should be included in the report body")

        session2.close_session_from_ui()
        report2 = self.env['report.point_of_sale.report_saledetails'].get_sale_details(
            config_ids=self.config.ids,
        )
        self.assertEqual(report2['state'], 'multiple',
            "Two closed sessions in range must still produce state='multiple'")
        self.assertEqual(report2['nbr_orders'], 2)

        # Query a window strictly inside session2 (date range, no session_ids)
        # that contains one of session2's orders. The header must show that
        # window, not session2's start_at/stop_at.
        date_start = session2.start_at + timedelta(minutes=1)
        date_stop = date_start + timedelta(hours=1)
        order2.date_order = date_start + timedelta(minutes=10)
        report3 = self.env['report.point_of_sale.report_saledetails'].get_sale_details(
            date_start=date_start, date_stop=date_stop, config_ids=self.config.ids,
        )
        self.assertEqual(report3['nbr_orders'], 1)
        self.assertEqual(report3['state'], 'multiple')
        self.assertEqual(report3['date_start'], date_start)
        self.assertEqual(report3['date_stop'], date_stop)

    def test_report_sale_details_total_with_cash_rounding(self):
        """Test that the sale details report shows the cash rounding amount."""
        rounding_method = self.env['account.cash.rounding'].create({
            'name': 'Rounding 0.05',
            'rounding': 0.05,
            'profit_account_id': self.company_data['default_account_revenue'].id,
            'loss_account_id': self.company_data['default_account_expense'].id,
        })
        self.config.write({
            'cash_rounding': True,
            'rounding_method': rounding_method.id,
        })
        product = self.create_product('Product Rounding', self.categ_basic, 10.42)

        self.config.open_ui()

        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': self.config.current_session_id.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': product.id,
                'price_unit': 10.42,
                'qty': 1,
                'tax_ids': [],
                'price_subtotal': 10.42,
                'price_subtotal_incl': 10.42,
            })],
            'pricelist_id': self.config.pricelist_id.id,
            'amount_paid': 10.40,
            'amount_total': 10.42,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': False,
        })

        self.make_payment(order, self.cash_pm1, 10.40)
        session = self.config.current_session_id
        session.close_session_from_ui()

        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=[session.id])
        self.assertAlmostEqual(
            report['cash_rounding_total'], 10.40 - 10.42, places=2,
            msg="Cash rounding total should equal sum of (amount_paid - amount_total) across orders"
        )

    def test_report_bank_difference_per_payment_method(self):
        """Each bank payment method must only show its own closing difference."""
        product = self.create_product('Product A', self.categ_basic, 100)

        def create_paid_order(session, payments):
            order = self.env['pos.order'].create({
                'company_id': self.env.company.id,
                'session_id': session.id,
                'partner_id': self.partner_a.id,
                'lines': [Command.create({
                    'name': "OL/0001",
                    'product_id': product.id,
                    'price_unit': 100,
                    'qty': 1,
                    'tax_ids': [],
                    'price_subtotal': 100,
                    'price_subtotal_incl': 100,
                })],
                'pricelist_id': self.config.pricelist_id.id,
                'amount_paid': 100.0,
                'amount_total': 100.0,
                'amount_tax': 0.0,
                'amount_return': 0.0,
                'to_invoice': False,
            })
            for pm, amount in payments:
                self.make_payment(order, pm, amount)

        def get_differences(session):
            report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=[session.id])
            return {
                p['id']: p.get('money_difference', 0)
                for p in report['payments']
                if p.get('id') in (self.bank_pm1.id, self.bank_split_pm1.id)
            }

        # Both bank payment methods have a closing difference
        self.config.open_ui()
        session = self.config.current_session_id
        create_paid_order(session, [(self.bank_pm1, 60), (self.bank_split_pm1, 40)])
        session.close_session_from_ui(payment_method_closing={self.bank_pm1.id: 40, self.bank_split_pm1.id: 30})
        self.assertEqual(len(session.correction_move_ids), 2)
        self.assertEqual(get_differences(session), {self.bank_pm1.id: -20, self.bank_split_pm1.id: -10})

        # Only one bank payment method has a closing difference
        self.config.open_ui()
        session = self.config.current_session_id
        create_paid_order(session, [(self.bank_pm1, 60), (self.bank_split_pm1, 40)])
        session.close_session_from_ui(payment_method_closing={self.bank_pm1.id: 40, self.bank_split_pm1.id: 40})
        self.assertEqual(len(session.correction_move_ids), 1)
        self.assertEqual(get_differences(session), {self.bank_pm1.id: -20, self.bank_split_pm1.id: 0})

        # The session is closed in another language than the report
        self.env['res.lang']._activate_lang('fr_FR')
        self.bank_pm1.update_field_translations('name', {'fr_FR': 'Banque'})
        self.bank_split_pm1.update_field_translations('name', {'fr_FR': 'Banque fractionnée'})
        self.config.open_ui()
        session = self.config.current_session_id
        create_paid_order(session, [(self.bank_pm1, 60), (self.bank_split_pm1, 40)])
        session.with_context(lang='fr_FR').close_session_from_ui(
            payment_method_closing={self.bank_pm1.id: 40, self.bank_split_pm1.id: 30})
        self.assertEqual(set(session.correction_move_ids.line_ids.mapped('name')), {'Banque', 'Banque fractionnée'})
        self.assertEqual(get_differences(session), {self.bank_pm1.id: -20, self.bank_split_pm1.id: -10})

    def test_report_cash_in_out_expected_balance(self):
        """Cash in and cash out movements must be included in expected cash balance."""
        product = self.create_product('Product A', self.categ_basic, 260)
        self.config.open_ui()
        session = self.config.current_session_id
        session.set_opening_control(0, None)

        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': session.id,
            'partner_id': self.partner_a.id,
            'lines': [Command.create({
                'name': "OL/0001",
                'product_id': product.id,
                'price_unit': 260,
                'discount': 0,
                'qty': 1,
                'tax_ids': [],
                'price_subtotal': 260,
                'price_subtotal_incl': 260,
            })],
            'pricelist_id': self.config.pricelist_id.id,
            'amount_paid': 260.0,
            'amount_total': 260.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': False,
        })
        self.make_payment(order, self.cash_pm1, 260.0)

        session.try_cash_in_out('in', 500.0, 'deposit', self.env.user.partner_id.id)
        session.try_cash_in_out('out', 700.0, 'withdraw', self.env.user.partner_id.id)

        session.close_session_from_ui(payment_method_closing={self.cash_pm1.id: 60.0})

        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=[session.id])
        cash_payment = next(p for p in report['payments'] if p.get('cash'))
        self.assertEqual(cash_payment['money_difference'], 0.0)

    def test_report_cash_in_out_expected_balance_without_cash_payment(self):
        """Cash in and cash out must be included in expected cash balance when no order is paid in cash."""
        product = self.create_product('Product A', self.categ_basic, 260)
        self.config.open_ui()
        session = self.config.current_session_id
        session.set_opening_control(0, None)
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': session.id,
            'partner_id': self.partner_a.id,
            'lines': [Command.create({
                'name': "OL/0001",
                'product_id': product.id,
                'price_unit': 260,
                'discount': 0,
                'qty': 1,
                'tax_ids': [],
                'price_subtotal': 260,
                'price_subtotal_incl': 260,
            })],
            'pricelist_id': self.config.pricelist_id.id,
            'amount_paid': 260.0,
            'amount_total': 260.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'to_invoice': False,
        })
        self.make_payment(order, self.bank_pm1, 260.0)
        session.try_cash_in_out('in', 500.0, 'deposit', self.env.user.partner_id.id)
        session.try_cash_in_out('out', 200.0, 'withdraw', self.env.user.partner_id.id)
        session.close_session_from_ui(payment_method_closing={self.cash_pm1.id: 300.0, self.bank_pm1.id: 260.0})
        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=[session.id])
        cash_payment = next(p for p in report['payments'] if p['name'] == f'Cash {session.name}')
        self.assertEqual(cash_payment['final_count'], 300.0)
        self.assertEqual(cash_payment['money_difference'], 0.0)

    def test_report_expected_cash_with_cash_moves(self):
        product = self.create_product('Product A', self.categ_basic, 100)
        session = self.open_new_session(30)
        self._create_orders([{'pos_order_lines_ui_args': [(product, 1)]}])
        session.try_cash_in_out('in', 50, 'Float', False)
        session.close_session_from_ui({self.cash_pm1.id: 250})

        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=[session.id])
        cash = next(p for p in report['payments'] if p.get('id') == self.cash_pm1.id)
        self.assertEqual((cash['final_count'], cash['money_difference']), (180, 70))

# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
import odoo
from datetime import timedelta

from odoo.addons.point_of_sale.tests.common import TestPoSCommon

@odoo.tests.tagged('post_install', '-at_install')
class TestReportPoSOrder(TestPoSCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.basic_config

    def test_report_pos_order_0(self):
        """Test the margin and price_total of a PoS Order with no taxes."""
        product1 = self.create_product('Product 1', self.categ_basic, 150)
        self.categ_all = self.env['pos.category'].search([])
        product1.write({'pos_categ_ids': [odoo.Command.set(self.categ_all.ids)]})

        self.open_new_session()
        session = self.pos_session
        self.env['pos.order'].create({
            'session_id': session.id,
            'lines': [
                (0, 0, {
                    'name': "OL/0001",
                    'product_id': product1.id,
                    'price_unit': 150,
                    'discount': 0,
                    'qty': 1.0,
                    'price_subtotal': 150,
                    'price_subtotal_incl': 150,
                })
            ],
            'amount_total': 150.0,
            'amount_tax': 0.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })
        # PoS Orders have negative IDs to avoid conflict, so reports[0] will correspond to the newest order
        reports = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)], order='id')

        self.assertEqual(len(reports.ids), 1)
        self.assertEqual(reports[0].margin, 150)
        self.assertEqual(reports[0].price_total, 150)

    def test_report_pos_order_1(self):
        """Test the margin and price_total of a PoS Order with taxes."""

        product1 = self.create_product('Product 1', self.categ_basic, 150, self.taxes['tax10'].id)

        self.open_new_session()
        session = self.pos_session

        self.env['pos.order'].create({
            'session_id': session.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': product1.id,
                'price_unit': 150,
                'discount': 0,
                'qty': 1.0,
                'price_subtotal': 150,
                'price_subtotal_incl': 165,
            }),],
            'amount_total': 165.0,
            'amount_tax': 15.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })

        # PoS Orders have negative IDs to avoid conflict, so reports[0] will correspond to the newest order
        reports = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)], order='id')

        self.assertEqual(reports[0].margin, 150)
        self.assertEqual(reports[0].price_total, 165)

    def test_report_pos_order_2(self):
        """Test the margin and price_total of a PoS Order with discount and no taxes"""

        product1 = self.create_product('Product 1', self.categ_basic, 150)

        self.open_new_session()
        session = self.pos_session

        self.env['pos.order'].create({
            'session_id': session.id,
            'lines': [
                (0, 0, {
                    'name': "OL/0001",
                    'product_id': product1.id,
                    'price_unit': 150,
                    'discount': 10,
                    'qty': 1.0,
                    'price_subtotal': 135,
                    'price_subtotal_incl': 135,
                })
            ],
            'amount_total': 135.0,
            'amount_tax': 0.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })

        # PoS Orders have negative IDs to avoid conflict, so reports[0] will correspond to the newest order
        reports = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)], order='id')

        self.assertEqual(reports[0].margin, 135)
        self.assertEqual(reports[0].price_total, 135)

    def test_report_pos_order_margin_other_currency(self):
        """Test that the currency_rate set on the order is correctly taken into account when generating the report"""

        product1 = self.create_product('Product 1', self.categ_basic, 150)
        self.open_new_session()
        session = self.pos_session

        self.env['pos.order'].create({
         'session_id': session.id,
            'lines': [
                (0, 0, {
                    'name': "OL/0001",
                    'product_id': product1.id,
                    'price_unit': 300,
                    'discount': 0,
                    'qty': 1.0,
                    'price_subtotal': 300,
                    'price_subtotal_incl': 300,
                })
            ],
            'amount_total': 300.0,
            'amount_tax': 0.0,
            'amount_paid': 300.0,
            'amount_return': 0.0,
            'currency_rate': 2
        })

        reports = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)], order='id')

        self.assertEqual(reports[0].margin, 150)
        self.assertEqual(reports[0].price_subtotal_excl, 150)
        self.assertEqual(reports[0].price_total, 150)

    def test_report_pos_order_multiple_payment_methods(self):
        """An order split over several payment methods is reported once per method."""

        product1 = self.create_product('Product 1', self.categ_basic, 180)
        self.open_new_session()

        self.env['pos.order'].sync_from_ui([self.create_ui_order_data(
            [(product1, 2)],
            payments=[(self.cash_pm1, 100), (self.bank_pm1, 260)],
        )])

        report = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)])

        self.assertEqual(len(report), 2, "one row per payment method used by the order")
        self.assertEqual(report.mapped('payment_method_id'), self.cash_pm1 | self.bank_pm1)

        # the split does not change what the order as a whole weighs in the report
        self.assertAlmostEqual(sum(report.mapped('price_total')), 360)
        self.assertEqual(sum(report.mapped('product_qty')), 2, "the 2 units are counted once, not once per method")
        self.assertEqual(sum(report.mapped('nbr_lines')), 1)

        cash_row = report.filtered(lambda r: r.payment_method_id == self.cash_pm1)
        bank_row = report.filtered(lambda r: r.payment_method_id == self.bank_pm1)
        # amounts are prorated: each method carries what it actually paid
        self.assertAlmostEqual(cash_row.price_total, 100)
        self.assertAlmostEqual(bank_row.price_total, 260)
        # the goods are not split: they are all reported on the method that paid the most
        self.assertEqual(bank_row.product_qty, 2)
        self.assertEqual(bank_row.nbr_lines, 1)
        self.assertEqual(cash_row.product_qty, 0)
        self.assertEqual(cash_row.nbr_lines, 0)
        # the average price is reported on the main method only, so the line is not weighed twice
        self.assertAlmostEqual(bank_row.average_price, 180)
        self.assertFalse(cash_row.average_price)

    def test_report_pos_order_change_is_netted_out(self):
        """The change given back is a negative cash payment: it nets out of the cash share."""

        product1 = self.create_product('Product 2', self.categ_basic, 100)
        self.open_new_session()

        self.env['pos.order'].sync_from_ui([self.create_ui_order_data(
            [(product1, 1)],
            payments=[(self.cash_pm1, 150), (self.cash_pm1, -50)],
        )])

        report = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)])

        self.assertEqual(len(report), 1, "the two cash payments are merged into a single row")
        self.assertEqual(report.payment_method_id, self.cash_pm1)
        self.assertAlmostEqual(report.price_total, 100)
        self.assertAlmostEqual(report.product_qty, 1)

    def test_report_pos_order_refund_multiple_payment_methods(self):
        """On a refund, the goods go to the method that refunded the most, not the least."""

        product1 = self.create_product('Product 3', self.categ_basic, 180)
        self.open_new_session()

        self.env['pos.order'].sync_from_ui([self.create_ui_order_data(
            [(product1, -2)],
            payments=[(self.cash_pm1, -100), (self.bank_pm1, -260)],
        )])

        report = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)])

        self.assertEqual(len(report), 2)
        self.assertEqual(len(set(report.ids)), 2, "each row has its own id")
        self.assertAlmostEqual(sum(report.mapped('price_total')), -360)

        cash_row = report.filtered(lambda r: r.payment_method_id == self.cash_pm1)
        bank_row = report.filtered(lambda r: r.payment_method_id == self.bank_pm1)
        self.assertAlmostEqual(cash_row.price_total, -100)
        self.assertAlmostEqual(bank_row.price_total, -260)
        self.assertEqual(bank_row.product_qty, -2)
        self.assertEqual(bank_row.nbr_lines, 1)
        self.assertEqual(cash_row.product_qty, 0)
        self.assertEqual(cash_row.nbr_lines, 0)

    def test_report_pos_order_future_preset_order_config(self):
        """A future preset order detached from its session on closing keeps its point of sale in the report."""
        product1 = self.create_product('Product 1', self.categ_basic, 150)
        self.open_new_session()
        session = self.pos_session

        def create_order(preset_time):
            return self.env['pos.order'].create({
                'session_id': session.id,
                'lines': [(0, 0, {
                    'name': "OL/0001",
                    'product_id': product1.id,
                    'price_unit': 150,
                    'qty': 1.0,
                    'price_subtotal': 150,
                    'price_subtotal_incl': 150,
                })],
                'amount_total': 150.0,
                'amount_tax': 0.0,
                'amount_paid': 0.0,
                'amount_return': 0.0,
                'preset_time': preset_time,
            })

        future_order = create_order(odoo.fields.Datetime.now() + timedelta(days=2))
        cancelled_order = create_order(odoo.fields.Datetime.now() - timedelta(days=2))
        cancelled_order.with_context(active_ids=cancelled_order.ids).action_pos_order_cancel()

        session.close_session_from_ui()
        self.assertEqual(session.state, 'closed')
        self.assertFalse(future_order.session_id)

        reports = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)])
        self.assertRecordValues(reports.sorted(lambda r: r.order_id.id), [
            {'order_id': future_order.id, 'session_id': False, 'config_id': self.config.id},
            {'order_id': cancelled_order.id, 'session_id': session.id, 'config_id': self.config.id},
        ])

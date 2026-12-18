# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from lxml import html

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

    def _get_pdf_report_text(self, session):
        report_html = self.env['ir.actions.report']._render_qweb_html('point_of_sale.sale_details_report', session.ids)[0]
        return ' '.join(html.fromstring(report_html).text_content().split())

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

    def test_report_sale_details_presets(self):
        product = self.create_product('Water', self.categ_basic, 10)
        dine_in = self.env['pos.preset'].create({'name': 'Dine In'})
        self.env['pos.preset'].create({'name': 'Takeaway'})

        def create_order(session, preset, qty, paid=True):
            order = self.env['pos.order'].create({
                'company_id': self.env.company.id,
                'session_id': session.id,
                'partner_id': self.partner_a.id,
                'preset_id': preset.id,
                'lines': [Command.create({
                    'name': "OL/0001",
                    'product_id': product.id,
                    'price_unit': 10,
                    'qty': qty,
                    'tax_ids': [],
                    'price_subtotal': 10 * qty,
                    'price_subtotal_incl': 10 * qty,
                })],
                'amount_paid': 0.0,
                'amount_total': 10.0 * qty,
                'amount_tax': 0.0,
                'amount_return': 0.0,
                'to_invoice': False,
            })
            if paid:
                self.make_payment(order, self.bank_pm1, 10.0 * qty)
            return order

        def refund_order(session, order):
            order.refund()
            refund = session.order_ids.filtered(lambda o: o.state == 'draft')
            self.make_payment(refund, self.bank_pm1, refund.amount_total)

        def get_report(session):
            report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=session.ids)
            return {
                'presets': [(p['name'], p['order_count'], p['total']) for p in report['presets']],
                'refund': [(c['qty'], c['total_paid']) for c in report['refund_products']],
                'cancel': [(c['qty'], c['total_paid']) for c in report['cancelled_products']],
            }

        self.config.open_ui()
        session = self.config.current_session_id
        dine_in_order = create_order(session, dine_in, 2)
        create_order(session, self.env['pos.preset'], 3)
        self.assertEqual(get_report(session), {
            'presets': [('Dine In', 1, 20.0), ('No Preset', 1, 30.0)],
            'refund': [],
            'cancel': [],
        })
        report_text = self._get_pdf_report_text(session)
        self.assertIn('Dine In (1 orders)', report_text)
        self.assertIn('No Preset (1 orders)', report_text)
        self.assertNotIn('Takeaway', report_text)
        self.assertNotIn('Water', report_text, "Only the categories are shown, not the products")
        self.assertIn(self.bank_pm1.name, report_text)
        self.assertNotIn(f"{self.bank_pm1.name} {session.name}", report_text, "The session is only in the header")
        session.close_session_from_ui()

        self.config.open_ui()
        session = self.config.current_session_id
        refund_order(session, dine_in_order)
        cancelled_order = create_order(session, dine_in, 1, paid=False)
        cancelled_order.with_context(active_ids=cancelled_order.ids).action_pos_order_cancel()
        self.assertEqual(get_report(session), {
            'presets': [],
            'refund': [(2.0, 20.0)],
            'cancel': [(1.0, 10.0)],
        })
        self.assertNotIn('Presets', self._get_pdf_report_text(session))
        session.close_session_from_ui()

        self.config.open_ui()
        session = self.config.current_session_id
        refund_order(session, create_order(session, dine_in, 1))
        self.assertEqual(get_report(session), {
            'presets': [('Dine In', 1, 10.0)],
            'refund': [(1.0, 10.0)],
            'cancel': [],
        })

    def test_report_sale_details_untaxed_and_tax_amounts(self):
        tax_excluded = self.env['account.tax'].create({'name': 'Tax 10% excl', 'amount': 10})
        tax_included = self.env['account.tax'].create({
            'name': 'Tax 10% incl',
            'amount': 10,
            'price_include_override': 'tax_included',
        })
        tax_group = self.env['account.tax'].create({
            'name': 'Tax group 6% + 15%',
            'amount_type': 'group',
            'children_tax_ids': [Command.create({'name': 'Tax 6%', 'amount': 6}), Command.create({'name': 'Tax 15%', 'amount': 15})],
        })
        product_excluded = self.create_product('Tax excluded', self.categ_basic, 100, tax_ids=tax_excluded.ids)
        product_included = self.create_product('Tax included', self.categ_basic, 110, tax_ids=tax_included.ids)
        product_group = self.create_product('Tax group', self.categ_basic, 100, tax_ids=tax_group.ids)
        product_untaxed = self.create_product('Untaxed', self.categ_basic, 50)
        self.config.open_ui()
        session = self.config.current_session_id

        def create_order(lines, paid=True):
            order = self.env['pos.order'].create({
                'company_id': self.env.company.id,
                'session_id': session.id,
                'partner_id': self.partner_a.id,
                'lines': [Command.create({
                    'name': product.name,
                    'product_id': product.id,
                    'price_unit': product.lst_price,
                    'qty': qty,
                    'tax_ids': [Command.set(product.taxes_id.ids)],
                    'price_subtotal': 0.0,
                    'price_subtotal_incl': 0.0,
                }) for product, qty in lines],
                'amount_paid': 0.0,
                'amount_total': 0.0,
                'amount_tax': 0.0,
                'amount_return': 0.0,
                'to_invoice': False,
            })
            order.lines._onchange_amount_line_all()
            order._compute_prices()
            if paid:
                self.make_payment(order, self.bank_pm1, order.amount_total)
            return order

        create_order([(product_excluded, 1), (product_included, 1), (product_group, 1), (product_untaxed, 1)])
        refunded_order = create_order([(product_excluded, 2), (product_group, 2)])
        refunded_order.refund()
        refund = session.order_ids.filtered(lambda o: o.state == 'draft')
        for line in refund.lines:
            line.qty = -1
        refund.lines._onchange_amount_line_all()
        refund._compute_prices()
        self.make_payment(refund, self.bank_pm1, refund.amount_total)
        cancelled_order = create_order([(product_group, 3)], paid=False)
        cancelled_order.with_context(active_ids=cancelled_order.ids).action_pos_order_cancel()

        report = self.env['report.point_of_sale.report_saledetails'].get_sale_details(session_ids=session.ids)
        self.assertEqual(report['amount_untaxed'], 550.0)
        self.assertEqual(report['amount_tax'], 72.0)
        self.assertEqual(report['currency']['total_paid'], 622.0)
        self.assertEqual(report['total_paid'], 622.0)
        self.assertEqual(
            {tax['name']: (tax['base_amount'], tax['tax_amount']) for tax in report['net_taxes']},
            {
                'Tax 10% excl': (200.0, 20.0),
                'Tax 10% incl': (100.0, 10.0),
                'Tax 6%': (200.0, 12.0),
                'Tax 15%': (200.0, 30.0),
                'No Taxes': (50.0, 0.0),
            },
        )
        self.assertEqual(report['net_taxes'][-1]['name'], 'No Taxes')
        report_text = self._get_pdf_report_text(session)
        self.assertIn('Untaxed amount', report_text)
        self.assertIn('Total paid', report_text)
        self.assertIn('Tax 6%', report_text)
        self.assertIn('Tax 15%', report_text)
        self.assertNotIn(tax_group.name, report_text, "The taxes of a group are reported separately")

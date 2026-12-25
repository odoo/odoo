# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import Command, fields
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@tagged('post_install', '-at_install', 'post_install_l10n')
class TestPosWithholding(TestPoSCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('ph')
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.basic_config
        ChartTemplate = cls.env['account.chart.template']
        cls.withholding_tax = ChartTemplate.ref('l10n_ph_tax_sale_0_5_wc830')
        cls.product = cls.create_product('Product', cls.categ_basic, 1000.0, tax_ids=cls.withholding_tax.ids)
        cls.other_product = cls.create_product('Other product', cls.categ_basic, 1000.0)
        cls.customer.vat = '789-456-123-000'
        cls.cashier = cls.env['res.users'].create({
            'name': 'Cashier',
            'login': 'cashier',
            'group_ids': [Command.set(cls.env.ref('point_of_sale.group_pos_user').ids)],
        })

    def _close_session(self, orders):
        self.open_new_session()
        self._create_orders(orders)
        cash = sum(self.pos_session.order_ids.payment_ids.filtered(lambda p: p.payment_method_id == self.cash_pm1).mapped('amount'))
        self.pos_session.close_session_from_ui({self.cash_pm1.id: cash})
        self.assertEqual(self.pos_session.state, 'closed')

    def _get_withheld_rows(self):
        """ Return the TIN, base amount and withheld amount of each payor, from the entries of the payments. """
        lines = self.env['account.move.line'].search([
            ('company_id', '=', self.env.company.id),
            ('parent_state', '=', 'posted'),
            ('move_id.origin_payment_id', '!=', False),
        ])
        rows = []
        for vat, vat_lines in lines.grouped(lambda line: (line.partner_id.vat or '').replace('-', '')[:9]).items():
            base = -sum(vat_lines.filtered('tax_ids.is_withholding_tax').mapped('balance'))
            withheld = sum(vat_lines.filtered('tax_line_id.is_withholding_tax').mapped('balance'))
            if not self.env.company.currency_id.is_zero(withheld):
                rows.append((vat, base, withheld))
        return rows

    def _get_sawt_rows(self, report):
        today = fields.Date.today()
        options = report.with_context(allowed_company_ids=self.env.company.ids).get_options({
            'date': {'mode': 'range', 'filter': 'custom', 'date_from': today.replace(month=1, day=1), 'date_to': today.replace(month=12, day=31)},
        })
        options.update({'alpha_type': 'SAWT', 'form_type_code': '1702Q', 'periodicity': 'quarterly', 'filename_date_format': '%m%Y'})
        self.env.flush_all()
        content = self.env[report.custom_handler_model_name].export_report_to_dat(options)['file_content']
        return [(row[3], float(row[-2]), float(row[-1])) for row in (line.split(',') for line in content.split('\n')) if row[0] == 'DSAWT']

    def _assert_withheld_per_payor(self, expected_rows):
        self.assertCountEqual(self._get_withheld_rows(), expected_rows)
        # The SAWT is an enterprise report.
        if report := self.env.ref('l10n_ph_reports.sawt_report', raise_if_not_found=False):
            self.assertCountEqual(self._get_sawt_rows(report), expected_rows)

    def test_withholding_on_session_receipt_and_invoice(self):
        """ Each bank payment withholds the share of the withholding of the session closing receipt
        or of the invoice it pays, the share paid in cash staying due. The cashier doing so may have
        no access to accounting. """
        self.open_new_session()
        self.env['pos.order'].with_user(self.cashier).sync_from_ui([
            self.create_ui_order_data([(self.product, 1)], payments=[(self.bank_pm1, 1000.0)], customer=self.customer, is_invoiced=True),
            self.create_ui_order_data([(self.product, 1)], payments=[(self.bank_pm1, 1000.0)]),
            self.create_ui_order_data([(self.product, 1)], payments=[(self.cash_pm1, 400.0), (self.bank_pm1, 600.0)]),
        ])
        self.pos_session.with_user(self.cashier).close_session_from_ui({self.cash_pm1.id: 400.0})

        invoice = self.pos_session.order_ids.account_move
        receipt = self.pos_session.sale_move_ids
        self.assertRecordValues(invoice | receipt, [
            {'amount_residual': 0.0, 'withholding_total_amount_currency': 5.0, 'withholding_residual_amount_currency': 0.0},
            {'amount_residual': 0.0, 'withholding_total_amount_currency': 10.0, 'withholding_residual_amount_currency': 2.0},
        ])
        self.assertRecordValues(invoice.matched_payment_ids | receipt.matched_payment_ids, [
            {'partner_id': self.customer.id, 'withhold': 'withhold_pay', 'amount': 1000.0, 'withholding_amount': 5.0, 'withholding_net_amount': 995.0},
            {'partner_id': self.config.default_partner_id.id, 'withhold': 'withhold_pay', 'amount': 1600.0, 'withholding_amount': 8.0, 'withholding_net_amount': 1592.0},
        ])
        withholding_account = self.withholding_tax.invoice_repartition_line_ids.filtered(lambda rep: rep.repartition_type == 'tax').account_id
        self.assertRecordValues(receipt.matched_payment_ids.move_id.line_ids.sorted('balance'), [
            {'account_id': self.config.default_partner_id.property_account_receivable_id.id, 'balance': -1600.0, 'tax_line_id': False},
            {'account_id': self.sales_account.id, 'balance': -1600.0, 'tax_line_id': False},
            {'account_id': withholding_account.id, 'balance': 8.0, 'tax_line_id': self.withholding_tax.id},
            {'account_id': self.bank_pm1.outstanding_account_id.id, 'balance': 1592.0, 'tax_line_id': False},
            {'account_id': self.sales_account.id, 'balance': 1600.0, 'tax_line_id': False},
        ])
        self.assertTrue(all(receipt.matched_payment_ids.move_id.line_ids.filtered(lambda line: line.tax_line_id or line.tax_ids).mapped('tax_tag_ids')))

    def test_withholding_split_between_bank_payment_methods(self):
        """ The example of the spec: a 935.00 product with 12% VAT and 10% WI516, paid 1047.20 by
        card. The withholding is computed on the untaxed amount, and the shares of the bank payments
        add up to the full withholding, whatever their rounding. """
        ChartTemplate = self.env['account.chart.template']
        taxes = ChartTemplate.ref('l10n_ph_tax_sale_12') | ChartTemplate.ref('l10n_ph_tax_sale_10_wi516')
        product = self.create_product('Product VAT', self.categ_basic, 935.0, tax_ids=taxes.ids)
        other_bank_pm = self.bank_pm1.copy({'name': 'Other Bank'})
        self.config.payment_method_ids += other_bank_pm
        self.open_new_session()
        self._create_orders([
            {'pos_order_lines_ui_args': [(product, 1)], 'payments': [(self.bank_pm1, 349.07), (other_bank_pm, 698.13)]},
        ])
        self.pos_session.close_session_from_ui()

        receipt = self.pos_session.sale_move_ids
        self.assertRecordValues(receipt, [{'amount_residual': 0.0, 'withholding_total_amount_currency': 93.5, 'withholding_residual_amount_currency': 0.0}])
        self.assertRecordValues(receipt.matched_payment_ids.sorted('amount'), [
            {'amount': 349.07, 'withholding_amount': 31.17},
            {'amount': 698.13, 'withholding_amount': 62.33},
        ])

    def test_withholding_only_on_the_orders_paid_by_bank(self):
        """ A payment only withholds the taxes of the orders it pays, whatever else is sold in the session. """
        for withholding_pm, other_pm, withheld in ((self.bank_pm1, self.cash_pm1, 5.0), (self.cash_pm1, self.bank_pm1, 0.0)):
            with self.subTest(withholding_pm=withholding_pm.name):
                self._close_session([
                    {'pos_order_lines_ui_args': [(self.product, 1)], 'payments': [(withholding_pm, 1000.0)]},
                    {'pos_order_lines_ui_args': [(self.other_product, 1)], 'payments': [(other_pm, 1000.0)]},
                ])
                receipt = self.pos_session.sale_move_ids
                self.assertRecordValues(receipt, [{
                    'amount_residual': 0.0,
                    'withholding_total_amount_currency': 5.0,
                    'withholding_deducted_amount_currency': withheld,
                }])

    def test_withholding_share_too_small(self):
        """ A share without base amount is left to the next payment. """
        product = self.create_product('Cheap product', self.categ_basic, 1.0, tax_ids=self.withholding_tax.ids)
        other_product = self.create_product('Expensive product', self.categ_basic, 999.0)
        other_bank_pm = self.bank_pm1.copy({'name': 'Other Bank'})
        self.config.payment_method_ids += other_bank_pm
        self._close_session([
            {'pos_order_lines_ui_args': [(product, 1), (other_product, 1)], 'payments': [(self.bank_pm1, 2.0), (other_bank_pm, 998.0)]},
        ])
        receipt = self.pos_session.sale_move_ids
        self.assertRecordValues(receipt, [{'amount_residual': 0.0, 'withholding_total_amount_currency': 0.01, 'withholding_residual_amount_currency': 0.0}])
        self.assertRecordValues(receipt.matched_payment_ids.withholding_line_ids, [{'base_amount': 1.0, 'amount': 0.01}])

    def test_withholding_discount_on_other_account(self):
        account = self.sales_account.copy({'code': '499998', 'name': 'Discounts'})
        discount = self.create_product('Discount', self.categ_basic, -100.0, tax_ids=self.withholding_tax.ids, sale_account=account)
        self._close_session([
            {'pos_order_lines_ui_args': [(self.product, 1), (discount, 1)], 'payments': [(self.bank_pm1, 900.0)]},
        ])
        receipt = self.pos_session.sale_move_ids
        self.assertRecordValues(receipt, [{'withholding_total_amount_currency': 4.5, 'withholding_residual_amount_currency': 0.0}])
        self.assertRecordValues(receipt.matched_payment_ids.withholding_line_ids, [
            {'account_id': self.sales_account.id, 'base_amount': 900.0, 'amount': 4.5},
        ])

    def test_withholding_change_given_in_cash(self):
        """ Paying by card more than due, the change being given in cash, withholds no more than due. """
        self.open_new_session()
        order_data = self.create_ui_order_data([(self.product, 1)], payments=[(self.bank_pm1, 1100.0), (self.cash_pm1, -100.0)])
        self.env['pos.order'].sync_from_ui([order_data])
        self.pos_session.close_session_from_ui({self.cash_pm1.id: -100.0})
        self.assertRecordValues(self.pos_session.sale_move_ids, [{'withholding_total_amount_currency': 5.0, 'withholding_deducted_amount_currency': 5.0}])

    def test_withholding_outstanding_account_of_the_journal(self):
        """ The outstanding account of the payment method is optional when its journal has one. """
        self.bank_pm1.outstanding_account_id = False
        outstanding_account = self.bank_pm1.journal_id.inbound_payment_method_line_ids.payment_account_id
        self.assertTrue(outstanding_account)
        self._close_session([{'pos_order_lines_ui_args': [(self.product, 1)], 'payments': [(self.bank_pm1, 1000.0)]}])
        self.assertRecordValues(self.pos_session.sale_move_ids.matched_payment_ids, [{'withholding_amount': 5.0, 'outstanding_account_id': outstanding_account.id}])

    def test_withholding_sawt_per_customer(self):
        """ The customer of an order is the payor on the SAWT, its order being invoiced or not. """
        order = {'pos_order_lines_ui_args': [(self.product, 1)], 'payments': [(self.bank_pm1, 1000.0)]}
        self._close_session([{**order, 'customer': self.customer, 'is_invoiced': True}, {**order, 'customer': self.customer}, order])
        self.assertRecordValues(self.pos_session.sale_move_ids, [{'amount_residual': 0.0, 'withholding_residual_amount_currency': 0.0}])
        self.assertRecordValues(self.pos_session.sale_move_ids.matched_payment_ids.sorted('id'), [
            {'partner_id': self.customer.id, 'amount': 1000.0, 'withholding_amount': 5.0},
            {'partner_id': self.config.default_partner_id.id, 'amount': 1000.0, 'withholding_amount': 5.0},
        ])
        self._assert_withheld_per_payor([('789456123', 2000.0, 10.0), ('', 1000.0, 5.0)])

    def _invoice_after_closing(self, set_customer_before):
        order_data = {'pos_order_lines_ui_args': [(self.product, 1)], 'payments': [(self.bank_pm1, 1000.0)]}
        self._close_session([
            {**order_data, 'uuid': 'to-invoice', 'customer': self.customer if set_customer_before else False},
            order_data,
            {'pos_order_lines_ui_args': [(self.product, 1)], 'payments': [(self.cash_pm1, 1000.0)]},
        ])
        order = self.pos_session.order_ids.filtered(lambda o: o.uuid == 'to-invoice')
        order.partner_id = self.customer
        self.env.invalidate_all()
        invoice = order.with_user(self.cashier)._generate_pos_order_invoice().with_env(self.env)
        self.assertRecordValues(invoice, [{'amount_residual': 0.0, 'withholding_total_amount_currency': 5.0, 'withholding_residual_amount_currency': 0.0}])
        reversal_move = self.pos_session.sale_move_ids.reversal_move_ids
        withholding_moves = self.env['account.payment'].search([('withhold', '=', 'withhold'), ('invoice_ids', 'in', (invoice | self.pos_session.sale_move_ids).ids)]).move_id
        self.assertEqual(len(withholding_moves), 2)
        receivable = self.customer.property_account_receivable_id
        self.assertTrue(all((reversal_move | withholding_moves).line_ids.filtered(lambda line: line.account_id == receivable).mapped('reconciled')))
        self.assertEqual(sum(withholding_moves.line_ids.filtered('tax_line_id').mapped('balance')), 0.0)

    def test_withholding_invoice_after_closing(self):
        self._invoice_after_closing(set_customer_before=False)
        self._assert_withheld_per_payor([('789456123', 1000.0, 5.0), ('', 1000.0, 5.0)])

    def test_withholding_invoice_after_closing_known_customer(self):
        self._invoice_after_closing(set_customer_before=True)
        self._assert_withheld_per_payor([('789456123', 1000.0, 5.0), ('', 1000.0, 5.0)])

    def test_withholding_consolidated_invoice_after_closing(self):
        order_data = {'pos_order_lines_ui_args': [(self.product, 1)], 'payments': [(self.bank_pm1, 1000.0)], 'customer': self.customer}
        self._close_session([order_data, order_data, {**order_data, 'payments': [(self.cash_pm1, 1000.0)]}])
        invoice = self.pos_session.order_ids._generate_pos_order_invoice()
        self.assertRecordValues(invoice, [{
            'amount_residual': 0.0,
            'withholding_total_amount_currency': 15.0,
            'withholding_deducted_amount_currency': 10.0,
        }])
        self._assert_withheld_per_payor([('789456123', 2000.0, 10.0)])

    def test_withholding_refund(self):
        """ A refund reverses the withholding of the sale, on the invoices and on the session receipts. """
        for is_invoiced in (True, False):
            with self.subTest(is_invoiced=is_invoiced):
                self.open_new_session()
                self._create_orders([{
                    'pos_order_lines_ui_args': [(self.product, 1)], 'payments': [(self.bank_pm1, 1000.0)],
                    'customer': self.customer, 'is_invoiced': is_invoiced,
                }])
                order = self.pos_session.order_ids
                refund = self.env['pos.order'].browse(order.refund()['res_id'])
                self.env['pos.make.payment'].with_context(active_ids=refund.ids, active_id=refund.id).create({
                    'amount': refund.amount_total,
                    'payment_method_id': self.bank_pm1.id,
                }).check()
                self.pos_session.close_session_from_ui()
                self.assertEqual(refund.account_move.move_type, 'out_refund')
                self.assertRecordValues(order.account_move | refund.account_move, [
                    {'amount_residual': 0.0, 'withholding_total_amount_currency': 5.0, 'withholding_residual_amount_currency': 0.0},
                    {'amount_residual': 0.0, 'withholding_total_amount_currency': 5.0, 'withholding_residual_amount_currency': 0.0},
                ])
                tax_lines = (order.account_move | refund.account_move).matched_payment_ids.move_id.line_ids.filtered('tax_line_id')
                self.assertRecordValues(tax_lines.sorted('balance'), [{'balance': -5.0}, {'balance': 5.0}])
                self._assert_withheld_per_payor([])

    def _refund(self, order, payments, qty=1.0):
        """ Refund the quantity of the only line of the order, paid by the given payments. """
        refund = self.env['pos.order'].browse(order.refund()['res_id'])
        refund.lines.qty = -qty
        refund.lines._onchange_amount_line_all()
        refund._compute_prices()
        for payment_method, amount in payments:
            self.env['pos.make.payment'].with_context(active_ids=refund.ids, active_id=refund.id).create({
                'amount': -amount,
                'payment_method_id': payment_method.id,
            }).check()
        self.assertIn(refund.state, ('paid', 'done'))
        return refund

    def test_withholding_refund_limited_to_the_withholding_of_the_sale(self):
        """ A refund never reverses more than what the payments of the sale withheld. """
        bank, cash = self.bank_pm1, self.cash_pm1
        for is_invoiced in (True, False):
            for sale_payments, refunds, reversed_amounts in (
                ([(cash, 1000.0)], [[(bank, 1000.0)]], [0.0]),
                ([(bank, 600.0), (cash, 400.0)], [[(bank, 1000.0)]], [3.0]),
                ([(bank, 600.0), (cash, 400.0)], [[(bank, 600.0), (cash, 400.0)]], [3.0]),
                ([(bank, 600.0), (cash, 400.0)], [[(bank, 500.0)], [(bank, 500.0)]], [2.5, 0.5]),
                # The withholding stays certified by the payor: nothing went back through it.
                ([(bank, 1000.0)], [[(cash, 1000.0)]], [0.0]),
            ):
                with self.subTest(is_invoiced=is_invoiced, sale=[(pm.name, amount) for pm, amount in sale_payments], reversed_amounts=reversed_amounts):
                    self.open_new_session()
                    self._create_orders([{
                        'pos_order_lines_ui_args': [(self.product, 1)], 'payments': sale_payments,
                        'customer': self.customer, 'is_invoiced': is_invoiced,
                    }])
                    order = self.pos_session.order_ids
                    refund_orders = self.env['pos.order']
                    for payments in refunds:
                        refund_orders |= self._refund(order, payments, qty=1.0 / len(refunds))
                    self.pos_session.close_session_from_ui()
                    withheld = -sum(refund_orders.account_move.matched_payment_ids.move_id.line_ids.filtered('tax_line_id').mapped('balance'))
                    self.assertAlmostEqual(withheld, sum(reversed_amounts))
                    if is_invoiced:
                        self.assertEqual([order.account_move.withholding_deducted_amount_currency for order in refund_orders.sorted('id')], reversed_amounts)

    def test_withholding_refund_invoice_after_closing(self):
        """ The invoice of a refund takes over what its receipt reversed, not more. """
        self.open_new_session()
        self._create_orders([{
            'pos_order_lines_ui_args': [(self.product, 1)], 'customer': self.customer,
            'payments': [(self.bank_pm1, 600.0), (self.cash_pm1, 400.0)],
        }])
        order = self.pos_session.order_ids
        refunds = self._refund(order, [(self.bank_pm1, 500.0)], qty=0.5) | self._refund(order, [(self.bank_pm1, 500.0)], qty=0.5)
        self.pos_session.close_session_from_ui()
        for refund, withheld in zip(refunds.sorted('id'), (2.5, 0.5)):
            invoice = refund._generate_pos_order_invoice()
            self.assertRecordValues(invoice, [{'amount_residual': 0.0, 'withholding_deducted_amount_currency': withheld}])
        self._assert_withheld_per_payor([])

    def test_withholding_invoice_after_closing_customer_account(self):
        """ The share on customer account stays fully due, the withholding only being taken from the bank payment. """
        self._close_session([{
            'pos_order_lines_ui_args': [(self.product, 1)], 'customer': self.customer,
            'payments': [(self.bank_pm1, 600.0), (self.pay_later_pm, 400.0)],
        }])
        invoice = self.pos_session.order_ids._generate_pos_order_invoice()
        self.assertRecordValues(invoice, [{
            'amount_residual': 400.0,
            'withholding_total_amount_currency': 5.0,
            'withholding_deducted_amount_currency': 3.0,
        }])
        open_lines = self.env['account.move.line'].search([
            ('account_id', '=', self.customer.property_account_receivable_id.id),
            ('partner_id', '=', self.customer.id),
            ('parent_state', '=', 'posted'),
            ('reconciled', '=', False),
        ])
        self.assertRecordValues(open_lines, [{'move_id': invoice.id, 'amount_residual': 400.0}])
        self._assert_withheld_per_payor([('789456123', 600.0, 3.0)])

    def test_withholding_consolidated_invoice_rounding(self):
        """ The shares add up to the withholding of the invoice, its orders being closed in one or several sessions. """
        product = self.create_product('Product 201', self.categ_basic, 201.0, tax_ids=self.withholding_tax.ids)
        half_product = self.create_product('Product 100.5', self.categ_basic, 100.5, tax_ids=self.withholding_tax.ids)
        order_1, order_2 = (
            {'pos_order_lines_ui_args': lines, 'payments': [(self.bank_pm1, 201.0)], 'customer': self.customer}
            for lines in ([(product, 1)], [(half_product, 1), (half_product, 1)])
        )
        for sessions in ([[order_1, order_2]], [[order_1], [order_2]]):
            with self.subTest(sessions=len(sessions)):
                orders = self.env['pos.order']
                for session_orders in sessions:
                    self._close_session(session_orders)
                    orders |= self.pos_session.order_ids
                invoice = orders._generate_pos_order_invoice()
                self.assertRecordValues(invoice, [{
                    'amount_residual': 0.0,
                    'withholding_total_amount_currency': 2.01,
                    'withholding_deducted_amount_currency': 2.01,
                }])

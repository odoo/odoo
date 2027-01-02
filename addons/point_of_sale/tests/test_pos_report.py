# Part of Odoo. See LICENSE file for full copyright and licensing details.

import io
from contextlib import ExitStack, contextmanager
from datetime import timedelta
from unittest.mock import patch

import xlsxwriter
from freezegun import freeze_time

from odoo.exceptions import ValidationError
from odoo import fields
from odoo.fields import Command
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.point_of_sale.report.pos_report_handler import report_section
from odoo.addons.point_of_sale.tests.common import CommonPosTest, TestPoSCommon


@tagged('post_install', '-at_install')
class TestPosReportHandler(TransactionCase):

    @contextmanager
    def _handler_with_sections(self, *sections):
        handler = self.env['pos.report.handler']
        handler_class = self.env.registry['pos.report.handler']
        with ExitStack() as stack:
            # Keep real discovery without reading or populating the registry's
            # stable cache with temporary section methods.
            stack.enter_context(patch.object(
                handler_class, '_get_section_methods',
                handler_class._get_section_methods.__wrapped__,
            ))
            for method in sections:
                stack.enter_context(patch.object(handler_class, f'_test_{method.__name__}', method, create=True))
            yield handler

    def test_section_discovery_and_ordering(self):
        @report_section(id='first', sequence=10)
        def first_root_section(handler, options):
            return {'amount': 1}

        @report_section(id='last', sequence=20)
        def second_root_section(handler, options):
            return {'amount': 2}

        @report_section(id='child_first', parent='first', sequence=10)
        def first_child_section(handler, options):
            return {'amount': 3}

        @report_section(id='child_last', parent='first', sequence=20)
        def second_child_section(handler, options):
            return {'amount': 4}

        with self._handler_with_sections(second_root_section, second_child_section, first_root_section, first_child_section) as handler:
            self.assertEqual([line['section_id'] for line in handler._get_sections_data({})], ['first', 'last'])
            self.assertEqual(
                [line['section_id'] for line in handler._get_unfold_lines({}, 'first')],
                ['child_first', 'child_last'],
            )

    def test_line_normalization_and_empty_values(self):
        @report_section(id='summary', name='Summary', sequence=10)
        def summary(handler, options):
            return {
                'record_id': 7, 'section_id': 'ignored', 'name': 'Custom summary', 'sequence': 20,
                'foldability': 'static', 'lines': [{'amount': 99}], 'columns': ['amount'],
                'amount': 12, 'note': 'Paid',
            }

        @report_section(id='details')
        def details(handler, options):
            return [None, {}, {'amount': 0, 'note': '   ', 'missing': None}, {'amount': 5}]

        with self._handler_with_sections(summary, details) as handler:
            sections = handler._get_sections_data({})
            self.assertEqual(sections[0]['values'], {'amount': 5})
            self.assertEqual(sections[1], {
                'section_id': 'summary', 'record_id': 7, 'name': 'Custom summary',
                'sequence': 20, 'foldability': 'static', 'values': {'amount': 12, 'note': 'Paid'},
                'lines': [], 'columns': [],
            })

    def test_empty_parent_children_fetched_once(self):
        calls = []

        @report_section(id='group', foldability='expanded')
        def group(handler, options):
            return {'name': 'Group', 'amount': 0}

        @report_section(id='child', parent='group')
        def child(handler, options):
            calls.append(options.get('record_id'))
            return {'amount': 1}

        @report_section(id='empty')
        def empty(handler, options):
            return {'name': 'Empty', 'amount': 0}

        with self._handler_with_sections(group, child, empty) as handler:
            section, = handler._get_sections_data({})
            self.assertEqual([line['values'] for line in section['lines']], [{'amount': 1}])
            self.assertEqual(len(calls), 1)

    def test_recursive_unfolding_and_parent_record(self):
        @report_section(id='expanded', parent='root', sequence=10, foldability='expanded')
        def expanded(handler, options):
            return {'record_id': 11, 'amount': options.get('record_id')}

        @report_section(id='collapsed', parent='root', sequence=20)
        def collapsed(handler, options):
            return {'record_id': 12, 'amount': options.get('record_id')}

        @report_section(id='expanded_leaf', parent='expanded', foldability='static')
        def expanded_leaf(handler, options):
            return {'amount': options.get('record_id')}

        @report_section(id='collapsed_leaf', parent='collapsed', foldability='static')
        def collapsed_leaf(handler, options):
            return {'amount': options.get('record_id')}

        for foldability in ('expanded', 'collapsed', 'static'):
            @report_section(id='root', foldability=foldability)
            def root(handler, options):
                return {'record_id': 7, 'amount': 1}

            for unfold_all in (False, True):
                with self.subTest(foldability=foldability, unfold_all=unfold_all):
                    with self._handler_with_sections(
                        root, expanded, collapsed, expanded_leaf, collapsed_leaf,
                    ) as handler:
                        section, = handler._get_sections_data({'unfold_all': unfold_all})
                        self.assertEqual(section['foldability'], foldability)
                        if foldability != 'expanded' and not unfold_all:
                            self.assertEqual(section['lines'], [])
                            continue
                        first, second = section['lines']
                        self.assertEqual([first['values'], second['values']], [{'amount': 7}, {'amount': 7}])
                        self.assertEqual(first['lines'][0]['values'], {'amount': 11})
                        self.assertEqual(first['lines'][0]['foldability'], 'static')
                        self.assertEqual(
                            [line['values'] for line in second['lines']],
                            [{'amount': 12}] if unfold_all else [],
                        )

    def test_invalid_section_definitions(self):
        @report_section(id='duplicate')
        def first(handler, options):
            return {'amount': 1}

        @report_section(id='duplicate')
        def second(handler, options):
            return {'amount': 2}

        @report_section(id='orphan', parent='missing')
        def orphan(handler, options):
            return {'amount': 3}

        with self.assertRaisesRegex(ValidationError, "Duplicate section ID 'duplicate'"):
            with self._handler_with_sections(first, second) as handler:
                handler._validate_sections()
        with self.assertRaisesRegex(ValidationError, "references parent 'missing' which does not exist"):
            with self._handler_with_sections(orphan) as handler:
                handler._validate_sections()


class TestPosReportCommon(TestPoSCommon):

    def setUp(self):
        super().setUp()
        self.report = self.env.ref('point_of_sale.pos_sales_detail_report')
        self.config = self.basic_config
        self.session = self.open_new_session()
        self.category = self.env['pos.category'].create({'name': 'Drinks'})
        self.tax = self.env['account.tax'].create({
            'name': 'Report VAT 10%',
            'amount': 10,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'price_include_override': 'tax_excluded',
        })
        self.coffee = self.create_product('Report Coffee', self.categ_basic, 100, tax_ids=self.tax.ids)
        self.coffee.pos_categ_ids = self.category
        self.tea = self.create_product('Report Tea', self.categ_basic, 50)
        sale = self._create_report_order([(self.coffee, 2, 10), (self.coffee, 1), (self.tea, 1)])
        refunded_line = sale.lines.filtered(lambda line: line.product_id == self.coffee and not line.discount)
        self._create_report_order(
            [{'product': self.coffee, 'quantity': -1, 'refunded_orderline_id': refunded_line.id}],
            date_order='2026-01-11 10:00:00', is_refund=True,
        )
        # Large excluded orders make accidental inclusion visible in every total.
        self._create_report_order([(self.coffee, 100)], state='draft')
        cancelled = self._create_report_order([(self.coffee, 100)], state='draft')
        cancelled.with_context(active_ids=cancelled.ids).action_pos_order_cancel()
        # Cancelling dates the order now, keep it inside the report period.
        cancelled.date_order = '2026-01-10 10:00:00'

    def _create_report_order(self, lines, session=None, **order_args):
        """Sync an order paid in cash from the POS UI, dated inside the default report period."""
        session = session or self.session
        self.config, self.pos_session = session.config_id, session
        self.currency, self.pricelist = session.currency_id, session.config_id.pricelist_id
        order_data = self.create_ui_order_data(lines, {'date_order': '2026-01-10 10:00:00', **order_args}, payments=[])
        if order_args.get('state') != 'draft':
            # Copied configs have no cash method, as a cash journal belongs to one config.
            payment_method = session.config_id._get_cash_payment_method() or self.bank_pm1
            order_data['payment_ids'] = [Command.create({'payment_method_id': payment_method.id, 'amount': order_data['amount_total']})]
            order_data['amount_paid'] = order_data['amount_total']
        self.env['pos.order'].sync_from_ui([order_data])
        return self.env['pos.order'].search([('uuid', '=', order_data['uuid'])])

    def _report_sections(self, **options):
        return self.report.get_report_data(options)['sections']

    def _unfold(self, section_id, record_id=None):
        return self.report.get_unfold_data(
            {'session_id': self.session.id, 'record_id': record_id}, section_id,
        )['lines']


@tagged('post_install', '-at_install')
class TestPosReport(TestPosReportCommon):

    def test_sales_and_refund_totals(self):
        sections = {s['section_id']: s for s in self._report_sections(session_id=self.session.id)}
        self.assertEqual(sections['sales']['values'], {'qty': 4, 'amount_total': 330})
        self.assertEqual(sections['refunds']['values'], {'qty': 1, 'amount_total': 100})
        self.assertEqual(sections['taxes_sales']['values'], {'tax_amount': 28, 'base_amount': 330, 'amount_total': 358})
        self.assertEqual(sections['taxes_refunds']['values'], {'tax_amount': 10, 'base_amount': 100, 'amount_total': 110})
        self.assertEqual(sections['payments']['values'], {'amount_total': 248})
        self.assertEqual(sections['discounts']['values'], {'count': 1, 'amount': 22})
        self.assertEqual(sections['session_control']['values'], {'expected': 248, 'counted': None, 'difference': None})

    def test_receipt_data(self):
        data = self.env['pos.sales.detail.report'].get_sale_details_receipt_data({'session_id': self.session.id})
        products = {
            category['name']: [(p['product_name'], p['quantity'], p['total_paid']) for p in category['products']]
            for category in data['products']
        }
        self.assertEqual(products, {
            'Drinks': [('Report Coffee', 3, 280)],
            'Not Categorized': [('Report Tea', 1, 50)],
        })
        # Refunds are positive, as in the refund section of the report.
        self.assertEqual([(c['name'], c['qty'], c['total_paid']) for c in data['refund_products']], [('Drinks', 1, 100)])
        self.assertEqual([(c['name'], c['qty']) for c in data['cancelled_products']], [('Drinks', 100)])
        self.assertEqual(data['taxes'], [
            {'name': 'Report VAT 10%', 'tax_amount': 28},
            {'name': 'No Taxes', 'tax_amount': 0},
        ])
        self.assertEqual(data['payments'], [{'name': f'{self.cash_pm1.name} {self.session.name}', 'total': 248}])
        self.assertEqual(data['currency'], {'total_paid': 248})
        self.assertEqual(data['session_state'], 'opened')

    def test_product_grouping(self):
        categories = {line['record_id']: line['values'] for line in self._unfold('sales')}
        self.assertEqual(categories, {
            self.category.id: {'qty': 3, 'amount_total': 280},
            0: {'qty': 1, 'amount_total': 50},
        })
        products = self._unfold('category', self.category.id)
        # The same product at different discounts must remain in separate rows.
        self.assertEqual(sorted((p['values']['discount'], p['values']['qty'], p['values']['amount_total']) for p in products), [
            (0, 1, 100), (10, 2, 180),
        ])
        self.assertEqual([p['name'] for p in self._unfold('category', 0)], [self.tea.display_name])

        # Many decimal quantities must not drift when summed.
        quantities = [12.45, 88.21, 45.09, 7.33, 56.12, 92.84, 31.56, 19.47, 64.91, 5.02, 77.38, 41.65, 23.19, 99.72, 10.88]
        water = self.create_product('Report Water', self.categ_basic, 1)
        for _i in range(5):
            self._create_report_order([(water, qty) for qty in quantities])
        water_line, = (p for p in self._unfold('category', 0) if p['name'] == water.display_name)
        self.assertAlmostEqual(water_line['values']['qty'], 675.82 * 5)
        self.assertAlmostEqual(water_line['values']['amount_total'], 675.82 * 5)

        # Free products still count their quantities.
        sample = self.create_product('Report Sample', self.categ_basic, 0)
        self._create_report_order([(sample, 14.9)])
        self._create_report_order([(sample, 59.7)])
        sample_line, = (p for p in self._unfold('category', 0) if p['name'] == sample.display_name)
        self.assertEqual((sample_line['values']['qty'], sample_line['values']['amount_total']), (74.6, 0))

    def test_tax_details(self):
        sales_taxes = {line['record_id']: line['values'] for line in self._unfold('taxes_sales')}
        self.assertEqual(sales_taxes, {
            self.tax.id: {'tax_amount': 28, 'base_amount': 280, 'amount_total': 308},
            0: {'tax_amount': 0, 'base_amount': 50, 'amount_total': 50},
        })
        refund_taxes = {line['record_id']: line['values'] for line in self._unfold('taxes_refunds')}
        self.assertEqual(refund_taxes, {
            self.tax.id: {'tax_amount': 10, 'base_amount': 100, 'amount_total': 110},
        })

        # Two price-included taxes on one line share the same base.
        tax_10, tax_15 = self.env['account.tax'].create([
            {'name': 'Report Included 10%', 'amount': 10, 'price_include_override': 'tax_included'},
            {'name': 'Report Included 15%', 'amount': 15, 'price_include_override': 'tax_included'},
        ])
        cake = self.create_product('Report Cake', self.categ_basic, 125, tax_ids=(tax_10 | tax_15).ids)
        self._create_report_order([(cake, 1)])
        sales_taxes = {line['record_id']: line['values'] for line in self._unfold('taxes_sales')}
        self.assertEqual(sales_taxes[tax_10.id], {'tax_amount': 10, 'base_amount': 100, 'amount_total': 110})
        self.assertEqual(sales_taxes[tax_15.id], {'tax_amount': 15, 'base_amount': 100, 'amount_total': 115})

    def test_discount_with_fiscal_position_and_refund(self):
        fiscal_position = self.env['account.fiscal.position'].create({'name': 'Report FP'})
        tax_20 = self.env['account.tax'].create({
            'name': 'Report VAT 20%',
            'amount': 20,
            'type_tax_use': 'sale',
            'fiscal_position_ids': [Command.link(fiscal_position.id)],
            'original_tax_ids': [Command.link(self.tax.id)],
        })
        config = self.basic_config.copy({
            'name': 'Discount report shop',
            'default_fiscal_position_id': fiscal_position.id,
            'fiscal_position_ids': [Command.link(fiscal_position.id)],
        })
        config.open_ui()
        options = {'session_id': config.current_session_id.id}
        handler = self.env['pos.sales.detail.report']
        order = self._create_report_order([(self.coffee, 1, 10)], session=config.current_session_id)

        sections = {s['section_id']: s['values'] for s in handler._get_sections_data(options)}
        self.assertEqual(sections['discounts'], {'count': 1, 'amount': 12})
        tax_lines = {line['record_id']: line['values'] for line in handler._get_unfold_lines(options, 'taxes_sales')}
        self.assertEqual(tax_lines, {tax_20.id: {'tax_amount': 18, 'base_amount': 90, 'amount_total': 108}})

        refund = self.env['pos.order'].browse(order.refund()['res_id'])
        self.make_payment(refund, self.bank_pm1, refund.amount_total)
        sections = {s['section_id']: s['values'] for s in handler._get_sections_data(options)}
        self.assertEqual(sections['discounts']['amount'], 0)

    def test_payment_methods(self):
        sale = self.session.order_ids.filtered(lambda order: order.state == 'paid' and not order.is_refund)
        cash_payment = sale.payment_ids
        cash_method = cash_payment.payment_method_id
        # Split the sale payment while keeping the order total unchanged.
        cash_payment.amount -= 50
        self.env['pos.payment'].create({
            'pos_order_id': sale.id,
            'payment_method_id': self.bank_pm1.id,
            'amount': 50,
        })
        self.assertCountEqual(
            [(line['record_id'], line['foldability'], line['values']['amount_total'])
             for line in self._unfold('payments')],
            [(cash_method.id, 'collapsed', 198), (self.bank_pm1.id, 'collapsed', 50)],
        )
        self.assertEqual(
            [(line['record_id'], line['values']['amount_total'])
             for line in self._unfold('payment_method', cash_method.id)],
            [(f'{cash_method.id}_{self.session.id}', 198)],
        )

    def test_session_control_totals_match_payment_lines(self):
        sale = self.session.order_ids.filtered(lambda order: order.state == 'paid' and not order.is_refund)
        sale.payment_ids.amount -= 48
        self.env['pos.payment'].create({
            'pos_order_id': sale.id,
            'payment_method_id': self.bank_pm1.id,
            'amount': 48,
        })
        # Draft orders block the closing.
        self.session.order_ids.filtered(lambda order: order.state == 'draft').unlink()
        # Counting 100 less than expected books a cash correction at closing.
        self.session.close_session_from_ui({self.cash_pm1.id: 100})

        sections = {section['section_id']: section for section in self._report_sections(session_id=self.session.id)}
        lines = {line['record_id']: line['values'] for line in self._unfold('session_control')}
        self.assertEqual(lines[f'{self.session.id}_{self.cash_pm1.id}'], {
            'expected': 200, 'counted': 100, 'difference': -100,
        })
        self.assertEqual(sections['session_control']['values'], {
            'expected': 248, 'counted': 148, 'difference': -100,
        })
        self.assertEqual(self.report.get_report_data({'session_id': self.session.id})['report_name'], 'Daily Sales Report Z')
        export_context, = self.report._get_export_context({'session_id': self.session.id})
        self.assertEqual(export_context['session_state'], 'closed')

        # The cash detail lists the cash sale and refund booked at closing, then the counting difference.
        moves = self._unfold('sc_method', f'{self.session.id}_{self.cash_pm1.id}')
        self.assertEqual(
            [(move['values'].get('expected'), move['values'].get('difference')) for move in moves],
            [(310, None), (-110, None), (None, -100)],
        )

    def test_closing_differences_visible_to_pos_user(self):
        self.session.order_ids.filtered(lambda order: order.state == 'draft').unlink()
        self.session.order_ids.filtered('is_refund').payment_ids.payment_method_id = self.bank_pm1
        # Close with 100 missing in cash and 10 missing in bank.
        self.session.close_session_from_ui({self.cash_pm1.id: 258, self.bank_pm1.id: -120})

        self.env.invalidate_all()
        cashier = new_test_user(self.env, 'report_cashier', groups='point_of_sale.group_pos_user')
        data = self.report.with_user(cashier).get_unfold_data({'session_id': self.session.id}, 'session_control')
        self.assertCountEqual([line['values']['difference'] for line in data['lines']], [-100, -10])

    def test_cash_rounding(self):
        def rounding_lines():
            return [line for line in self._unfold('session_control') if line['section_id'] == 'sc_cash_rounding']

        self.assertFalse(rounding_lines(), "No line without rounding")

        self.basic_config.write({
            'cash_rounding': True,
            'rounding_method': self.env['account.cash.rounding'].create({
                'name': 'Report Rounding 0.05',
                'rounding': 0.05,
                'profit_account_id': self.company_data['default_account_revenue'].id,
                'loss_account_id': self.company_data['default_account_expense'].id,
            }).id,
        })
        # 10.42 rounded to 10.40 at payment
        candy = self.create_product('Report Candy', self.categ_basic, 10.42)
        self.env['pos.order'].sync_from_ui([self.create_ui_order_data([(candy, 1)], payments=[(self.cash_pm1, 10.40)])])

        rounding_line, = rounding_lines()
        self.assertEqual(rounding_line['name'], 'Cash Rounding')
        self.assertEqual(rounding_line['values'], {'expected': -0.02})

    def test_report_filters(self):
        other_config = self.basic_config.copy({'name': 'Other report shop'})
        other_config.open_ui()
        other_session = other_config.current_session_id
        self._create_report_order([(self.tea, 1)], session=other_session)
        self._create_report_order([(self.tea, 1)], date_order='2026-01-10 09:59:59')
        self._create_report_order([(self.tea, 1)], date_order='2026-01-11 10:00:01')
        handler = self.env['pos.sales.detail.report']
        options = dict(
            date_from='2026-01-10 10:00:00', date_to='2026-01-11 10:00:00',
            config_ids=self.basic_config.ids,
        )
        sections = {s['section_id']: s['values'] for s in handler._get_sections_data(options)}
        # Both date bounds are inclusive, and the other shop is excluded.
        self.assertEqual(sections['sales'], {'qty': 4, 'amount_total': 330})
        self.assertEqual(sections['refunds'], {'qty': 1, 'amount_total': 100})
        self.assertEqual(sections['payments'], {'amount_total': 248})

        session_options = dict(
            options,
            session_id=other_session.id, date_from='2099-01-01 00:00:00',
        )
        sections = {s['section_id']: s['values'] for s in handler._get_sections_data(session_options)}
        self.assertEqual(sections['sales'], {'qty': 1, 'amount_total': 50})
        self.assertEqual(sections['payments'], {'amount_total': 50})

        export_context, = self.report._get_export_context(options)
        self.assertEqual(
            (export_context['session_state'], export_context['session_name'], export_context['config_names']),
            ('multiple', False, [self.basic_config.name]),
        )
        # Render the PDF of both sessions, only the PDF engine is skipped.
        with patch.object(self.env.registry['ir.actions.report'], '_run_pdf_engine_without_processing', return_value=b'%PDF') as engine:
            self.report._export_to_pdf({**options, 'config_ids': (self.basic_config | other_config).ids})
        html = engine.call_args.args[1][0]
        self.assertIn(self.basic_config.name, html)
        self.assertIn(other_config.name, html)

    def test_empty_report(self):
        options = dict(
            date_from='2099-01-01 00:00:00', date_to='2099-01-31 23:59:59', config_ids=self.basic_config.ids,
        )
        data = self.report.get_report_data(options)
        self.assertEqual(data['sections'], [])
        self.assertEqual(data['report_name'], self.report.name)
        export_context, = self.report._get_export_context(options)
        self.assertEqual(export_context['report_name'], self.report.name)

    def test_filter_dates_use_local_timezone(self):
        options = {
            'date_from': '2026-10-31 18:30:00',
            'date_to': '2026-11-30 18:29:59',
        }
        handler = self.report._get_handler().with_context(tz='Asia/Kolkata', lang='en_US')
        descriptions = handler._get_filter_descriptions(options)
        self.assertEqual([description['value'] for description in descriptions], [
            '11/01/2026 12:00:00 AM', '11/30/2026 11:59:59 PM',
        ])

    def test_get_options(self):
        previous_options = {'config_ids': [self.basic_config.id, -1], 'session_id': self.session.id}
        with freeze_time('2026-10-31 20:00:00'):
            options = self.report.with_context(tz='Asia/Kolkata').get_options(previous_options)
        self.assertEqual((options['date_from'], options['date_to']), ('2026-10-31 18:30:00', '2026-11-30 18:29:59'))
        self.assertEqual((options['config_ids'], options['session_id']), (self.basic_config.ids, self.session.id))

        # Records of another company are dropped.
        company = self.env['res.company'].create({'name': 'Other company'})
        user = new_test_user(self.env, 'other_manager', 'point_of_sale.group_pos_manager', company_id=company.id)
        options = self.report.with_user(user).get_options(previous_options)
        self.assertEqual((options['config_ids'], options['session_id']), ([], False))

    def test_explicit_options_ignore_report_filters_in_context(self):
        options = {'session_id': self.session.id}
        report = self.report.with_context(session_id=-1, record_id=-1, unfold_all=True)
        data = report.get_report_data(options)
        self.assertEqual(data['report_name'], 'Daily Sales Report X')
        sales = next(section for section in data['sections'] if section['section_id'] == 'sales')
        self.assertEqual(sales['values']['amount_total'], 330)
        products = report.get_unfold_data({**options, 'record_id': 0}, 'category')['lines']
        self.assertEqual([line['name'] for line in products], [self.tea.display_name])
        export_context, = report._get_export_context(options)
        self.assertEqual(export_context['filters'], [{'label': 'Session', 'value': self.session.name}])
        self.assertEqual(options, {'session_id': self.session.id})

    def test_session_notes(self):
        self.session.write({
            'opening_notes': 'Opening float checked',
            'closing_notes': 'Closing balance checked',
        })
        sections = {s['section_id']: s for s in self._report_sections(session_id=self.session.id)}
        self.assertEqual(sections['opening_notes']['values'], {'note': 'Opening float checked'})
        self.assertEqual(sections['closing_notes']['values'], {'note': 'Closing balance checked'})
        sections = {s['section_id'] for s in self._report_sections(config_ids=self.basic_config.ids)}
        self.assertTrue(sections.isdisjoint({'opening_notes', 'closing_notes'}))

    def test_currency_conversion(self):
        self.other_currency_config.open_ui()
        session = self.other_currency_config.current_session_id
        self.env['res.currency.rate'].create([
            {'name': '2026-01-01', 'currency_id': self.company_currency.id, 'company_id': self.company.id, 'rate': 1},
            {'name': '2026-01-01', 'currency_id': self.other_currency.id, 'company_id': self.company.id, 'rate': 0.5},
        ])
        self._create_report_order([(self.tea, 1)], session=session)
        handler = self.env['pos.sales.detail.report']
        self.assertEqual(handler._get_currency({'session_id': session.id}), self.other_currency)
        self.assertEqual(
            handler._get_currency({'config_ids': self.other_currency_config.ids}),
            self.other_currency,
        )
        options = dict(
            config_ids=(self.basic_config | self.other_currency_config).ids,
            date_from='2026-01-01 00:00:00', date_to='2026-01-31 23:59:59',
        )
        self.assertEqual(handler._get_currency(options), self.company_currency)
        sections = {s['section_id']: s['values'] for s in handler._get_sections_data(options)}
        self.assertEqual(sections['sales'], {'qty': 5, 'amount_total': 380})
        self.assertEqual(sections['payments'], {'amount_total': 298})

        self._create_report_order([(self.coffee, 1)], session=session)
        tax_lines = {line['record_id']: line['values'] for line in handler._get_unfold_lines(options, 'taxes_sales')}
        self.assertEqual(tax_lines[self.tax.id], {
            'tax_amount': 38, 'base_amount': 380, 'amount_total': 418,
        })
        self.assertEqual(tax_lines[0], {
            'tax_amount': 0, 'base_amount': 100, 'amount_total': 100,
        })

    def test_xlsx_unique_sheet_names(self):
        workbook = xlsxwriter.Workbook(io.BytesIO(), {'in_memory': True})
        names = [
            self.report._add_unique_worksheet(workbook, name).name
            for name in ('John', 'john', 'A' * 40, 'A' * 40, 'Anna / Night', "'Anna'")
        ]
        workbook.close()
        self.assertEqual(names, ['John', 'john (1)', 'A' * 28 + '...', 'A' * 27 + ' (1)', 'Anna - Night', 'Anna'])


@tagged('post_install', '-at_install')
class TestPosSession(CommonPosTest):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.pos_config_usd

    def test_report_listing(self):
        product1 = self.create_pos_product('Product 1', 150)
        product2 = self.create_pos_product('Product 2', 150)

        (product1 | product2).taxes_id = self.taxes['tax10']
        self.open_new_session()
        order = self.create_pos_order(
            [[product1], [product2]],
            payments=[[payment_method, amount] for amount in (65, 100) for payment_method in (self.cash_pm, self.bank_pm)],
        )

        order_report_lines = self.env['report.pos.order'].sudo().search([('order_id', '=', order.id)])

        # the 2 lines of the order, reported once per payment method that settled it
        self.assertEqual(len(order_report_lines), 4)
        self.assertEqual(order_report_lines.mapped('payment_method_id'), self.cash_pm | self.bank_pm)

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

    def test_report_bank_difference_per_payment_method(self):
        """Each bank payment method must only show its own closing difference."""
        product = self.create_pos_product('Product A', 100)
        second_bank_pm = self.bank_pm.copy({'name': 'Second Bank'})
        self.config.payment_method_ids |= second_bank_pm
        report = self.env.ref('point_of_sale.pos_sales_detail_report')

        def create_paid_order():
            self.create_pos_order(
                [[product]],
                payments=[[self.bank_pm, 60], [second_bank_pm, 40]],
                customer=self.partner_a,
            )

        def get_differences(session):
            lines = report.get_unfold_data({'session_id': session.id}, 'session_control')['lines']
            return {
                pm.id: line['values']['difference']
                for line in lines
                for pm in (self.bank_pm, second_bank_pm)
                if line['record_id'] == f'{session.id}_{pm.id}'
            }

        # Both bank payment methods have a closing difference
        session = self.open_new_session()
        create_paid_order()
        session.close_session_from_ui(payment_method_closing={self.bank_pm.id: 40, second_bank_pm.id: 30})
        self.assertEqual(len(session.correction_move_ids), 2)
        self.assertEqual(get_differences(session), {self.bank_pm.id: -20, second_bank_pm.id: -10})

        # Only one bank payment method has a closing difference
        session = self.open_new_session()
        create_paid_order()
        session.close_session_from_ui(payment_method_closing={self.bank_pm.id: 40, second_bank_pm.id: 40})
        self.assertEqual(len(session.correction_move_ids), 1)
        self.assertEqual(get_differences(session), {self.bank_pm.id: -20, second_bank_pm.id: 0})

        # The session is closed in another language than the report
        self.env['res.lang']._activate_lang('fr_FR')
        self.bank_pm.update_field_translations('name', {'fr_FR': 'Banque'})
        second_bank_pm.update_field_translations('name', {'fr_FR': 'Banque fractionnée'})
        session = self.open_new_session()
        create_paid_order()
        session.with_context(lang='fr_FR').close_session_from_ui(
            payment_method_closing={self.bank_pm.id: 40, second_bank_pm.id: 30})
        self.assertEqual(set(session.correction_move_ids.line_ids.mapped('name')), {'Banque', 'Banque fractionnée'})
        self.assertEqual(get_differences(session), {self.bank_pm.id: -20, second_bank_pm.id: -10})

        # The bank payment method has no outstanding account
        self.bank_pm.outstanding_account_id = False
        session = self.open_new_session()
        create_paid_order()
        session.close_session_from_ui(payment_method_closing={self.bank_pm.id: 40, second_bank_pm.id: 40})
        self.assertEqual(get_differences(session), {self.bank_pm.id: -20, second_bank_pm.id: 0})

    def test_report_pos_order_0(self):
        """Test the margin and price_total of a PoS Order with no taxes."""
        product1 = self.create_pos_product('Product 1', 150)
        self.categ_all = self.env['pos.category'].search([])
        product1.write({'pos_categ_ids': [Command.set(self.categ_all.ids)]})

        self.open_new_session()
        self.create_pos_order([[product1]], payments=[], state='draft')

        # PoS Orders have negative IDs to avoid conflict, so reports[0] will correspond to the newest order
        reports = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)], order='id')

        self.assertEqual(len(reports.ids), 1)
        self.assertEqual(reports[0].margin, 150)
        self.assertEqual(reports[0].price_total, 150)

    def test_report_pos_order_1(self):
        """Test the margin and price_total of a PoS Order with taxes."""

        product1 = self.create_pos_product('Product 1', 150, tax_ids=self.taxes['tax10'].ids)

        self.open_new_session()

        self.create_pos_order([[product1]], payments=[], state='draft')

        # PoS Orders have negative IDs to avoid conflict, so reports[0] will correspond to the newest order
        reports = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)], order='id')

        self.assertEqual(reports[0].margin, 150)
        self.assertEqual(reports[0].price_total, 165)

    def test_report_pos_order_2(self):
        """Test the margin and price_total of a PoS Order with discount and no taxes"""

        product1 = self.create_pos_product('Product 1', 150)

        self.open_new_session()

        self.create_pos_order([[product1, 1, 10]], payments=[], state='draft')

        # PoS Orders have negative IDs to avoid conflict, so reports[0] will correspond to the newest order
        reports = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)], order='id')

        self.assertEqual(reports[0].margin, 135)
        self.assertEqual(reports[0].price_total, 135)

    def test_report_pos_order_margin_other_currency(self):
        """Test that the currency_rate set on the order is correctly taken into account when generating the report"""

        product1 = self.create_pos_product('Product 1', 150)
        self.open_new_session()

        self.create_pos_order([[product1, 1, 0, {'price_unit': 300}]], payments=[], state='draft', currency_rate=2)

        reports = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)], order='id')

        self.assertEqual(reports[0].margin, 150)
        self.assertEqual(reports[0].price_subtotal_excl, 150)
        self.assertEqual(reports[0].price_total, 150)

    def test_report_pos_order_multiple_payment_methods(self):
        """An order split over several payment methods is reported once per method."""

        product1 = self.create_pos_product('Product 1', 180)
        self.open_new_session()

        self.create_pos_order([[product1, 2]], payments=[[self.cash_pm, 100], [self.bank_pm, 260]])

        report = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)])

        self.assertEqual(len(report), 2, "one row per payment method used by the order")
        self.assertEqual(report.mapped('payment_method_id'), self.cash_pm | self.bank_pm)

        # the split does not change what the order as a whole weighs in the report
        self.assertAlmostEqual(sum(report.mapped('price_total')), 360)
        self.assertEqual(sum(report.mapped('product_qty')), 2, "the 2 units are counted once, not once per method")
        self.assertEqual(sum(report.mapped('nbr_lines')), 1)

        cash_row = report.filtered(lambda r: r.payment_method_id == self.cash_pm)
        bank_row = report.filtered(lambda r: r.payment_method_id == self.bank_pm)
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

        product1 = self.create_pos_product('Product 2', 100)
        self.open_new_session()

        self.create_pos_order([[product1]], payments=[[self.cash_pm, 150], [self.cash_pm, -50]])

        report = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)])

        self.assertEqual(len(report), 1, "the two cash payments are merged into a single row")
        self.assertEqual(report.payment_method_id, self.cash_pm)
        self.assertAlmostEqual(report.price_total, 100)
        self.assertAlmostEqual(report.product_qty, 1)

    def test_report_pos_order_refund_multiple_payment_methods(self):
        """On a refund, the goods go to the method that refunded the most, not the least."""

        product1 = self.create_pos_product('Product 3', 180)
        self.open_new_session()

        self.create_pos_order([[product1, -2]], payments=[[self.cash_pm, -100], [self.bank_pm, -260]])

        report = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)])

        self.assertEqual(len(report), 2)
        self.assertEqual(len(set(report.ids)), 2, "each row has its own id")
        self.assertAlmostEqual(sum(report.mapped('price_total')), -360)

        cash_row = report.filtered(lambda r: r.payment_method_id == self.cash_pm)
        bank_row = report.filtered(lambda r: r.payment_method_id == self.bank_pm)
        self.assertAlmostEqual(cash_row.price_total, -100)
        self.assertAlmostEqual(bank_row.price_total, -260)
        self.assertEqual(bank_row.product_qty, -2)
        self.assertEqual(bank_row.nbr_lines, 1)
        self.assertEqual(cash_row.product_qty, 0)
        self.assertEqual(cash_row.nbr_lines, 0)

    def test_report_pos_order_future_preset_order_config(self):
        """A future preset order detached from its session on closing keeps its point of sale in the report."""
        product1 = self.create_pos_product('Product 1', 150)
        session = self.open_new_session()

        def create_order(preset_time):
            return self.env['pos.order'].create({
                'session_id': session.id,
                'lines': [Command.create({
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

        future_order = create_order(fields.Datetime.now() + timedelta(days=2))
        cancelled_order = create_order(fields.Datetime.now() - timedelta(days=2))
        cancelled_order.with_context(active_ids=cancelled_order.ids).action_pos_order_cancel()

        session.close_session_from_ui()
        self.assertEqual(session.state, 'closed')
        self.assertFalse(future_order.session_id)

        reports = self.env['report.pos.order'].sudo().search([('product_id', '=', product1.id)])
        self.assertRecordValues(reports.sorted(lambda r: r.order_id.id), [
            {'order_id': future_order.id, 'session_id': False, 'config_id': self.config.id},
            {'order_id': cancelled_order.id, 'session_id': session.id, 'config_id': self.config.id},
        ])

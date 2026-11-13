from odoo import Command
from odoo.tools.float_utils import float_round
from odoo.addons.account.tests.common import TestTaxCommon
from odoo.tests import tagged


@tagged('post_install', '-at_install')
class TestTaxesComputationTaxesHelpers(TestTaxCommon):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_bool('account.use_new_taxes_engine', True)
        cls.env.company.tax_calculation_rounding_method = 'round_globally'

    def test_adapt_price_unit_to_another_taxes(self):
        tax_fixed_incl = self.fixed_tax(10, price_include_override='tax_included')
        tax_fixed_excl = self.fixed_tax(10, price_include_override='tax_excluded')
        tax_include_src = self.percent_tax(21, price_include_override='tax_included')
        tax_include_dst = self.percent_tax(6, price_include_override='tax_included')
        tax_exclude_src = self.percent_tax(15, price_include_override='tax_excluded')
        tax_exclude_dst = self.percent_tax(21, price_include_override='tax_excluded')

        self.assert_adapt_price_unit_to_another_taxes(
            121.0,
            tax_include_src,
            tax_include_dst,
            106.0,
        )
        self.assert_adapt_price_unit_to_another_taxes(
            100.0,
            tax_exclude_src,
            tax_include_dst,
            100.0,
        )
        self.assert_adapt_price_unit_to_another_taxes(
            121.0,
            tax_include_src,
            tax_exclude_dst,
            100.0,
        )
        self.assert_adapt_price_unit_to_another_taxes(
            100.0,
            tax_exclude_src,
            tax_exclude_dst,
            100.0,
        )
        self.assert_adapt_price_unit_to_another_taxes(
            100.0,
            tax_fixed_incl + tax_exclude_src,
            tax_fixed_incl + tax_include_dst,
            100.0,
        )
        self.assert_adapt_price_unit_to_another_taxes(
            100.0,
            tax_fixed_excl + tax_include_src,
            tax_fixed_excl + tax_exclude_dst,
            100.0,
        )

        tax_fixed_incl.include_base_amount = True
        tax_fixed_excl.include_base_amount = True

        self.assert_adapt_price_unit_to_another_taxes(
            133.1,
            tax_fixed_incl + tax_include_src,
            tax_fixed_excl + tax_exclude_dst,
            100.0,
        )

        self._run_js_tests()

    def test_global_discount_100_percent_cash_rounding_up(self):
        """A 100% discount + round-up cash rounding must keep the total at 0: the base + tax
        residue left by the discount must not be inflated into a full rounding step."""
        tax = self.percent_tax(17)
        document = self.populate_document(self.init_document(
            lines=[
                {'price_unit': 11.752137, 'tax_ids': tax},
                {'price_unit': 21.367521, 'tax_ids': tax},
            ],
            cash_rounding=self.cash_rounding_a,  # add_invoice_line, rounding 0.05, method 'UP'
        ))
        self.assert_global_discount_base_lines_tax_details(
            document=document,
            amount_type='percent',
            amount=100,
            expected_base_lines_tax_details=None,
            expected_base_amount=0.0,
            expected_tax_amount=0.0,
            expected_total_amount=0.0,
        )

        self._run_js_tests()

    def test_down_payment_taxes_fixed_tax_last_position(self):
        tax1 = self.percent_tax(20)
        tax2 = self.fixed_tax(10)
        taxes = tax1 + tax2

        document_params = self.init_document(lines=[{'price_unit': 100.0, 'tax_ids': taxes}])
        document = self.populate_document(document_params)

        self.assert_down_payment_base_lines_tax_details(
            document=document,
            amount_type='percent',
            amount=50.0,
            expected_base_lines_tax_details=None,
            expected_base_amount=50.0,
            expected_tax_amount=10.0,
            expected_total_amount=60.0,
        )

        tax2.include_base_amount = True

        self.assert_down_payment_base_lines_tax_details(
            document=document,
            amount_type='percent',
            amount=50.0,
            expected_base_lines_tax_details=None,
            expected_base_amount=50.0,
            expected_tax_amount=10.0,
            expected_total_amount=60.0,
        )

        self._run_js_tests()

    def test_down_payment_no_tax(self):
        document_params = self.init_document(lines=[
            {'price_unit': 35.0},
            {'price_unit': -5.0},
            {'price_unit': 30.0},
            {'price_unit': 15.0},
            {'price_unit': 15.0},
        ])
        document = self.populate_document(document_params)

        self.assert_down_payment_base_lines_tax_details(
            document=document,
            amount_type='percent',
            amount=50.0,
            expected_base_lines_tax_details=None,
            expected_base_amount=45.0,
            expected_tax_amount=0.0,
            expected_total_amount=45.0,
        )

        self._run_js_tests()

    def test_down_payment_fixed_amount_reverse_charge_tax(self):
        tax = self.percent_tax(
            21,
            invoice_repartition_line_ids=[
                Command.create({'factor_percent': 100, 'repartition_type': 'base'}),
                Command.create({'factor_percent': 100, 'repartition_type': 'tax'}),
                Command.create({'factor_percent': -100, 'repartition_type': 'tax'}),
            ],
            refund_repartition_line_ids=[
                Command.create({'factor_percent': 100, 'repartition_type': 'base'}),
                Command.create({'factor_percent': 100, 'repartition_type': 'tax'}),
                Command.create({'factor_percent': -100, 'repartition_type': 'tax'}),
            ],
        )

        document_params = self.init_document(lines=[{'price_unit': 12.0, 'tax_ids': tax}])
        document = self.populate_document(document_params)

        self.assert_down_payment_base_lines_tax_details(
            document=document,
            amount_type='fixed',
            amount=3.0,
            expected_base_lines_tax_details=[
                {
                    'total_excluded_currency': 3.0,
                    'delta_total_excluded_currency': 0.0,
                    'taxes_data': [
                        {
                            'tax_id': tax.id,
                            'tax_amount_currency': 0.63,
                            'base_amount_currency': 3.0,
                        },
                        {
                            'tax_id': tax.id,
                            'tax_amount_currency': -0.63,
                            'base_amount_currency': 3.0,
                        },
                    ],
                }
            ],
            expected_base_amount=3.0,
            expected_tax_amount=0.0,
            expected_total_amount=3.0,
        )
        self._run_js_tests()

    def test_taxes_price_included_fixed_tax_affecting_vat_multiple_lines_generic_helpers(self):
        """ The price-included fixed tax affects the base of the price-included VAT. The part of the VAT computed
        on the fixed tax must also be removed from the price of the line.

        132 = 100 untaxed + 10 fixed tax + 22 VAT (20 on the untaxed amount, 2 on the fixed tax).
        """
        tax1 = self.fixed_tax(10, price_include_override='tax_included', include_base_amount=True, sequence=1)
        tax2 = self.percent_tax(20, price_include_override='tax_included', sequence=2)
        document_params = self.init_document(lines=[
            {'price_unit': 132.0, 'tax_ids': tax1 + tax2},
            {'price_unit': -20.0},
        ])
        document = self.populate_document(document_params)
        self.assert_down_payment_base_lines_tax_details(
            document=document,
            amount_type='percent',
            amount=50.0,
            expected_base_lines_tax_details=[
                {
                    'total_excluded_currency': 50.0,
                    'delta_total_excluded_currency': 0.0,
                    'taxes_data': [
                        {
                            'tax_id': tax2.id,
                            'tax_amount_currency': 10.0,
                            'base_amount_currency': 50.0,
                        },
                    ],
                },
                {
                    'total_excluded_currency': -10.0,
                    'delta_total_excluded_currency': 0.0,
                    'taxes_data': [],
                },
            ],
            expected_base_amount=40.0,
            expected_tax_amount=10.0,
            expected_total_amount=50.0,
        )
        self._run_js_tests()

    def test_include_base_amount_in_aggregate_base_line_tax_details(self):
        """ Test that the tax amount from a tax that is affecting the base of subsequent taxes
        is correctly propagated in '_aggregate_base_line_tax_details'
        """
        AccountTax = self.env['account.tax']
        tax_20 = self.percent_tax(20, include_base_amount=True)
        tax_18 = self.percent_tax(18)
        document = self.populate_document(self.init_document(
            lines=[
                {'price_unit': 2000.0, 'quantity': 5, 'discount': 20.0, 'tax_ids': tax_20 + tax_18},
            ],
        ))
        AccountTax._add_tax_details(document['lines'], self.env.company)

        def tax_grouping_function(base_line, tax_data):
            if not tax_data:
                return None
            return {
                'amount': tax_data['tax'].amount,
            }

        aggregated_data = AccountTax._aggregate_base_line_tax_details(document['lines'][0], tax_grouping_function)
        expected_values = [{
            'base_amount': 8000.0,
            'base_amount_currency': 8000.0,
            'raw_base_amount': 8000.0,
            'raw_base_amount_currency': 8000.0,
            'raw_tax_amount': 1600.0,
            'raw_tax_amount_currency': 1600.0,
            'raw_total_excluded': 8000.0,
            'raw_total_excluded_currency': 8000.0,
            'target_base_amount': 8000.0,
            'target_base_amount_currency': 8000.0,
            'target_tax_amount': 1600.0,
            'target_tax_amount_currency': 1600.0,
            'target_total_excluded': 8000.0,
            'target_total_excluded_currency': 8000.0,
            'tax_amount': 1600.0,
            'tax_amount_currency': 1600.0,
            'total_excluded': 8000.0,
            'total_excluded_currency': 8000.0,
        }, {
            'base_amount': 9600.0,
            'base_amount_currency': 9600.0,
            'raw_base_amount': 9600.0,
            'raw_base_amount_currency': 9600.0,
            'raw_tax_amount': 1728.0,
            'raw_tax_amount_currency': 1728.0,
            'raw_total_excluded': 9600.0,
            'raw_total_excluded_currency': 9600.0,
            'target_base_amount': 9600.0,
            'target_base_amount_currency': 9600.0,
            'target_tax_amount': 1728.0,
            'target_tax_amount_currency': 1728.0,
            'target_total_excluded': 9600.0,
            'target_total_excluded_currency': 9600.0,
            'tax_amount': 1728.0,
            'tax_amount_currency': 1728.0,
            'total_excluded': 9600.0,
            'total_excluded_currency': 9600.0,
        }]
        for i, data in enumerate(aggregated_data.values()):
            for key in ('grouping_key', 'taxes_data'):
                data.pop(key)
            self.assertDictEqual(expected_values[i], data)

    def test_distribute_delta(self):
        AccountTax = self.env['account.tax']

        def distribute(delta, weights, rounding=0.01):
            return [round(part, 8) for part in AccountTax._distribute_delta(delta, weights, rounding=rounding)]

        # Nothing is distributed without weight or on null weights.
        self.assertEqual(distribute(0.03, []), [])
        self.assertEqual(distribute(15.0, [0, 0]), [0.0, 0.0])

        # The delta is rounded before being distributed.
        self.assertEqual(distribute(0.125, [1]), [0.13])

        # Nothing is rounded without rounding.
        self.assertEqual(distribute(1.0, [1, 2], rounding=None), [0.33333333, 0.66666667])

        # The remaining cent goes to the first weight in case of equal weights.
        self.assertEqual(distribute(0.10, [1, 1, 1]), [0.04, 0.03, 0.03])

        # 5 cents: shares are 0.5, 1.0 & 3.5 cents. The weights 1 & 7 have the same remainder: the biggest one wins.
        self.assertEqual(distribute(0.05, [1, 2, 7]), [0.0, 0.01, 0.04])

        # A share of 37799.9982 cents always gives 378.00, never moving a part by more than one cent from its share.
        self.assertEqual(distribute(1000.0, [377999982, 622000018]), [378.0, 622.0])

        # Every part has the sign of the delta, even when the weights compensate each other.
        self.assertEqual(distribute(0.01, [100.0, -99.99]), [0.01, 0.0])
        self.assertEqual(distribute(-0.03, [1, -2]), [-0.01, -0.02])

    def test_distribute_amount(self):
        AccountTax = self.env['account.tax']

        def distribute(amount, weights, rounding=0.01):
            return [round(part, 8) for part in AccountTax._distribute_amount(amount, weights, rounding=rounding)]

        # Nothing is distributed without weight or on null weights.
        self.assertEqual(distribute(0.03, []), [])
        self.assertEqual(distribute(15.0, [0]), [0.0])

        # Nothing is rounded without rounding.
        self.assertEqual(distribute(1.0, [1, 2], rounding=None), [0.33333333, 0.66666667])

        # The amount is split proportionally to the signed weights.
        self.assertEqual(distribute(0.10, [1, 2]), [0.03, 0.07])
        self.assertEqual(distribute(5.0, [12, -7]), [12.0, -7.0])
        self.assertEqual(distribute(1.0, [3, -1]), [1.5, -0.5])
        self.assertEqual(distribute(-1.0, [3, -1]), [-1.5, 0.5])

        # Without proportion to follow when the weights compensate each other, the amount goes to the weights having its sign.
        self.assertEqual(distribute(0.05, [5, -5]), [0.05, 0.0])
        self.assertEqual(distribute(-0.05, [5, -5]), [0.0, -0.05])

    def test_distribute_sum(self):
        AccountTax = self.env['account.tax']

        def distribute(amounts, weights=None, rounding=0.01):
            return [round(part, 8) for part in AccountTax._distribute_sum(amounts, weights=weights, rounding=rounding)]

        # The amounts are rounded globally.
        amounts = [1000.889310, 2094.345173, 13505.021035, 462.278621, 378.0, 2586.206801]
        self.assertEqual(distribute(amounts), [1000.89, 2094.34, 13505.02, 462.28, 378.0, 2586.21])

        # The total is distributed proportionally to the weights.
        self.assertEqual(distribute([0.13, -0.03], weights=[3, 7]), [0.03, 0.07])

        # Nothing is rounded without rounding.
        self.assertEqual(distribute([1.0, 0.0], weights=[1, 2], rounding=None), [0.33333333, 0.66666667])

        # The amounts having a positive weight are distributed on the positive weights and the amounts having a negative
        # weight on the negative ones.
        self.assertEqual(distribute([10.0, -4.0], weights=[6, -4]), [10.0, -4.0])
        self.assertEqual(distribute([10.0, -4.0], weights=[3, 7]), [1.8, 4.2])

        # The total is preserved when rounded to zero: 0.004 - 0.006 = -0.002 ≃ 0.00.
        self.assertEqual(distribute([0.004, -0.006]), [0.01, -0.01])

        # An amount having no weight to be distributed on goes to the weights having the opposite sign.
        self.assertEqual(distribute([0.3, -5.0], weights=[0, -5]), [0.0, -4.7])

    def test_distribute_properties(self):
        """ With rounding, the parts are rounded and sum up exactly to the rounded total.
        A refund (all signs reversed) gives exactly the opposite of the invoice.
        """
        AccountTax = self.env['account.tax']

        def assert_properties(parts, refund_parts, expected_total):
            for part in parts:
                self.assertAlmostEqual(part, float_round(part, precision_rounding=0.01))
            self.assertAlmostEqual(sum(parts), float_round(expected_total, precision_rounding=0.01))
            self.assertEqual([round(-part, 8) for part in refund_parts], [round(part, 8) for part in parts])

        cases = (
            (100.0, [33.33, 33.33, 33.34]),
            (0.07, [1, 1, 1, 1]),
            (0.02, [1, 3]),
            (0.05, [1, 2, 7]),
            (6.67, [5.5, -1.1, 2.2]),
            (-7.77, [-1, -2, -3]),
            (4.62, [11.55, -6.93]),
            (-1.0, [3, -1]),
            (0.05, [5, -5]),
            (0.01, [100.0, -99.99]),
        )
        for method in (AccountTax._distribute_delta, AccountTax._distribute_amount):
            for amount, weights in cases:
                with self.subTest(method=method.__name__, amount=amount, weights=weights):
                    assert_properties(
                        method(amount, weights, rounding=0.01),
                        method(-amount, [-weight for weight in weights], rounding=0.01),
                        amount,
                    )

        for amounts in (
            [1.005, 2.005, 3.005],
            [10.006, -5.003, 2.2049],
            [0.004, -0.006],
            [42.704, -42.706],
            [1000.889310, 2094.345173, 13505.021035, 462.278621, 378.0, 2586.206801],
        ):
            with self.subTest(method='_distribute_sum', amounts=amounts):
                assert_properties(
                    AccountTax._distribute_sum(amounts, rounding=0.01),
                    AccountTax._distribute_sum([-amount for amount in amounts], rounding=0.01),
                    sum(amounts),
                )

    def test_export_import_extra_tax_data(self):
        AccountTax = self.env['account.tax']

        tax = self.percent_tax(20)

        document = self.populate_document(self.init_document(lines=[
            {'price_unit': 10.0, 'tax_ids': tax},
            {'price_unit': 30.0},
        ]))
        document['lines'][0]['tax_details']['taxes_data'][0]['tax_amount_currency'] += 0.01
        document['lines'][1]['tax_details']['delta_total_excluded_currency'] += 0.01
        AccountTax._fix_base_lines_tax_details_on_manual_tax_amounts(document['lines'], self.env.company)

        self.assert_base_lines_tax_details(
            document=document,
            expected_base_lines_tax_details=[
                {
                    'total_excluded_currency': 10.0,
                    'delta_total_excluded_currency': 0.0,
                    'taxes_data': [
                        {
                            'tax_id': tax.id,
                            'base_amount_currency': 10.0,
                            'tax_amount_currency': 2.01,
                        },
                    ],
                },
                {
                    'total_excluded_currency': 30.01,
                    'delta_total_excluded_currency': 0.0,
                    'taxes_data': [],
                },
            ],
            expected_base_amount=40.01,
            expected_tax_amount=2.01,
            expected_total_amount=42.02,
        )

        document['lines'][0] = AccountTax._prepare_base_line_for_taxes_computation(
            document['lines'][0],
            price_unit=10.01,
            extra_tax_data=AccountTax._export_base_line_extra_tax_data(document['lines'][0]),
        )
        AccountTax._add_tax_details(document['lines'], self.env.company)

        self.assert_base_lines_tax_details(
            document=document,
            expected_base_lines_tax_details=[
                {
                    'total_excluded_currency': 10.01,
                    'delta_total_excluded_currency': 0.0,
                    'taxes_data': [
                        {
                            'tax_id': tax.id,
                            'base_amount_currency': 10.01,
                            'tax_amount_currency': 2.0,
                        },
                    ],
                },
                {
                    'total_excluded_currency': 30.01,
                    'delta_total_excluded_currency': 0.0,
                    'taxes_data': [],
                },
            ],
            expected_base_amount=40.02,
            expected_tax_amount=2.0,
            expected_total_amount=42.02,
        )

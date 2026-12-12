from odoo.tests import tagged

from odoo.addons.account.tests.common import TestTaxCommon


@tagged('post_install', '-at_install')
class TestTaxesBaseLinesTaxDetails(TestTaxCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.env.company.tax_calculation_rounding_method = 'round_globally'

    def test_dispatch_delta_on_base_lines(self):
        """ Make sure that the base line delta is dispatched evenly on base lines.
        Needed for BIS3 rule PEPPOL-EN16931-R120.
        """
        tax_21 = self.percent_tax(21.0)
        document = self.populate_document(self.init_document(
            lines=[
                {'price_unit': 10.04, 'discount': 10, 'tax_ids': tax_21},
            ] + [
                {'price_unit': 1.04, 'discount': 10, 'tax_ids': tax_21},
            ] * 10,
        ))

        line_1_expected_values = {
            'total_excluded': 9.04,
            'total_excluded_currency': 9.04,
            'total_included': 10.94,
            'total_included_currency': 10.94,
            'delta_total_excluded': 0.0,
            'delta_total_excluded_currency': 0.0,
            'manual_total_excluded': None,
            'manual_total_excluded_currency': None,
            'manual_tax_amounts': None,
            'taxes_data': [
                {
                    'tax_id': tax_21.id,
                    'tax_amount': 1.8699999999999999,
                    'tax_amount_currency': 1.8699999999999999,
                    'base_amount': 9.01,
                    'base_amount_currency': 9.01,
                }
            ],
        }
        line_2_expected_values = {
            'total_excluded': 0.94,
            'total_excluded_currency': 0.94,
            'total_included': 1.14,
            'total_included_currency': 1.14,
            'delta_total_excluded': 0.0,
            'delta_total_excluded_currency': 0.0,
            'manual_total_excluded': None,
            'manual_total_excluded_currency': None,
            'manual_tax_amounts': None,
            'taxes_data': [
                {
                    'tax_id': tax_21.id,
                    'tax_amount': 0.2,
                    'tax_amount_currency': 0.2,
                    'base_amount': 0.94,
                    'base_amount_currency': 0.94,
                }
            ],
        }

        expected_values = {
            'base_lines_tax_details': [
                {
                    **line_1_expected_values,
                    'delta_total_excluded': -0.03,
                    'delta_total_excluded_currency': -0.03,
                },
                {
                    **line_2_expected_values,
                    'delta_total_excluded': -0.01,
                    'delta_total_excluded_currency': -0.01,
                    'taxes_data': [
                        {
                            'tax_id': tax_21.id,
                            'tax_amount': 0.19,
                            'tax_amount_currency': 0.19,
                            'base_amount': 0.9299999999999999,
                            'base_amount_currency': 0.9299999999999999,
                        }
                    ],
                },
                line_2_expected_values,
                line_2_expected_values,
                line_2_expected_values,
                line_2_expected_values,
                line_2_expected_values,
                line_2_expected_values,
                line_2_expected_values,
                line_2_expected_values,
                line_2_expected_values,
            ]
        }

        self.assert_base_lines_tax_details(document, expected_values)
        self._run_js_tests()

    def test_dispatch_delta_on_net_zero_tax(self):
        """Check that the base line delta still is dispatched if net tax is zero."""
        def get_expected_values(base_values, tax):
            expected_tax_total = sum(values[2] for values in base_expected_values)
            self.assertTrue(
                tax.company_id.currency_id.is_zero(expected_tax_total),
                "Expected taxes should add up to zero.",
            )
            return {
                'base_lines_tax_details': [{
                    'delta_total_excluded': 0.0,
                    'delta_total_excluded_currency': 0.0,
                    'manual_tax_amounts': None,
                    'manual_total_excluded': None,
                    'manual_total_excluded_currency': None,
                    'taxes_data': [{
                        'base_amount': total_excluded,
                        'base_amount_currency': total_excluded,
                        'tax_amount': tax_amount,
                        'tax_amount_currency': tax_amount,
                        'tax_id': tax.id,
                    }],
                    'total_excluded': total_excluded,
                    'total_excluded_currency': total_excluded,
                    'total_included': total_included,
                    'total_included_currency': total_included,
                } for total_excluded, total_included, tax_amount in base_values],
            }

        with self.subTest("19.99% tax, 100% global discount"):
            tax_19_99 = self.percent_tax(19.99)
            lines_vals = [{
                'price_unit': price,
                'quantity': 1,
                'tax_ids': tax_19_99,
            } for price in (19.99, 19.99, -39.98)]
            document = self.populate_document(self.init_document(lines_vals))

            base_expected_values = [
            #   (total_excluded, total_included, tax_amount),
                (19.99, 23.99, 4.0),
                (19.99, 23.99, 4.0),
                (-39.98, -47.97, -8.0),
            ]
            expected_values = get_expected_values(base_expected_values, tax_19_99)
            self.assert_base_lines_tax_details(document, expected_values)
            self._run_js_tests()

        with self.subTest("7% tax, 30% line discount, 100% global discount"):
            tax_7 = self.percent_tax(7.0)
            lines_vals = [{
                'price_unit': price,
                'quantity': 4,
                'discount': 30,
                'tax_ids': tax_7,
            } for price in (1068, 46, 46, 298, 5)]
            lines_vals.append({'price_unit': -4096.4, 'tax_ids': tax_7})  # 100% discount
            document = self.populate_document(self.init_document(lines_vals))

            base_expected_values = [
            #   (total_excluded, total_included, tax_amount),
                (2990.4, 3199.73, 209.33),
                (128.8, 137.82000000000002, 9.02),
                (128.8, 137.82000000000002, 9.02),
                (834.4, 892.81, 58.41),
                (14.0, 14.98, 0.98),
                (-4096.4, -4383.15, -286.76),
            ]
            expected_values = get_expected_values(base_expected_values, tax_7)
            self.assert_base_lines_tax_details(document, expected_values)
            self._run_js_tests()

    def test_dispatch_delta_on_net_zero_total(self):
        """ Check that the base line delta is still dispatched when an untaxed line brings
        the raw total of the document to exactly zero (e.g. a gift card paying the whole order).
        """
        def get_expected_values(base_values, tax):
            return {
                'base_lines_tax_details': [{
                    'delta_total_excluded': delta,
                    'delta_total_excluded_currency': delta,
                    'manual_tax_amounts': None,
                    'manual_total_excluded': None,
                    'manual_total_excluded_currency': None,
                    'total_excluded': total_excluded,
                    'total_excluded_currency': total_excluded,
                    'total_included': total_included,
                    'total_included_currency': total_included,
                    'taxes_data': [{
                        'base_amount': base_amount,
                        'base_amount_currency': base_amount,
                        'tax_amount': tax_amount,
                        'tax_amount_currency': tax_amount,
                        'tax_id': tax.id,
                    }] if tax_amount is not None else [],
                } for total_excluded, total_included, delta, base_amount, tax_amount in base_values],
            }

        with self.subTest("20% tax price-included"):
            tax_20 = self.percent_tax(20.0, price_include_override='tax_included')
            lines_vals = [{
                'price_unit': 14.0,
                'tax_ids': tax_20,
            }] * 2
            lines_vals.append({'price_unit': -28.0})
            document = self.populate_document(self.init_document(lines_vals))

            base_expected_values = [
            #   (total_excluded, total_included, delta_total_excluded, base_amount, tax_amount),
                (11.67, 14.0, 0.0, 11.66, 2.34),
                (11.67, 14.0, 0.0, 11.67, 2.33),
                (-28.0, -28.0, -0.01, None, None),
            ]
            expected_values = get_expected_values(base_expected_values, tax_20)
            self.assert_base_lines_tax_details(document, expected_values)

        with self.subTest("10% tax price-excluded"):
            tax_10 = self.percent_tax(10.0)
            lines_vals = [{
                'price_unit': 1.125,
                'tax_ids': tax_10,
            }] * 2
            lines_vals.append({'price_unit': -2.25})
            document = self.populate_document(self.init_document(lines_vals))

            base_expected_values = [
            #   (total_excluded, total_included, delta_total_excluded, base_amount, tax_amount),
                (1.13, 1.24, 0.0, 1.1199999999999999, 0.12),
                (1.13, 1.24, 0.0, 1.13, 0.11),
                (-2.25, -2.25, -0.01, None, None),
            ]
            expected_values = get_expected_values(base_expected_values, tax_10)
            self.assert_base_lines_tax_details(document, expected_values)

        self._run_js_tests()

    def test_global_discount_raw_gross_total_excluded(self):
        """ Tests to ensure expected raw_gross_total_excluded is calculated
        correctly with both line discounts and global discounts
        """
        AccountTax = self.env['account.tax']
        company = self.env.company

        document = self.populate_document(self.init_document(lines=[
            {'price_unit': 100.0, 'quantity': 1.0, 'discount': 10.0},
            {'price_unit': -10.0, 'quantity': 1.0, 'special_type': 'global_discount'},
        ]))
        base_lines = document['lines']

        base_lines = AccountTax._dispatch_global_discount_lines(base_lines, company)
        AccountTax._squash_global_discount_lines(base_lines, company)
        AccountTax._add_and_round_raw_gross_total_excluded_and_discount(
            base_lines, company, account_discount_base_lines=True,
        )
        AccountTax._add_and_round_raw_gross_total_excluded_and_discount(
            base_lines, company, in_foreign_currency=False, account_discount_base_lines=True,
        )

        self.assertEqual(len(base_lines), 1)
        tax_details = base_lines[0]['tax_details']

        self.assertEqual(tax_details['raw_gross_total_excluded'], 100)
        self.assertEqual(tax_details['raw_gross_price_unit'], 100)
        self.assertEqual(tax_details['raw_discount_amount'], 20)

    def test_include_base_amount_in_aggregate_base_line_tax_details(self):
        """ Test that the tax amount from a tax that is affecting the base of subsequent taxes
        is correctly propagated in '_aggregate_base_line_tax_details'
        """
        AccountTax = self.env['account.tax']
        tax_20 = AccountTax.create({
            'name': 'tax_20',
            'sequence': -1,
            'amount_type': 'percent',
            'amount': 20,
            'include_base_amount': True,
        })
        tax_18 = AccountTax.create({
            'name': 'tax_18',
            'amount_type': 'percent',
            'amount': 18,
        })
        document = self.populate_document(self.init_document(
            lines=[
                {'price_unit': 2000.0, 'quantity': 5, 'discount': 20.0, 'tax_ids': tax_20 + tax_18},
            ],
        ))

        def tax_grouping_function(base_line, tax_data):
            if not tax_data:
                return None
            return {
                'amount': tax_data['tax'].amount,
            }

        aggregated_data = AccountTax._aggregate_base_line_tax_details(document['lines'][0], tax_grouping_function)
        expected_values = [{
            'grouping_key': {'amount': 20.0},
            'taxes_data': [{
                'base_amount': 8000.0,
                'base_amount_currency': 8000.0,
                'batch': tax_20,
                'group': AccountTax,
                'is_reverse_charge': False,
                'price_include': False,
                'raw_base_amount': 8000.0,
                'raw_base_amount_currency': 8000.0,
                'raw_tax_amount': 1600.0,
                'raw_tax_amount_currency': 1600.0,
                'tax': tax_20,
                'tax_amount': 1600.0,
                'tax_amount_currency': 1600.0,
                'taxes': tax_18,
            }],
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
            'grouping_key': {'amount': 18.0},
            'taxes_data': [{
                'base_amount': 9600.0,
                'base_amount_currency': 9600.0,
                'group': AccountTax,
                'is_reverse_charge': False,
                'batch': tax_18,
                'price_include': False,
                'raw_base_amount': 9600.0,
                'raw_base_amount_currency': 9600.0,
                'raw_tax_amount': 1728.0,
                'raw_tax_amount_currency': 1728.0,
                'tax': tax_18,
                'tax_amount': 1728.0,
                'tax_amount_currency': 1728.0,
                'taxes': AccountTax,
            }],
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
            self.assertDictEqual(expected_values[i], data)

    def test_base_line_fallback_currency(self):
        """ Test tax computation when base line dictionary has no currency. """
        self.env.company.tax_calculation_rounding_method = 'round_per_line'
        base_line = self.env['account.tax']._prepare_base_line_for_taxes_computation({
            'price_unit': 100.0,
            'quantity': 1.0,
            'tax_ids': self.percent_tax(21.0),
        })
        self.env['account.tax']._add_tax_details_in_base_line(base_line, self.env.company)
        self.assertEqual(base_line['currency_id'], self.env.company.currency_id)

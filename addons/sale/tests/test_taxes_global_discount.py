# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.test_taxes_global_discount import TestTaxesGlobalDiscount
from odoo.addons.sale.tests.common import TestTaxCommonSale


@tagged("post_install", "-at_install")
class TestTaxesGlobalDiscountSale(TestTaxCommonSale, TestTaxesGlobalDiscount):
    # -------------------------------------------------------------------------
    # GENERIC TAXES TEST SUITE
    # -------------------------------------------------------------------------

    _test_user_groups = None  # FIXME list needed groups

    def test_taxes_l10n_in_sale_orders(self):
        for (
            test_mode,
            document,
            soft_checking,
            amount_type,
            amount,
            expected_values,
        ) in self._test_taxes_l10n_in():
            with self.subTest(test_code=test_mode, amount=amount):
                sale_order = self.convert_document_to_sale_order(document)
                sale_order.action_confirm()
                self._apply_sale_order_discount(sale_order, amount_type, amount)
                self._assert_tax_totals_summary(
                    sale_order.tax_totals, expected_values, soft_checking=soft_checking
                )

    def test_taxes_l10n_br_sale_orders(self):
        for (
            test_mode,
            document,
            soft_checking,
            amount_type,
            amount,
            expected_values,
        ) in self._test_taxes_l10n_br():
            with self.subTest(test_code=test_mode, amount=amount):
                sale_order = self.convert_document_to_sale_order(document)
                sale_order.action_confirm()
                self._apply_sale_order_discount(sale_order, amount_type, amount)
                self._assert_tax_totals_summary(
                    sale_order.tax_totals, expected_values, soft_checking=soft_checking
                )

    def test_taxes_l10n_be_sale_orders(self):
        for (
            test_mode,
            document,
            soft_checking,
            amount_type,
            amount,
            expected_values,
        ) in self._test_taxes_l10n_be():
            with self.subTest(test_code=test_mode, amount=amount):
                sale_order = self.convert_document_to_sale_order(document)
                sale_order.action_confirm()
                self._apply_sale_order_discount(sale_order, amount_type, amount)
                self._assert_tax_totals_summary(
                    sale_order.tax_totals, expected_values, soft_checking=soft_checking
                )

    # -------------------------------------------------------------------------
    # SPECIFIC TESTS
    # -------------------------------------------------------------------------

    def test_global_discount_with_sol_discount(self):
        product = self.company_data["product_order_cost"]
        so = self._create_sale_order(
            order_line=[
                self._prepare_order_line(
                    name="line_1", product_id=product, price_unit=1000.0, discount=50.0
                ),
                self._prepare_order_line(name="line_2", product_id=product, price_unit=2000.0),
            ]
        )
        self.assertRecordValues(
            so, [{"amount_untaxed": 2500.0, "amount_tax": 0.0, "amount_total": 2500.0}]
        )

        # Put a discount of 30% on all SO lines.
        wizard = self._apply_sale_order_discount(so, "all", 30)

        self.assertRecordValues(
            so.order_line,
            [{"name": "line_1", "discount": 30.0}, {"name": "line_2", "discount": 30.0}],
        )
        self.assertRecordValues(
            so, [{"amount_untaxed": 2100.0, "amount_tax": 0.0, "amount_total": 2100.0}]
        )

        # Use the same wizard to clear the discount.
        wizard.discount_percentage = 0.0
        wizard.action_apply_discount()

        self.assertRecordValues(
            so.order_line,
            [{"name": "line_1", "discount": 0.0}, {"name": "line_2", "discount": 0.0}],
        )
        self.assertRecordValues(
            so, [{"amount_untaxed": 3000.0, "amount_tax": 0.0, "amount_total": 3000.0}]
        )

        # Try to put a percentage higher than 100%.
        with self.assertRaises(ValidationError):
            wizard.discount_percentage = 110.0

    def test_cumulative_global_discounts(self):
        product = self.company_data["product_order_cost"]
        so = self._create_sale_order_one_line(name="line_1", product_id=product, price_unit=2000.0)
        self.assertRecordValues(
            so, [{"amount_untaxed": 2000.0, "amount_tax": 0.0, "amount_total": 2000.0}]
        )

        # Put a discount of 25%.
        wizard = self._apply_sale_order_discount(so, "percent", 25)

        self.assertRecordValues(so.order_line, [{"price_unit": 2000.0}, {"price_unit": -500.0}])
        self.assertRecordValues(
            so, [{"amount_untaxed": 1500.0, "amount_tax": 0.0, "amount_total": 1500.0}]
        )

        # Put another discount of 10%.
        wizard.discount_percentage = 0.10
        wizard.action_apply_discount()

        self.assertRecordValues(
            so.order_line, [{"price_unit": 2000.0}, {"price_unit": -500.0}, {"price_unit": -150.0}]
        )
        self.assertRecordValues(
            so, [{"amount_untaxed": 1350.0, "amount_tax": 0.0, "amount_total": 1350.0}]
        )

    def test_unit_price_sync_in_global_discount_with_distributed_rounding(self):
        """
        Test that the unit price is based on the final subtotal when the subtotal is adapted
        by a tax rounding in a global discount.
        """
        self.env.company.tax_calculation_rounding_method = 'round_globally'
        tax_18 = self.percent_tax(18.0)
        tax_0_a = self.percent_tax(0.0)
        tax_0_b = self.percent_tax(0.0)
        product_a = self._create_product(list_price=370.475, taxes_id=tax_18)
        product_b = self._create_product(list_price=55.088433, taxes_id=tax_0_a)
        product_c = self._create_product(list_price=43.490868, taxes_id=tax_0_b)

        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [
                Command.create({'product_id': product_a.id}),
                Command.create({'product_id': product_b.id}),
                Command.create({'product_id': product_c.id}),
            ],
        })
        so.action_confirm()

        # Put a global discount of 40%
        wizard = self.env['sale.order.discount'].create({
            'sale_order_id': so.id,
            'discount_type': 'so_discount',
            'discount_percentage': 0.4,
        })
        wizard.action_apply_discount()

        self.assertRecordValues(so, [{
            'amount_untaxed': 281.43,
            'amount_tax': 40.01,
            'amount_total': 321.44,
        }])
        self.assertRecordValues(so.order_line, [
            {'tax_ids': tax_18.ids, 'product_uom_qty': 1.0, 'price_unit': 370.475, 'price_subtotal': 370.48},
            {'tax_ids': tax_0_a.ids, 'product_uom_qty': 1.0, 'price_unit': 55.088433, 'price_subtotal': 55.09},
            {'tax_ids': tax_0_b.ids, 'product_uom_qty': 1.0, 'price_unit': 43.490868, 'price_subtotal': 43.49},
            {'tax_ids': tax_18.ids, 'product_uom_qty': 1.0, 'price_unit': -148.18000000000004, 'price_subtotal': -148.18},
            {'tax_ids': tax_0_a.ids, 'product_uom_qty': 1.0, 'price_unit': -22.035373200000002, 'price_subtotal': -22.04},
            {'tax_ids': tax_0_b.ids, 'product_uom_qty': 1.0, 'price_unit': -17.3963472, 'price_subtotal': -17.40},
        ])

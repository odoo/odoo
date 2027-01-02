# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import tagged

from odoo.addons.sale.tests.common import TestSaleCommon


@tagged("post_install", "-at_install")
class TestSaleOrderCashRounding(TestSaleCommon):
    def _create_cash_rounding(self, **values):
        return self.env["account.cash.rounding"].create({
            "name": "Round up to 0.05",
            "rounding": 0.05,
            "strategy": "add_invoice_line",
            "rounding_method": "UP",
            "profit_account_id": self.company_data["default_account_revenue"].id,
            "loss_account_id": self.company_data["default_account_expense"].id,
            **values,
        })

    def _create_order(self, price_unit=10.03, taxes=None, **values):
        return self.env["sale.order"].create({
            "partner_id": self.partner_a.id,
            "order_line": [
                Command.create({
                    "product_id": self.company_data["product_order_no"].id,
                    "price_unit": price_unit,
                    "tax_ids": taxes and taxes.ids,
                })
            ],
            **values,
        })

    def test_quotation_gets_cash_rounding_matching_its_currency_and_invoice_address(self):
        tag = self.env["res.partner.category"].create({"name": "Pays in cash"})
        self.partner_b.category_id = tag
        cash_rounding = self._create_cash_rounding(
            currency_ids=self.env.company.currency_id.ids, partner_category_ids=tag.ids
        )
        order = self._create_order(partner_invoice_id=self.partner_b.id)
        self.assertEqual(order.cash_rounding_id, cash_rounding)

    def test_confirmed_order_cash_rounding_is_not_recomputed(self):
        order = self._create_order()
        order.action_confirm()
        self._create_cash_rounding(currency_ids=self.env.company.currency_id.ids)
        order.partner_invoice_id = self.partner_b
        self.assertFalse(order.cash_rounding_id)

    def test_invoice_selects_own_cash_rounding_when_order_has_none(self):
        cash_rounding = self._create_cash_rounding(currency_ids=self.env.company.currency_id.ids)
        order = self._create_order(cash_rounding_id=False)
        order.action_confirm()
        invoice = order._create_invoices()
        self.assertEqual(invoice.invoice_cash_rounding_id, cash_rounding)

    def test_invoice_total_equals_order_total(self):
        for strategy in ("add_invoice_line", "biggest_tax"):
            with self.subTest(strategy=strategy):
                cash_rounding = self._create_cash_rounding(strategy=strategy)
                order = self._create_order(
                    price_unit=8.72, taxes=self.tax_sale_a, cash_rounding_id=cash_rounding.id
                )
                order.action_confirm()
                invoice = order._create_invoices()
                self.assertEqual(invoice.amount_total, order.amount_total)

    def test_invoiced_order_has_nothing_left_to_pay(self):
        for strategy in ("add_invoice_line", "biggest_tax"):
            with self.subTest(strategy=strategy):
                cash_rounding = self._create_cash_rounding(strategy=strategy)
                order = self._create_order(
                    price_unit=8.72, taxes=self.tax_sale_a, cash_rounding_id=cash_rounding.id
                )
                order.action_confirm()
                order._create_invoices().action_post()
                self.assertEqual(order.amount_unpaid, 0.0)

    def test_order_invoiced_in_parts_has_nothing_left_to_pay(self):
        order = self._create_order(
            cash_rounding_id=self._create_cash_rounding(rounding_method="HALF-UP").id,
            order_line=[
                Command.create({
                    "product_id": self.company_data["product_delivery_no"].id,
                    "product_uom_qty": 2,
                    "price_unit": 5.02,
                })
            ],
        )
        order.action_confirm()
        for _i in range(2):
            order.order_line.qty_delivered += 1
            order._create_invoices().action_post()
        self.assertEqual(order.amount_unpaid, 0.0)

    def test_amount_to_invoice_includes_cash_rounding(self):
        order = self._create_order(cash_rounding_id=self._create_cash_rounding().id)
        order.action_confirm()
        self.assertEqual(order.amount_to_invoice, order.amount_total)

    def test_amount_invoiced_includes_cash_rounding(self):
        order = self._create_order(cash_rounding_id=self._create_cash_rounding().id)
        order.action_confirm()
        order._create_invoices().action_post()
        self.assertEqual(order.amount_invoiced, order.amount_total)

    def test_salesman_can_list_cash_roundings(self):
        cash_rounding = self._create_cash_rounding()
        salesman = self.company_data["default_user_salesman"]
        dropdown_values = (
            self
            .env["account.cash.rounding"]
            .with_user(salesman)
            .get_dropdown_values(company_id=self.env.company.id)
        )
        self.assertIn(cash_rounding.id, [record["id"] for record in dropdown_values["records"]])

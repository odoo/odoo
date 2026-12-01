# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.sale.tests.common import TestSaleCommon


@tagged("post_install", "-at_install")
class TestDeliveryAccount(TestSaleCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.carrier = cls.env["delivery.carrier"].create({
            "name": "Test Carrier",
            "delivery_type": "in_house",
            "fixed_price": 10.0,
        })
        revenue_account = cls.company_data["default_account_revenue"]
        cls.delivery_account = cls.copy_account(revenue_account, {"name": "Delivery Income"})

    def _invoice_delivery_line(self, **order_values):
        order = self.env["sale.order"].create({
            "partner_id": self.partner_a.id,
            "order_line": [Command.create({"product_id": self.product_a.id})],
            **order_values,
        })
        order.set_delivery_line(self.carrier, 10.0)
        order.action_confirm()
        invoice = order._create_invoices()
        return invoice.invoice_line_ids.filtered(lambda line: line.sale_line_ids.is_delivery)

    def test_delivery_line_invoiced_on_configured_account(self):
        self.env.company.delivery_account_id = self.delivery_account
        invoice_line = self._invoice_delivery_line()
        self.assertEqual(invoice_line.account_id, self.delivery_account)

        new_account = self.copy_account(self.delivery_account, {"name": "New Delivery Income"})
        self.env.company.delivery_account_id = new_account
        self.assertEqual(self._invoice_delivery_line().account_id, new_account)
        # Existing invoice lines keep their account.
        self.assertEqual(invoice_line.account_id, self.delivery_account)

    def test_delivery_account_mapped_by_fiscal_position(self):
        mapped_account = self.copy_account(self.delivery_account, {"name": "Export Delivery"})
        fiscal_position = self.env["account.fiscal.position"].create({
            "name": "Export",
            "account_ids": [
                Command.create({
                    "account_src_id": self.delivery_account.id,
                    "account_dest_id": mapped_account.id,
                }),
            ],
        })
        self.env.company.delivery_account_id = self.delivery_account

        invoice_line = self._invoice_delivery_line(fiscal_position_id=fiscal_position.id)
        self.assertEqual(invoice_line.account_id, mapped_account)

from datetime import timedelta
from freezegun import freeze_time
from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.equipment_operations_management.tests.test_execution import (
    TestEquipmentExecution,
)


@tagged("post_install", "-at_install")
class TestEquipmentCommercial(TestEquipmentExecution, AccountTestInvoicingCommon):
    def _approved_billable_log(self):
        order, log = self._running_order_log()
        with freeze_time(self.start):
            log.action_start()
        with freeze_time(self.start + timedelta(hours=2)):
            log.action_finish()
            log.action_submit()
        log = log.with_user(self.env.user)
        log.action_approve()
        service = self.env["product.product"].create(
            {
                "name": "Forklift Hourly Service",
                "type": "service",
                "invoice_policy": "order",
                "uom_id": self.env.ref("uom.product_uom_hour").id,
                "list_price": 100,
                "taxes_id": [Command.clear()],
                "property_account_income_id": self.company_data[
                    "default_account_revenue"
                ].id,
            }
        )
        log.write({"service_product_id": service.id, "billing_basis": "operating"})
        return order, log

    def test_invoice_once_from_approved_hours(self):
        order, log = self._approved_billable_log()
        customer = self.env["res.partner"].create({"name": "External Customer"})
        order.request_id._workflow_write({"customer_id": customer.id})
        first = log.action_prepare_sale()
        self.assertEqual(first["res_id"], log.action_prepare_sale()["res_id"])
        line = log.sale_line_ids
        self.assertEqual(line.product_uom_qty, 2)
        line.order_id.action_confirm()
        invoice = line.order_id._create_invoices()
        self.assertEqual(len(invoice), 1)
        invoice.action_post()
        source = invoice.invoice_line_ids.filtered(
            lambda l: l.equipment_operation_equipment_id
        )
        self.assertEqual(source.equipment_operation_equipment_id, self.equipment)
        self.assertEqual(source.equipment_operation_order_id, order)
        self.assertEqual(source.price_subtotal, 200)
        dashboard = self.env["equipment.operation.dashboard"].create(
            {
                "equipment_id": self.equipment.id,
                "date_from": invoice.invoice_date,
                "date_to": invoice.invoice_date,
            }
        )
        self.assertEqual(dashboard.posted_external_revenue, 200)
        with self.assertRaises(UserError):
            line.order_id._create_invoices()
        with self.assertRaises(UserError):
            line.product_uom_qty = 3

    def test_internal_operations_do_not_create_external_revenue(self):
        order, log = self._approved_billable_log()
        with self.assertRaises(UserError):
            log.action_prepare_sale()

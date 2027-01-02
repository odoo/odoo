import json
from lxml import etree

from odoo import Command
from odoo.exceptions import AccessError, UserError

from .finance_common import FinanceCase


class TestControllerUat(FinanceCase):
    def setUp(self):
        super().setUp()
        groups = [self.env.ref("portauth_odoo.group_portauth_controller").id,
                  self.env.ref("account.group_account_invoice").id]
        self.controller = self.env["res.users"].create({
            "name": "UAT Controller", "login": "uat-controller-" + self.__class__.__name__.lower(),
            "group_ids": [Command.set(groups)],
        })
        self.bill = self.scenario.bill
        self.bill.action_post()
        self.refusal = self.env["portauth.decision"].create({
            "name": "uat-refusal-" + self.__class__.__name__, "idempotency_key": "uat-key-" + self.__class__.__name__,
            "presenter_id": "agent:uat-payments", "operation": "vendor_payment:register",
            "resource": f"/vendor-bills/{self.bill.id}/payments", "request_fingerprint": "uat-fingerprint",
            "chain_json": json.dumps(["signed-root", "procurement-child", "payments-child"]),
            "issuers_json": json.dumps(["root", "procurement", "payments"]),
            "permissions_json": json.dumps(["vendor_payment:register"]), "context_json": "{}",
            "verdict": "deny", "failing_constraint": "amount", "engine_audit_id": "uat-deny-audit",
            "engine_response_json": "{}", "final_outcome": "denied",
        })

    def test_controller_executes_human_payment_and_links_it_to_refusal(self):
        action = self.refusal.with_user(self.controller).action_begin_controller_resolution()
        self.assertEqual(action["res_model"], "account.move")
        resolution = self.refusal.resolution_ids
        self.assertEqual(len(resolution), 1)
        self.assertEqual(resolution.controller_id, self.controller)

        journal = self.env["account.journal"].browse(self.scenario.binding["journal_ids"]["BNK1"])
        wizard = self.env["account.payment.register"].with_user(self.controller).with_context(
            active_model="account.move", active_ids=self.bill.ids).create(
                {"journal_id": journal.id, "amount": self.bill.amount_total})
        wizard.action_create_payments()
        payment = self.bill._get_reconciled_payments()[:1]
        self.assertTrue(payment)
        self.assertEqual(payment.create_uid, self.controller)

        resolution.with_user(self.controller).write({"payment_id": payment.id})
        resolution.with_user(self.controller).action_complete()
        self.assertEqual(resolution.state, "completed")
        self.assertEqual(resolution.refusal_id, self.refusal)
        self.assertEqual(resolution.payment_id.create_uid, self.controller)
        self.assertEqual(self.refusal.verdict, "deny")
        exported = self.refusal.with_user(self.controller)._audit_package_record()
        self.assertEqual(exported["credential_chain"], ["signed-root", "procurement-child", "payments-child"])
        self.assertEqual(exported["controller_resolutions"][0]["payment_id"], payment.id)

    def test_resolution_cannot_be_created_without_controller_or_refusal(self):
        with self.assertRaises(AccessError):
            self.env["portauth.controller.resolution"].with_user(self.billing_user).create({
                "refusal_id": self.refusal.id, "bill_id": self.bill.id, "reason": "no controller"})
        with self.assertRaises(AccessError):
            self.refusal.with_user(self.billing_user).action_begin_controller_resolution()

    def test_controller_cannot_mark_resolution_complete_without_validation(self):
        self.refusal.with_user(self.controller).action_begin_controller_resolution()
        resolution = self.refusal.resolution_ids
        with self.assertRaises(AccessError):
            resolution.with_user(self.controller).write({"state": "completed"})

    def test_controller_procurement_change_is_linked_without_changing_agent_refusal(self):
        procurement_refusal = self.env["portauth.decision"].create({
            "name": "uat-procurement-refusal-" + self.__class__.__name__,
            "idempotency_key": "uat-procurement-key-" + self.__class__.__name__,
            "presenter_id": "agent:buyer-procurement", "operation": "purchase_order:write_line",
            "resource": "/purchase-orders/%s/lines/%s" % (self.scenario.po.name, self.scenario.line.id),
            "request_fingerprint": "uat-procurement-fingerprint", "chain_json": json.dumps(["signed-root"]),
            "issuers_json": json.dumps(["buyer-issuer"]),
            "permissions_json": json.dumps(["purchase_order:write_line"]),
            "context_json": json.dumps({"vendorRef": "V-VENDOR", "authorizationContext": {
                "poId": self.scenario.po.name, "lineId": str(self.scenario.line.id)}}),
            "verdict": "deny", "failing_constraint": "amount", "engine_audit_id": "uat-procurement-deny-audit",
            "engine_response_json": "{}", "final_outcome": "denied",
        })
        with self.assertRaises(AccessError):
            self.env["portauth.controller.procurement.resolution"].with_user(self.billing_user).create({
                "refusal_id": procurement_refusal.id, "reason": "not a Controller"})

        action = procurement_refusal.with_user(self.controller).action_begin_controller_resolution()
        self.assertEqual(action["res_model"], "portauth.controller.procurement.resolution")
        resolution = procurement_refusal.procurement_resolution_ids
        self.assertEqual(resolution.controller_id, self.controller)
        self.assertEqual(resolution.purchase_line_id, self.scenario.line)
        self.bill.button_draft()
        open_order = resolution.with_user(self.controller).action_open_purchase_order()
        self.assertEqual(open_order["res_id"], self.scenario.po.id)
        self.assertFalse(self.scenario.line.portauth_has_posted_bill)
        order_view = self.env["purchase.order"].with_user(self.controller).get_view(view_type="form")["arch"]
        order_view_xml = etree.fromstring(order_view.encode())
        prices = order_view_xml.xpath(".//field[@name='order_line']//field[@name='price_unit']")
        self.assertTrue(any(price.get("readonly") == "state != 'draft' or portauth_has_posted_bill"
                            for price in prices))

        self.scenario.line.with_user(self.controller).write({
            "product_id": self.scenario.binding["substitute_product_id"], "price_unit": 52.45})
        resolution.with_user(self.controller).action_complete()
        self.assertEqual(resolution.state, "completed")
        self.assertEqual(resolution.resulting_product_id.id, self.scenario.binding["substitute_product_id"])
        self.assertEqual(resolution.refusal_id, procurement_refusal)
        self.assertEqual(procurement_refusal.verdict, "deny")
        exported = procurement_refusal.with_user(self.controller)._audit_package_record()
        self.assertEqual(exported["controller_procurement_resolutions"][0]["login"], self.controller.login)
        self.assertEqual(exported["controller_procurement_resolutions"][0]["resulting_unit_price"], 52.45)
        action = procurement_refusal.with_user(self.controller).action_export_audit_package()
        attachment_id = int(action["url"].split("/web/content/")[1].split("?")[0])
        attachment = self.env["ir.attachment"].sudo().browse(attachment_id)
        package = json.loads(attachment.raw)
        exported_resolution = package["records"][0]["controller_procurement_resolutions"][0]
        self.assertEqual(exported_resolution["login"], self.controller.login)
        self.assertEqual(exported_resolution["resulting_unit_price"], 52.45)

    def test_controller_cannot_reopen_price_edit_for_a_posted_bill(self):
        procurement_refusal = self.env["portauth.decision"].create({
            "name": "uat-posted-bill-refusal-" + self.__class__.__name__,
            "idempotency_key": "uat-posted-bill-key-" + self.__class__.__name__,
            "presenter_id": "agent:buyer-procurement", "operation": "purchase_order:write_line",
            "resource": "/purchase-orders/%s/lines/%s" % (self.scenario.po.name, self.scenario.line.id),
            "request_fingerprint": "uat-posted-bill-fingerprint", "chain_json": json.dumps(["signed-root"]),
            "issuers_json": json.dumps(["buyer-issuer"]),
            "permissions_json": json.dumps(["purchase_order:write_line"]),
            "context_json": json.dumps({"vendorRef": "V-VENDOR", "authorizationContext": {
                "poId": self.scenario.po.name, "lineId": str(self.scenario.line.id)}}),
            "verdict": "deny", "failing_constraint": "amount", "engine_audit_id": "uat-posted-bill-audit",
            "engine_response_json": "{}", "final_outcome": "denied",
        })
        procurement_refusal.with_user(self.controller).action_begin_controller_resolution()
        resolution = procurement_refusal.procurement_resolution_ids
        self.assertTrue(self.scenario.line.portauth_has_posted_bill)
        with self.assertRaises(UserError):
            resolution.with_user(self.controller).action_open_purchase_order()

    def test_auditor_can_download_checklist_package(self):
        action = self.refusal.with_user(self.controller).action_export_audit_package()
        self.assertIn("/web/content/", action["url"])
        attachment_id = int(action["url"].split("/web/content/")[1].split("?")[0])
        attachment = self.env["ir.attachment"].browse(attachment_id)
        payload = json.loads(attachment.raw)
        self.assertEqual(payload["format"], "portauth-audit-checklist-v1")
        self.assertEqual(payload["records"][0]["engine_audit_id"], "uat-deny-audit")
        self.assertEqual(len(payload["records"][0]["credential_chain"]), 3)

    def test_auditor_can_read_linked_controller_followup_but_cannot_change_it(self):
        self.refusal.with_user(self.controller).action_begin_controller_resolution()
        payment_resolution = self.refusal.resolution_ids

        procurement_refusal = self.env["portauth.decision"].create({
            "name": "uat-auditor-procurement-refusal-" + self.__class__.__name__,
            "idempotency_key": "uat-auditor-procurement-key-" + self.__class__.__name__,
            "presenter_id": "agent:buyer-procurement", "operation": "purchase_order:write_line",
            "resource": "/purchase-orders/%s/lines/%s" % (self.scenario.po.name, self.scenario.line.id),
            "request_fingerprint": "uat-auditor-procurement-fingerprint", "chain_json": json.dumps(["signed-root"]),
            "issuers_json": json.dumps(["buyer-issuer"]),
            "permissions_json": json.dumps(["purchase_order:write_line"]),
            "context_json": json.dumps({"vendorRef": "V-VENDOR", "authorizationContext": {
                "poId": self.scenario.po.name, "lineId": str(self.scenario.line.id)}}),
            "verdict": "deny", "failing_constraint": "amount", "engine_audit_id": "uat-auditor-procurement-deny",
            "engine_response_json": "{}", "final_outcome": "denied",
        })
        procurement_refusal.with_user(self.controller).action_begin_controller_resolution()
        procurement_resolution = procurement_refusal.procurement_resolution_ids

        auditor = self.env["res.users"].create({
            "name": "UAT Auditor", "login": "uat-auditor-controller-links-" + self.__class__.__name__.lower(),
            "group_ids": [Command.set([self.env.ref("portauth_odoo.group_portauth_auditor").id])],
        })
        visible_payment = self.refusal.with_user(auditor).resolution_ids
        visible_procurement = procurement_refusal.with_user(auditor).procurement_resolution_ids
        self.assertEqual(visible_payment, payment_resolution)
        self.assertEqual(visible_procurement, procurement_resolution)
        self.assertEqual(visible_procurement.controller_id, self.controller)

        with self.assertRaises(AccessError):
            visible_procurement.with_user(auditor).write({"reason": "tampered"})
        with self.assertRaises(AccessError):
            self.env["portauth.controller.procurement.resolution"].with_user(auditor).create({
                "refusal_id": procurement_refusal.id, "reason": "not a Controller"})

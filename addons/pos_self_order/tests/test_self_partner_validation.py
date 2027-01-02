
import json
from unittest.mock import patch
from uuid import uuid4

import odoo.tests

from odoo import Command
from odoo.addons.pos_self_order.tests.self_order_common_test import SelfOrderCommonTest


class SelfPartnerValidationChecks:
    SELF_ORDERING_MODE = None

    def setUp(self):
        super().setUp()
        self.pos_config.write({"self_ordering_mode": self.SELF_ORDERING_MODE})
        self.pos_config.open_ui()
        self.pos_config.current_session_id.set_opening_control(0, "")
        self.existing_partner = self.env["res.partner"].create({
            "name": "Demo",
            "email": "demo@example.com",
        })

    def test_validate_partner_creates_and_signs_a_new_partner(self):
        signed = self._validate_partner()
        self.assertIsInstance(signed, str)
        self.assertIn("-", signed)

        partner = self.env["res.partner"].browse(int(signed.split("-")[0]))
        self.assertTrue(partner.exists())
        self.assertEqual(partner.name, "User Self")
        self.assertEqual(partner.company_id, self.pos_config.company_id)
        self.assertEqual(self._resolve(signed), partner)

    def test_validate_partner_accepts_a_previously_signed_token(self):
        signed = self._validate_partner()
        partner_id = int(signed.split("-")[0])

        echoed = self._validate_partner(partner_id=signed)
        self.assertEqual(echoed, signed)
        self.assertEqual(self.env["res.partner"].search_count([("name", "=", "User Self")]), 1)
        self.assertTrue(self.env["res.partner"].browse(partner_id).exists())

    def test_validate_partner_ignores_a_raw_partner_id(self):
        before = set(self.env["res.partner"].search([]).ids)
        signed = self._validate_partner(partner_id=str(self.existing_partner.id))
        new_id = int(signed.split("-")[0])
        self.assertNotEqual(new_id, self.existing_partner.id)
        self.assertNotIn(new_id, before)

    def test_validate_partner_ignores_an_integer_partner_id(self):
        signed = self._validate_partner(partner_id=self.existing_partner.id)
        self.assertNotEqual(int(signed.split("-")[0]), self.existing_partner.id)

    def test_validate_partner_ignores_a_forged_signature(self):
        forged = f"{self.existing_partner.id}-{'0' * 64}"
        self.assertFalse(self._resolve(forged))

        signed = self._validate_partner(partner_id=forged)
        self.assertNotEqual(int(signed.split("-")[0]), self.existing_partner.id)

    def test_resolve_rejects_a_token_signed_for_another_partner(self):
        signed = self._validate_partner()
        signature = signed.split("-", 1)[1]
        tampered = f"{self.existing_partner.id}-{signature}"
        self.assertFalse(self._resolve(tampered))

    def test_resolve_rejects_malformed_tokens(self):
        for value in (False, "", "abc-def", "-", "42", 42):
            self.assertFalse(self._resolve(value), value)

    def test_token_is_scoped_to_the_config(self):
        other_config = self.pos_config.copy({
            "payment_method_ids": [Command.set(self.bank_payment_method.ids)],
        })
        signed = self._validate_partner()
        self.assertTrue(self._resolve(signed))
        self.assertFalse(self._resolve(signed, pos_config=other_config))

    def test_process_order_drops_an_unauthorized_partner(self):
        order = self._process_order(partner_id=str(self.existing_partner.id))
        self.assertFalse(order.partner_id)

    def test_process_order_drops_a_forged_partner_token(self):
        order = self._process_order(partner_id=f"{self.existing_partner.id}-{'0' * 64}")
        self.assertFalse(order.partner_id)

    def test_process_order_drops_an_integer_partner(self):
        order = self._process_order(partner_id=self.existing_partner.id)
        self.assertFalse(order.partner_id)

    def test_process_order_links_a_validated_partner(self):
        signed = self._validate_partner()
        expected = self.env["res.partner"].browse(int(signed.split("-")[0]))
        order = self._process_order(partner_id=signed)
        self.assertEqual(order.partner_id, expected)

    def test_process_order_without_partner(self):
        order = self._process_order()
        self.assertFalse(order.partner_id)

    def test_payment_result_notification_does_not_send_the_partner(self):
        order = self._process_order(partner_id=self._validate_partner())
        self.assertTrue(order.partner_id)
        with patch.object(self.env.registry["pos.config"], "_notify") as notify:
            order._send_payment_result("Success")
        name, payload = notify.call_args.args
        self.assertEqual(name, "PAYMENT_STATUS")
        notified_order = payload["data"]["pos.order"][0]
        self.assertEqual(notified_order["id"], order.id)
        self.assertNotIn("partner_id", notified_order)

    # Helpers
    def _rpc(self, url, params):
        response = self.url_open(
            url,
            data=json.dumps({
                "jsonrpc": "2.0",
                "method": "call",
                "id": str(uuid4()),
                "params": params,
            }),
            headers={"Content-Type": "application/json"},
        )
        response.raise_for_status()
        return response.json()

    def _validate_partner(self, **overrides):
        params = {
            "access_token": self.pos_config.access_token,
            "name": "User Self",
            "phone": "+3212345678",
            "email": "user.self@example.com",
            "street": "1 Test Street",
            "zip": "1000",
            "city": "Bxl",
            "country_id": self.env.ref("base.be").id,
        }
        params.update(overrides)
        result = self._rpc("/pos-self-order/validate-partner", params)
        self.assertNotIn("error", result, result.get("error"))
        return result["result"]["res.partner"][0]["id"]

    def _resolve(self, signed, pos_config=None):
        return self.env["pos.order"]._get_self_partner_from_token(pos_config or self.pos_config, signed)

    def _process_order(self, partner_id=None):
        order = {
            "config_id": self.pos_config.id,
            "session_id": self.pos_config.current_session_id.id,
            "state": "draft",
            "preset_id": self.out_preset.id,
            "amount_total": 0,
            "amount_tax": 0,
            "amount_paid": 0,
            "amount_return": 0,
            "lines": [],
            "tracking_number": None,
            "uuid": str(uuid4()),
        }
        if partner_id is not None:
            order["partner_id"] = partner_id

        result = self._rpc(f"/pos-self-order/process-order/{self.SELF_ORDERING_MODE}", {
            "access_token": self.pos_config.access_token,
            "order": order,
            "table_identifier": None,
        })
        self.assertNotIn("error", result, result.get("error"))
        order_id = result["result"]["pos.order"][0]["id"]
        return self.env["pos.order"].browse(order_id)


@odoo.tests.tagged("post_install", "-at_install")
class TestSelfPartnerValidationMobile(SelfPartnerValidationChecks, SelfOrderCommonTest):
    SELF_ORDERING_MODE = "mobile"


@odoo.tests.tagged("post_install", "-at_install")
class TestSelfPartnerValidationKiosk(SelfPartnerValidationChecks, SelfOrderCommonTest):
    SELF_ORDERING_MODE = "kiosk"


@odoo.tests.tagged("post_install", "-at_install")
class TestSelfPartnerTableMate(SelfOrderCommonTest):
    """Pay after meal: anyone with the table's QR code gets the table's draft orders
    (/pos-self-order/get-user-data), but only the customer who proved the order is theirs
    (its access token) gets its customer's signed id, a proof of identity."""

    def setUp(self):
        super().setUp()
        self.pos_config.write({
            "self_ordering_mode": "mobile",
            "self_ordering_service_mode": "table",
            "self_ordering_pay_after": "meal",
        })
        self.pos_config.with_user(self.pos_user).open_ui()
        self.pos_config.current_session_id.set_opening_control(0, "")
        self.customer = self.env["res.partner"].create({"name": "Table Customer"})
        self.signed_customer = self.env["pos.order"]._get_signed_self_partner_id(self.pos_config, self.customer.id)
        self.order = self.process_self_order(
            [{"product": self.cola}], table=self.pos_table_1, partner_id=self.signed_customer,
        )
        self.assertEqual(self.order.partner_id, self.customer)

    def _get_user_data(self, order_access_tokens):
        return self.make_jsonrpc_request("/pos-self-order/get-user-data", {
            "access_token": self.pos_config.access_token,
            "order_access_tokens": order_access_tokens,
            "table_identifier": self.pos_table_1.identifier,
        })

    def test_order_found_by_its_table_only_has_no_signed_partner(self):
        result = self._get_user_data([])
        self.assertEqual([(o["id"], o["partner_id"]) for o in result["pos.order"]], [(self.order.id, False)])
        self.assertNotIn(self.signed_customer, json.dumps(result))

    def test_order_found_by_its_access_token_has_its_signed_partner(self):
        result = self._get_user_data([{"access_token": self.order.access_token}])
        self.assertEqual([(o["id"], o["partner_id"]) for o in result["pos.order"]], [(self.order.id, self.signed_customer)])

    def test_table_mate_updating_the_order_keeps_its_customer(self):
        """The table mate sends the order back without its customer's signed id."""
        order_data = self._create_order_data([{"product": self.fanta}], table=self.pos_table_1)
        order_data["order"].update({"id": self.order.id, "uuid": self.order.uuid, "partner_id": False})
        result = self.make_request_to_controller("/pos-self-order/process-order/mobile", order_data)
        self.assertEqual(result["pos.order"][0]["id"], self.order.id)
        self.assertEqual(self.order.partner_id, self.customer)
        self.assertIn(self.fanta, self.order.lines.product_id)

    def test_table_mate_cannot_set_an_unsigned_customer(self):
        other = self.env["res.partner"].create({"name": "Someone Else"})
        order_data = self._create_order_data([{"product": self.fanta}], table=self.pos_table_1)
        order_data["order"].update({"id": self.order.id, "uuid": self.order.uuid, "partner_id": str(other.id)})
        self.make_request_to_controller("/pos-self-order/process-order/mobile", order_data)
        self.assertEqual(self.order.partner_id, self.customer)

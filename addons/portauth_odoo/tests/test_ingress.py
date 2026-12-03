from odoo.addons.portauth_odoo import ingress
from odoo.addons.portauth_odoo.chain_header import decode_chain, encode_chain
from odoo.addons.portauth_odoo.ingress import MAX_HEADER_BYTES

from . import common
from odoo.addons.portauth_odoo import guard
from odoo.addons.portauth_odoo.portauth_chain.authorization import AuthorizationResult


class TestHumanTraffic(common.IngressCase):
    def test_human_write_without_headers_succeeds(self):
        response = self.call(self.human_key, "purchase.order.line", "write", self.write_body(51.0))
        self.assertEqual(response.status_code, 200, response.text)
        self.line.invalidate_recordset()
        self.assertEqual(self.line.price_unit, 51.0)

    def test_human_write_with_chain_is_ignored(self):
        response = self.call(self.human_key, "purchase.order.line", "write", self.write_body(52.0),
                             chain=self.valid_chain(), key="k-1")
        self.assertEqual(response.status_code, 200, response.text)
        self.line.invalidate_recordset()
        self.assertEqual(self.line.price_unit, 52.0)


class TestAgentIngress(common.IngressCase):
    def refuse_writes_recorder(self):
        """Replace purchase.order.line.write with a recorder; returns the list of calls it saw."""
        calls = []

        def recorder(records, *args, **kwargs):
            calls.append(args)
            return True

        self.patch(self.registry["purchase.order.line"], "write", recorder)
        return calls

    def assert_refused(self, response, fragment, write_calls):
        self.assertEqual(response.status_code, 403, response.text)
        body = response.json()
        self.assertEqual(body["name"], "odoo.exceptions.AccessError")
        self.assertTrue(body["message"].startswith("PortAuth ingress: "), body["message"])
        self.assertIn(fragment, body["message"])
        self.assertEqual(write_calls, [], "the write method ran before the refusal")
        self.line.invalidate_recordset()
        self.assertEqual(self.line.price_unit, 50.0)

    def agent_write(self, chain=None, key=None):
        return self.call(self.agent_key, "purchase.order.line", "write", self.write_body(53.0),
                         chain=chain, key=key)

    def agent_read(self, chain=None, key=None):
        body = {"domain": [["id", "=", self.line.id]], "fields": ["price_unit"]}
        return self.call(self.agent_key, "purchase.order.line", "search_read", body, chain=chain, key=key)

    def test_agent_write_missing_chain_is_refused(self):
        write_calls = self.refuse_writes_recorder()
        self.assert_refused(self.agent_write(key="k-1"), "X-PortAuth-Chain missing", write_calls)

    def test_agent_write_missing_key_is_refused(self):
        write_calls = self.refuse_writes_recorder()
        self.assert_refused(self.agent_write(chain=self.valid_chain()), "Idempotency-Key missing", write_calls)

    def test_agent_write_non_base64url_chain_is_refused(self):
        write_calls = self.refuse_writes_recorder()
        self.assert_refused(self.agent_write(chain="not*base64url", key="k-1"), "not base64url", write_calls)

    def test_agent_write_oversized_chain_is_refused(self):
        oversized = encode_chain(["a" * (MAX_HEADER_BYTES * 3 // 4 - 4)]) + "A"
        self.assertEqual(len(oversized), MAX_HEADER_BYTES + 1)
        write_calls = self.refuse_writes_recorder()
        self.assert_refused(self.agent_write(chain=oversized, key="k-1"), "exceeds 32768 bytes", write_calls)

    def test_agent_read_without_headers_passes(self):
        response = self.agent_read()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()[0]["price_unit"], 50.0)

    def test_agent_read_with_garbage_headers_passes(self):
        response = self.agent_read(chain="not*base64url", key="k 1")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()[0]["price_unit"], 50.0)

    def test_agent_unknown_model_is_404_not_403(self):
        response = self.call(self.agent_key, "no.such.model", "write", {"ids": [1], "vals": {}})
        self.assertEqual(response.status_code, 404, response.text)

    def test_agent_write_with_valid_headers_reaches_odoo(self):
        # Ingress is tested independently of the verifier's policy result.
        self.patch(guard, "authorize", lambda **kw: AuthorizationResult(True, "audit-ingress"))
        response = self.agent_write(chain=self.valid_chain(), key="k-1")
        self.assertEqual(response.status_code, 200, response.text)
        self.line.invalidate_recordset()
        self.assertEqual(self.line.price_unit, 53.0)

    def test_admin_is_not_an_agent(self):
        admin_key = self._generate_api_key(self.env.ref("base.user_admin"))
        response = self.call(admin_key, "purchase.order.line", "write", self.write_body(54.0))
        self.assertEqual(response.status_code, 200, response.text)


class TestProtectedMethodsReadHeaders(common.IngressCase):
    def test_current_returns_sent_headers_inside_each_protected_method(self):
        calls = [
            ("purchase.order.line", "write", self.write_body(54.0)),
            ("account.move", "action_post", {"ids": []}),
            ("account.payment.register", "action_create_payments", {"ids": []}),
        ]
        for model, method, body in calls:
            with self.subTest(model=model, method=method):
                seen = []

                def recorder(records, *args, **kwargs):
                    seen.append(ingress.current())
                    return True

                self.patch(self.registry[model], method, recorder)
                response = self.call(self.agent_key, model, method, body,
                                     chain=self.valid_chain(), key="k-42")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(len(seen), 1)
                self.assertEqual(seen[0].chain, tuple(decode_chain(self.valid_chain())))
                self.assertEqual(seen[0].raw_chain, self.valid_chain())
                self.assertEqual(seen[0].idempotency_key, self.idempotency_key("k-42"))

    def test_current_is_none_outside_a_request(self):
        self.assertIsNone(ingress.current())


class TestOtherRoutes(common.IngressCase):
    def test_legacy_jsonrpc_cannot_bypass_line_guard(self):
        response = self.url_open("/jsonrpc", json={
            "jsonrpc": "2.0", "method": "call", "id": 1,
            "params": {"service": "object", "method": "execute_kw", "args": [
                self.env.cr.dbname, self.agent.id, self.agent_key, "purchase.order.line", "write",
                [[self.line.id], {"price_unit": 56.0}]]}})
        self.assertEqual(response.json()["error"]["data"]["name"], "odoo.exceptions.AccessError")
        self.line.invalidate_recordset()
        self.assertEqual(self.line.price_unit, 50.0)

    def web_client_write(self, login, price):
        self.authenticate(login, "portauth-test")
        response = self.url_open(
            "/web/dataset/call_kw/purchase.order.line/write",
            json={"jsonrpc": "2.0", "method": "call", "params": {
                "model": "purchase.order.line", "method": "write",
                "args": [[self.line.id], {"price_unit": price}], "kwargs": {}}},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIs(response.json()["result"], True)
        self.line.invalidate_recordset()
        self.assertEqual(self.line.price_unit, price)

    def test_web_client_route_is_untouched(self):
        self.web_client_write("portauth-human", 55.0)

    def test_model_guard_refuses_agent_on_web_client_route(self):
        """The model guard closes the W4 route gap for PO line writes."""
        self.authenticate("portauth-agent", "portauth-test")
        response = self.url_open(
            "/web/dataset/call_kw/purchase.order.line/write",
            json={"jsonrpc": "2.0", "method": "call", "params": {
                "model": "purchase.order.line", "method": "write",
                "args": [[self.line.id], {"price_unit": 56.0}], "kwargs": {}}},
        )
        self.assertEqual(response.json()["error"]["data"]["name"], "odoo.exceptions.AccessError")
        self.line.invalidate_recordset()
        self.assertEqual(self.line.price_unit, 50.0)

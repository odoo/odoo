import io
import json
import os
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged
from odoo.addons.portauth_odoo import guard, ingress

from odoo.addons.portauth_odoo.portauth_chain.authorization import AuthorizationResult


@tagged("post_install", "-at_install")
class TestAuthorizationGuard(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.actor = cls.env["res.users"].create({
            "name": "Guard test agent", "login": "guard-test-agent",
            "portauth_agent_id": "agent:buyer-procurement",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id,
                                  cls.env.ref("portauth_odoo.group_portauth_agent").id])],
        })
        cls.headers = ingress.PortAuthHeaders(("root.jwt", "child.jwt"), "encoded-chain", "attempt-42")

    def setUp(self):
        super().setUp()
        self.headers = ingress.PortAuthHeaders(
            self.headers.chain, self.headers.raw_chain,
            f"guard:{self._testMethodName}:{uuid.uuid4().hex}",
        )

    def tearDown(self):
        prefix = f"guard:{self._testMethodName}:"
        with self.env.registry.cursor() as cr:
            cr.execute("DELETE FROM portauth_decision WHERE idempotency_key LIKE %s", [prefix + "%"])
            cr.commit()
        super().tearDown()

    def call_guard(self):
        with patch.object(ingress, "current", return_value=self.headers):
            return guard.require_authorized(self.env(user=self.actor.id), "purchase_order:write_line", "/po/1",
                                            {"amount": 52.45})

    def test_trusted_identity_and_bounded_timeout(self):
        with patch.object(guard, "authorize", return_value=AuthorizationResult(True, "audit-1")) as verifier:
            self.assertEqual(self.call_guard().decision_id, "audit-1")
        verifier.assert_called_once()
        args = verifier.call_args.kwargs
        self.assertEqual(args["timeout"], guard.VERIFIER_TIMEOUT)
        self.assertEqual(args["presenter_id"], "agent:buyer-procurement")
        self.assertEqual(args["credentials"], self.headers.chain)
        self.assertEqual(args["idempotency_key"], self.headers.idempotency_key)

    def test_timeout_raises_access_error_without_retry(self):
        with patch("odoo.addons.portauth_odoo.portauth_chain.authorization.request.urlopen",
                   side_effect=TimeoutError()) as transport:
            with self.assertRaisesRegex(AccessError, "decision_id=unavailable.*verifier_unavailable"):
                self.call_guard()
        transport.assert_called_once()
        self.assertEqual(transport.call_args.kwargs["timeout"], guard.VERIFIER_TIMEOUT)

    def test_connection_refused_raises_access_error_without_retry(self):
        with patch("odoo.addons.portauth_odoo.portauth_chain.authorization.request.urlopen",
                   side_effect=URLError("refused")) as transport:
            with self.assertRaisesRegex(AccessError, "verifier_unavailable"):
                self.call_guard()
        transport.assert_called_once()

    def test_real_stalled_http_response_times_out(self):
        release = Event()

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.end_headers()
                release.wait(guard.VERIFIER_TIMEOUT + 2)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        start = time.monotonic()
        try:
            with patch.dict(os.environ, {"PORTAUTH_ENGINE_URL": f"http://127.0.0.1:{server.server_port}"}):
                with self.assertRaisesRegex(AccessError, "verifier_unavailable"):
                    self.call_guard()
            elapsed = time.monotonic() - start
            self.assertGreaterEqual(elapsed, guard.VERIFIER_TIMEOUT - 0.2)
            self.assertLess(elapsed, guard.VERIFIER_TIMEOUT + 2)
        finally:
            release.set()
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()

    def test_engine_failures_and_bad_responses_raise_access_error(self):
        cases = [
            io.BytesIO(b'{"decision":"deny","auditRecordId":"audit-deny","error":"permission_denied"}'),
            io.BytesIO(b'{"decision":"allow","auditRecordId":"audit-bad","error":"signature_invalid"}'),
            io.BytesIO(b"not JSON"),
            HTTPError("http://engine/evaluate", 422, "bad", {}, io.BytesIO(json.dumps({
                "decision": "deny", "auditRecordId": "audit-invalid", "error": "signature_invalid"}).encode())),
            HTTPError("http://engine/evaluate", 500, "bad", {}, io.BytesIO(b"server error")),
        ]
        for response in cases:
            with self.subTest(response=type(response).__name__):
                opener = Mock(side_effect=response) if isinstance(response, Exception) else Mock(return_value=response)
                with patch("odoo.addons.portauth_odoo.portauth_chain.authorization.request.urlopen", opener):
                    with self.assertRaises(AccessError):
                        self.call_guard()

    def test_missing_ingress_or_identity_denies_without_verifier(self):
        with patch.object(guard, "authorize") as verifier, patch.object(ingress, "current", return_value=None):
            with self.assertRaisesRegex(AccessError, "ingress_missing"):
                guard.require_authorized(self.env, "purchase_order:write_line", "/po/1", {})
            verifier.assert_not_called()
        self.actor.portauth_agent_id = False
        with patch.object(guard, "authorize") as verifier:
            with self.assertRaisesRegex(AccessError, "agent_identity_missing"):
                self.call_guard()
            verifier.assert_not_called()

    def test_agent_cannot_modify_trusted_identity(self):
        with self.assertRaises(AccessError):
            self.actor.with_user(self.actor).write({"portauth_agent_id": "agent:buyer-coordinator"})
        self.assertEqual(self.actor.portauth_agent_id, "agent:buyer-procurement")

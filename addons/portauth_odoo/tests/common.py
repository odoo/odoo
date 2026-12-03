from odoo.addons.portauth_odoo.chain_header import encode_chain
from odoo.tests import HttpCase, tagged
import base64
import json
import hashlib
import uuid
from datetime import datetime, timezone

from odoo.addons.portauth_odoo.portauth_chain.profiles import AGENTS, AuthorizationContext, d1_claims, root_claims

TEST_PASSWORD = "portauth-test"


@tagged("post_install", "-at_install")
class IngressCase(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.line = cls.env.ref("portauth_odoo.purchase_order_line_standard_keyboard")
        cls.agent = cls._create_user("portauth-agent", agent=True)
        cls.agent.portauth_agent_id = AGENTS["procurement"]
        cls.human = cls._create_user("portauth-human", agent=False)
        cls.agent_key = cls._generate_api_key(cls.agent)
        cls.human_key = cls._generate_api_key(cls.human)

    def setUp(self):
        super().setUp()
        self._evidence_namespace = uuid.uuid4().hex[:12]

    def tearDown(self):
        prefix = f"test:{self._evidence_namespace}:"
        with self.env.registry.cursor() as cr:
            cr.execute("DELETE FROM portauth_decision WHERE idempotency_key LIKE %s", [prefix + "%"])
            cr.commit()
        super().tearDown()

    @classmethod
    def _create_user(cls, login, agent):
        group_xml_ids = ["base.group_user", "purchase.group_purchase_user"]
        if agent:
            group_xml_ids.append("portauth_odoo.group_portauth_agent")
        return cls.env["res.users"].create({
            "name": login,
            "login": login,
            "password": TEST_PASSWORD,
            "group_ids": [(6, 0, [cls.env.ref(xml_id).id for xml_id in group_xml_ids])],
        })

    @classmethod
    def _generate_api_key(cls, user):
        return cls.env["res.users.apikeys"].with_user(user).sudo()._generate(None, "ingress test", None)

    def call(self, api_key, model, method, body, chain=None, key=None):
        headers = {
            "Authorization": f"bearer {api_key}",
            "X-Odoo-Database": self.env.cr.dbname,
            "Content-Type": "application/json",
        }
        if chain is not None:
            headers["X-PortAuth-Chain"] = chain
        if key is not None:
            headers["Idempotency-Key"] = self.idempotency_key(key)
        return self.url_open(f"/json/2/{model}/{method}", json=body, headers=headers)

    def idempotency_key(self, key):
        test_id = hashlib.sha256(self._testMethodName.encode()).hexdigest()[:8]
        return f"test:{self._evidence_namespace}:{test_id}:{key}"

    def valid_chain(self):
        if hasattr(self, "_profile_chain"):
            return self._profile_chain
        now = datetime.now(timezone.utc)
        ctx = AuthorizationContext(self.line.order_id.name, str(self.line.id), 50.0, self.line.currency_id.name)
        root = root_claims(ctx, now)
        tokens = []
        for claims in (root, d1_claims(root, now, product_id=self.env.ref(
                "portauth_odoo.product_ergonomic_keyboard").id)):
            payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
            tokens.append(f"header.{payload}.signature")
        self._profile_chain = encode_chain(tokens)
        return self._profile_chain

    def write_body(self, price):
        return {"ids": [self.line.id], "vals": {"price_unit": price}}

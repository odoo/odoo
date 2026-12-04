"""Server-boundary tests; native Spreadsheet rendering is tested separately."""

import copy
import json

from werkzeug.exceptions import Forbidden

from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


DASHBOARD_KEYS = (
    "executive", "sales", "collections", "inventory", "warehouse",
    "procurement", "profitability",
)


def native_sources(snapshot):
    """Yield independently queried grains, including ORM chart sources."""
    for source in snapshot.get("pivots", {}).values():
        yield source
    for source in snapshot.get("lists", {}).values():
        yield source
    for sheet in snapshot.get("sheets", []):
        for figure in sheet.get("figures", []):
            chart = figure.get("data", {})
            if chart.get("type", "").startswith("odoo_"):
                yield chart["searchParams"]


@tagged("post_install", "-at_install")
class TestEnterpriseIntelligenceDashboard(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("ar_001")
        cls.company_a = cls.env.company
        cls.company_b = cls.env["res.company"].create({
            "name": "EID isolation test company",
            "currency_id": cls.company_a.currency_id.id,
        })
        cls.reader = new_test_user(
            cls.env, login="eid_executive_test",
            groups="base.group_user,enterprise_intelligence_dashboard.group_eid_executive",
            company_id=cls.company_a.id,
            company_ids=[Command.set((cls.company_a | cls.company_b).ids)],
        )
        # A native dashboard manager can ordinarily read all dashboards. The
        # EID role gate must also reject this user, not just hide a menu.
        cls.dashboard_manager = new_test_user(
            cls.env, login="eid_unauthorized_manager",
            groups="base.group_user,spreadsheet_dashboard.group_dashboard_manager",
            company_id=cls.company_a.id,
        )

    def dashboard(self, key="executive"):
        return self.env.ref(
            "enterprise_intelligence_dashboard.eid_dashboard_" + key,
        )

    def serialized(self, dashboard, company=None, lang="en_US"):
        company = company or self.company_a
        return json.loads(
            dashboard.with_user(self.reader).with_context(
                # Deliberately allow both companies to test the narrower EID
                # scope rather than relying only on Odoo's allowed companies.
                allowed_company_ids=[company.id] + [
                    c.id for c in self.company_a | self.company_b if c != company
                ],
                lang=lang,
            )._get_serialized_readonly_dashboard(),
        )

    def assert_scoped(self, snapshot, company):
        sources = list(native_sources(snapshot))
        self.assertTrue(sources, "EID workbooks must query live native data")
        for source in sources:
            with self.subTest(source=source.get("model"), company=company.id):
                terms = [list(term) if isinstance(term, tuple) else term for term in source["domain"]]
                self.assertIn(["company_id", "=", company.id], terms)
                self.assertEqual(source["context"]["allowed_company_ids"], company.ids)

    def test_all_live_sources_scope_to_current_company(self):
        for key in DASHBOARD_KEYS:
            for company in self.company_a | self.company_b:
                with self.subTest(dashboard=key, company=company.name):
                    result = self.serialized(self.dashboard(key), company=company)
                    self.assert_scoped(result["snapshot"], company)
                    self.assertFalse(result["is_sample"])

    def test_scope_covers_pivots_lists_and_orm_charts(self):
        original_domain = [["company_id", "=", self.company_b.id]]
        fixture = {
            "pivots": {"p": {"model": "sale.order", "domain": original_domain}},
            "lists": {"l": {"model": "account.payment", "domain": []}},
            "sheets": [{"figures": [{"data": {
                "type": "odoo_bar",
                "metaData": {"resModel": "stock.picking"},
                "searchParams": {"domain": [], "context": {
                    "allowed_company_ids": [self.company_b.id],
                }},
            }}]}],
        }
        scoped = self.dashboard().with_company(self.company_a)._eid_scope_snapshot(copy.deepcopy(fixture))
        self.assert_scoped(scoped, self.company_a)
        # An existing restrictive domain must be preserved and ANDed; replacing
        # it with a broader company-only query would silently broaden scope.
        self.assertIn(("company_id", "=", self.company_b.id), scoped["pivots"]["p"]["domain"])

    def test_dynamic_markers_resolve_without_mutating_input(self):
        fixture = {"sheets": [{"cells": {"A1": {
            "content": "__EID_TODAY__",
        }, "A2": {"content": "__EID_COMPANY__"}, "A3": {
            "content": "__EID_CURRENCY__",
        }}}], "lists": {"l": {"model": "account.move.line", "domain": [
            ["date_maturity", "<", "__EID_TODAY__"],
        ]}}}
        dashboard = self.dashboard().with_company(self.company_a)
        scoped = dashboard._eid_scope_snapshot(fixture)
        self.assertEqual(fixture["sheets"][0]["cells"]["A1"]["content"], "__EID_TODAY__")
        cells = scoped["sheets"][0]["cells"]
        self.assertEqual(cells["A1"]["content"], fields.Date.context_today(dashboard).isoformat())
        self.assertEqual(cells["A2"]["content"], self.company_a.name)
        self.assertEqual(cells["A3"]["content"], self.company_a.currency_id.name)
        self.assertNotIn("__EID_TODAY__", json.dumps(scoped))

    def test_every_template_resolves_markers_and_has_no_sample_fallback(self):
        for key in DASHBOARD_KEYS:
            with self.subTest(dashboard=key):
                dashboard = self.dashboard(key)
                self.assertFalse(dashboard.sample_dashboard_file_path)
                payload = self.serialized(dashboard)
                self.assertFalse(payload["is_sample"])
                self.assertNotIn("__EID_", json.dumps(payload["snapshot"]))

    def test_arabic_template_is_selected_at_request_time(self):
        dashboard = self.dashboard()
        arabic = self.serialized(dashboard, lang="ar_001")["snapshot"]
        english = self.serialized(dashboard, lang="en_US")["snapshot"]
        self.assertNotEqual(arabic["sheets"][0]["name"], english["sheets"][0]["name"])
        self.assertTrue(any(
            "\u0600" <= char <= "\u06ff"
            for char in json.dumps(arabic, ensure_ascii=False)
        ))
        self.assertEqual(
            {p["formulaId"] for p in arabic.get("pivots", {}).values()},
            {p["formulaId"] for p in english.get("pivots", {}).values()},
        )

    def test_native_dashboard_manager_cannot_bypass_eid_role(self):
        dashboard = self.dashboard().with_user(self.dashboard_manager)
        with self.assertRaises(AccessError):
            dashboard._get_serialized_readonly_dashboard()

    def test_rejects_sample_fallback_configuration(self):
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.dashboard().write({"sample_dashboard_file_path": "not_a_real_demo.json"})

    def test_rejects_unknown_or_companyless_sources(self):
        for model in ("no.such.eid.model", "res.currency"):
            with self.subTest(model=model), self.assertRaises(ValidationError):
                self.dashboard()._eid_scope_snapshot({
                    "pivots": {"p": {"model": model, "domain": []}},
                })

    def test_public_snapshot_share_is_disabled(self):
        with self.assertRaises(AccessError):
            self.env["spreadsheet.dashboard.share"].create({
                "dashboard_id": self.dashboard().id,
            })

    def create_foreign_dashboard(self):
        group = self.env["spreadsheet.dashboard.group"].create({"name": "EID foreign share fixture"})
        return self.env["spreadsheet.dashboard"].create({
            "name": "Foreign dashboard share fixture",
            "dashboard_group_id": group.id,
        })

    def test_foreign_share_cannot_be_reassigned_to_eid(self):
        native = self.create_foreign_dashboard()
        share = self.env["spreadsheet.dashboard.share"].create({"dashboard_id": native.id})
        with self.assertRaises(AccessError):
            share.write({"dashboard_id": self.dashboard().id})
        self.assertEqual(share.dashboard_id, native)

    def test_legacy_eid_share_cannot_be_served(self):
        native = self.create_foreign_dashboard()
        share = self.env["spreadsheet.dashboard.share"].create({"dashboard_id": native.id})
        # Simulate a pre-fix share which bypassed the new create/write checks.
        # Serving must reject it even for a correct token and a native admin.
        self.env.cr.execute(
            "UPDATE spreadsheet_dashboard_share SET dashboard_id = %s WHERE id = %s",
            [self.dashboard().id, share.id],
        )
        share.invalidate_recordset(["dashboard_id"])
        with self.assertRaises(Forbidden):
            share._check_dashboard_access(share.access_token)

    def test_foreign_share_regular_writes_and_serving_remain_native(self):
        native = self.create_foreign_dashboard()
        share = self.env["spreadsheet.dashboard.share"].create({"dashboard_id": native.id})
        share.write({"access_token": "eid-foreign-share-new-token"})
        self.assertEqual(share.access_token, "eid-foreign-share-new-token")
        self.assertIsNone(share._check_dashboard_access(share.access_token))

    def test_dashboard_manager_cannot_clear_eid_identity_metadata(self):
        dashboard = self.dashboard().with_user(self.dashboard_manager)
        for field in ("eid_dashboard_key", "eid_required_group_xmlid"):
            with self.subTest(field=field), self.assertRaises(AccessError):
                dashboard.write({field: False})
        self.assertEqual(self.dashboard().eid_dashboard_key, "executive")

    def test_copied_eid_dashboard_preserves_identity_and_role_gate(self):
        original = self.dashboard()
        for creator, strip_identity in (
            (original, False),
            (original, True),
            (original.with_user(self.dashboard_manager), True),
        ):
            defaults = {"name": "EID protected copy fixture"}
            if strip_identity:
                defaults.update({"eid_dashboard_key": False, "eid_required_group_xmlid": False})
            with self.subTest(uid=creator.env.uid, strip_identity=strip_identity):
                copied = creator.copy(defaults)
                self.assertEqual(copied.eid_dashboard_key, original.eid_dashboard_key)
                self.assertEqual(copied.eid_required_group_xmlid, original.eid_required_group_xmlid)
                self.assertEqual(copied.group_ids, original.group_ids)
                with self.assertRaises(AccessError):
                    copied.with_user(self.dashboard_manager)._get_serialized_readonly_dashboard()
                self.assert_scoped(self.serialized(copied)["snapshot"], self.company_a)

    def test_live_pivots_and_chart_queries_use_valid_native_fields(self):
        """Actually execute each query under a non-superuser business role.

        This is a compatibility smoke check on the test database, not an
        accounting reconciliation or representative-data performance test.
        """
        def assert_chain(model, chain):
            parts = chain.split(".")
            for index, part in enumerate(parts):
                self.assertIn(part, model._fields, f"{model._name}.{chain}")
                field = model._fields[part]
                if index < len(parts) - 1:
                    self.assertTrue(field.relational, chain)
                    model = model.env[field.comodel_name]

        for key in DASHBOARD_KEYS:
            snapshot = self.serialized(self.dashboard(key))["snapshot"]
            for pivot in snapshot.get("pivots", {}).values():
                with self.subTest(dashboard=key, pivot=pivot["formulaId"]):
                    model = self.env[pivot["model"]].with_user(self.reader).with_context(pivot["context"])
                    for match in pivot.get("fieldMatching", {}).values():
                        assert_chain(model, match["chain"])
                    groupby = [row["fieldName"] for row in pivot["rows"] + pivot["columns"]]
                    aggregates = [
                        "__count" if measure["fieldName"] == "__count"
                        else measure["fieldName"] + ":" + measure.get("aggregator", "sum")
                        for measure in pivot["measures"]
                    ]
                    rows = model._read_group(pivot["domain"], groupby, aggregates, limit=5)
                    self.assertIsInstance(rows, list)
            for sheet in snapshot["sheets"]:
                for figure in sheet.get("figures", []):
                    chart = figure.get("data", {})
                    if not chart.get("type", "").startswith("odoo_"):
                        continue
                    with self.subTest(dashboard=key, chart=figure["id"]):
                        meta, search = chart["metaData"], chart["searchParams"]
                        model = self.env[meta["resModel"]].with_user(self.reader).with_context(search["context"])
                        for match in chart.get("fieldMatching", {}).values():
                            assert_chain(model, match["chain"])
                        measure = meta["measure"]
                        aggregate = "__count" if measure == "__count" else measure + ":sum"
                        rows = model._read_group(search["domain"], search["groupBy"], [aggregate], limit=5)
                        self.assertIsInstance(rows, list)

    def test_confirmed_sales_reconcile_and_exclude_other_company(self):
        """Reconcile nonzero real order totals through the serialized source.

        A shared partner/product intentionally prevents a partner/product rule
        from accidentally masking missing company isolation.
        """
        partner = self.env["res.partner"].create({"name": "EID sales reconciliation customer"})
        product = self.env["product.product"].create({
            "name": "EID reconciliation service",
            "type": "service",
            "invoice_policy": "order",
            "company_id": False,
            "taxes_id": [Command.clear()],
            "supplier_taxes_id": [Command.clear()],
        })
        pricelist = self.env["product.pricelist"].create({
            "name": "EID shared reconciliation pricelist",
            "currency_id": self.company_a.currency_id.id,
            "company_id": False,
        })
        expected = {}
        for company, quantity, unit_price, discount in (
            (self.company_a, 3, 100, 10),
            (self.company_b, 5, 220, 0),
        ):
            order = self.env["sale.order"].with_company(company).create({
                "partner_id": partner.id,
                "company_id": company.id,
                "pricelist_id": pricelist.id,
                "user_id": self.reader.id,
                "order_line": [Command.create({
                    "product_id": product.id,
                    "product_uom_qty": quantity,
                    "price_unit": unit_price,
                    "discount": discount,
                    "tax_ids": [Command.clear()],
                })],
            })
            order.action_confirm()
            self.assertEqual(order.state, "sale")
            expected[company.id] = quantity * unit_price * (1 - discount / 100)
            self.assertAlmostEqual(order.amount_untaxed, expected[company.id], places=2)

        # sale.report is a SQL view without ORM dependencies on this fixture's
        # newly written order/line fields. A normal frontend RPC reads after
        # commit; explicitly flush before querying it inside one transaction.
        self.env.flush_all()
        self.assertNotEqual(expected[self.company_a.id], expected[self.company_b.id])
        for company in self.company_a | self.company_b:
            with self.subTest(company=company.name):
                snapshot = self.serialized(self.dashboard("sales"), company=company)["snapshot"]
                pivot = next(
                    source for source in snapshot["pivots"].values()
                    if source["model"] == "sale.report" and source["formulaId"] == "1"
                )
                report = self.env["sale.report"].with_user(self.reader).with_context(pivot["context"])
                # Isolate this test's shared customer while retaining the
                # complete native source domain and its injected company term.
                domain = pivot["domain"] + [["partner_id", "=", partner.id]]
                [(actual,)] = report._read_group(domain, [], ["price_subtotal:sum"])
                self.assertAlmostEqual(actual, expected[company.id], places=2)
                self.assertNotAlmostEqual(actual, sum(expected.values()), places=2)

    def test_foreign_native_dashboard_remains_unchanged(self):
        group = self.env["spreadsheet.dashboard.group"].create({"name": "EID foreign test"})
        native = self.env["spreadsheet.dashboard"].create({
            "name": "Foreign native dashboard",
            "dashboard_group_id": group.id,
        })
        fixture = copy.deepcopy(self.serialized(self.dashboard("sales"))["snapshot"])
        fixture["sheets"][0]["cells"]["A1"] = "__EID_TODAY__"
        for source in fixture["pivots"].values():
            source["domain"] = []
        native.spreadsheet_data = json.dumps(fixture)
        payload = json.loads(native._get_serialized_readonly_dashboard())
        self.assertTrue(all(not p["domain"] for p in payload["snapshot"]["pivots"].values()))
        self.assertEqual(payload["snapshot"]["sheets"][0]["cells"]["A1"], "__EID_TODAY__")
        # Foreign sharing also retains native behavior.
        share = self.env["spreadsheet.dashboard.share"].create({"dashboard_id": native.id})
        self.assertEqual(share.dashboard_id, native)

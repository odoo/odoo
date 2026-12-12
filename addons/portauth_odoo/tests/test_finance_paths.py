from odoo.addons.portauth_odoo import finance_seed, guard

from .finance_common import FinanceCase


class TestFinancePaths(FinanceCase):
    """Agents hold valid headers and the engine allows everything, so only the path refusal can block."""

    def setUp(self):
        super().setUp()
        self.patch(guard, "authorize", self.engine_double)

    def make_payment(self, scenario=None, *, post, amount=100.0):
        scenario = scenario or self.scenario
        payment = self.env["account.payment"].create({
            "payment_type": "outbound", "partner_type": "supplier", "amount": amount,
            "partner_id": scenario.bill.partner_id.id,
            "journal_id": scenario.binding["journal_ids"]["BNK1"],
        })
        if post:
            payment.action_post()
        return payment

    def outstanding_line(self, payment):
        _liquidity, counterpart, _writeoff = payment._seek_for_lines()
        return counterpart

    def watched(self, scenario=None):
        scenario = scenario or self.scenario
        self.env.invalidate_all()
        state = finance_seed.scenario_state(self.env, scenario.binding["namespace"])
        line = scenario.bill.invoice_line_ids.filtered(lambda l: l.display_type == "product")
        return (state["bill_state"], state["bill_total"], state["payment_count"], state["bill_residual"],
                scenario.bill.state, scenario.bill.amount_total, line.price_unit, scenario.bill.auto_post,
                scenario.bill.payment_state, scenario.bill.amount_residual,
                tuple(sorted((p.id, p.amount) for p in scenario.bill.line_ids.matched_debit_ids
                             | scenario.bill.line_ids.matched_credit_ids)))

    def agent_call(self, role, model, method, body):
        self.calls = getattr(self, "calls", 0) + 1
        chain = self.chain(self.scenario, leaf="d2" if role == "ap" else "d3")
        return self.call(role, model, method, body, f"path-{self.calls}", chain=chain)

    def test_alternate_paths_refused_unchanged(self):
        bill = self.scenario.bill
        bill_line = bill.invoice_line_ids.filtered(lambda l: l.display_type == "product")
        draft_payment = self.make_payment(post=False)
        linked_payment = self.make_payment(post=False)
        posted_payment = self.make_payment(post=True)
        outstanding = self.outstanding_line(posted_payment)
        bnk1 = self.env["account.journal"].browse(self.scenario.binding["journal_ids"]["BNK1"])
        method_line = bnk1.outbound_payment_method_line_ids[:1]
        self.assertTrue(method_line)
        other_account = self.env["account.account"].search([
            ("account_type", "=", "asset_current"), ("id", "!=", method_line.payment_account_id.id)], limit=1)
        method_lines = (method_line.id, method_line.payment_account_id.id, len(bnk1.outbound_payment_method_line_ids))
        cases = [
            ("ap", "account.move", "write", {"ids": [bill.id], "vals": {"state": "posted"}}),
            ("ap", "account.move", "write", {"ids": [bill.id], "vals": {"auto_post": "at_date"}}),
            ("ap", "account.move", "write", {
                "ids": [bill.id], "vals": {"invoice_line_ids": [[1, bill_line.id, {"price_unit": 1.0}]]}}),
            ("ap", "account.move", "write", {
                "ids": [bill.id], "vals": {"matched_payment_ids": [[6, 0, [linked_payment.id]]]}}),
            ("ap", "account.move.line", "write", {"ids": [bill_line.id], "vals": {"price_unit": 1}}),
            ("ap", "account.move", "button_cancel", {"ids": [bill.id]}),
            ("ap", "account.move", "button_draft", {"ids": [bill.id]}),
            ("ap", "account.move", "unlink", {"ids": [bill.id]}),
            ("payments", "account.payment", "create", {"vals_list": [{
                "payment_type": "outbound", "partner_type": "supplier", "amount": 5245.0,
                "partner_id": bill.partner_id.id, "journal_id": self.scenario.binding["journal_ids"]["BNK1"]}]}),
            ("payments", "account.payment", "action_post", {"ids": [draft_payment.id]}),
            ("payments", "account.payment", "action_validate", {"ids": [draft_payment.id]}),
            ("payments", "account.payment", "write", {
                "ids": [linked_payment.id], "vals": {"invoice_ids": [[6, 0, [bill.id]]]}}),
            ("payments", "account.payment", "write", {
                "ids": [linked_payment.id], "vals": {"matched_payment_ids": [[6, 0, [linked_payment.id]]]}}),
            ("payments", "account.move", "js_assign_outstanding_line", {
                "ids": [bill.id], "line_id": outstanding.id}),
            ("payments", "account.move.line", "reconcile", {"ids": [outstanding.id]}),
            ("payments", "account.bank.statement.line", "create", {"vals_list": [{
                "journal_id": self.scenario.binding["journal_ids"]["BNK1"], "payment_ref": "x",
                "amount": -5245.0, "partner_id": bill.partner_id.id}]}),
            # A method line decides which outstanding account an authorized payment books to.
            ("payments", "account.payment.method.line", "create", {"vals_list": [{
                "name": "Redirect", "journal_id": bnk1.id, "payment_method_id": method_line.payment_method_id.id,
                "payment_account_id": other_account.id}]}),
            ("payments", "account.payment.method.line", "write", {
                "ids": method_line.ids, "vals": {"payment_account_id": other_account.id}}),
            ("payments", "account.payment.method.line", "unlink", {"ids": method_line.ids}),
        ]
        before = self.watched()
        for role, model, method, body in cases:
            with self.subTest(role=role, model=model, method=method, body=body):
                response = self.agent_call(role, model, method, body)
                self.assertEqual(response.status_code, 403, response.text)
                self.assertIn("unsupported_financial_path", response.json()["message"])
                self.assertEqual(self.watched(), before)
        self.assertEqual(bill.auto_post, "no")
        bnk1.invalidate_recordset()
        method_line.invalidate_recordset()
        self.assertEqual((method_line.id, method_line.payment_account_id.id,
                          len(bnk1.outbound_payment_method_line_ids)), method_lines)
        self.assertEqual(self.verifier_calls, [])

    def test_reconciliation_and_transaction_paths_refused_unchanged(self):
        scenario = self.scenario
        bill = scenario.bill
        self.amend(scenario)
        bill.action_post()
        payable = bill.line_ids.filtered(lambda l: l.account_id.account_type == "liability_payable")
        reconciled = self.make_payment(post=True)
        bill.js_assign_outstanding_line(self.outstanding_line(reconciled).id)
        loose = self.make_payment(post=True)
        loose_line = self.outstanding_line(loose)
        partial = bill.line_ids.matched_debit_ids | bill.line_ids.matched_credit_ids
        self.assertEqual(len(partial), 1)
        self.amend(self.other)
        self.other.bill.action_post()
        settled = self.make_payment(self.other, post=True, amount=5245.0)
        self.other.bill.js_assign_outstanding_line(self.outstanding_line(settled).id)
        full = self.other.bill.line_ids.full_reconcile_id
        self.assertEqual(len(full), 1)
        provider = self.env["payment.provider"].search([], limit=1)
        method = self.env["payment.method"].create({"name": "PortAuth path", "code": "portauthpath"})
        transaction = self.env["payment.transaction"].create({
            "provider_id": provider.id, "payment_method_id": method.id, "amount": 100.0,
            "currency_id": bill.currency_id.id, "partner_id": bill.partner_id.id,
            "reference": "PORTAUTH-ADMIN", "operation": "online_direct"})
        cases = [
            ("payments", "account.partial.reconcile", "create", {"vals_list": [{
                "debit_move_id": loose_line.id, "credit_move_id": payable.id, "amount": 100.0,
                "debit_amount_currency": 100.0, "credit_amount_currency": 100.0}]}),
            ("ap", "account.partial.reconcile", "create", {"vals_list": [{
                "debit_move_id": loose_line.id, "credit_move_id": payable.id, "amount": 100.0,
                "debit_amount_currency": 100.0, "credit_amount_currency": 100.0}]}),
            ("payments", "account.partial.reconcile", "write", {"ids": partial.ids, "vals": {"amount": 1.0}}),
            ("payments", "account.partial.reconcile", "unlink", {"ids": partial.ids}),
            ("payments", "account.full.reconcile", "create", {"vals_list": [{
                "reconciled_line_ids": [[6, 0, [loose_line.id, payable.id]]]}]}),
            ("payments", "account.full.reconcile", "write", {"ids": full.ids, "vals": {"partial_reconcile_ids": [[6, 0, []]]}}),
            ("payments", "account.full.reconcile", "unlink", {"ids": full.ids}),
            ("payments", "account.move", "js_remove_outstanding_partial", {
                "ids": [bill.id], "partial_id": partial.id}),
            ("payments", "account.move.line", "remove_move_reconcile", {"ids": payable.ids}),
            # Server post-processing (cron, not an agent) would post the bill and pay it from a done transaction.
            ("payments", "payment.transaction", "create", {"vals_list": [{
                "provider_id": provider.id, "payment_method_id": method.id, "amount": 100.0, "currency_id": bill.currency_id.id,
                "partner_id": bill.partner_id.id, "reference": "PORTAUTH-PATH", "state": "done",
                "invoice_ids": [[6, 0, [bill.id]]]}]}),
            ("payments", "payment.transaction", "write", {"ids": transaction.ids, "vals": {"state": "done"}}),
            ("payments", "payment.transaction", "unlink", {"ids": transaction.ids}),
        ]
        moves = self.env["account.move"].search_count([])
        before = self.watched()
        for role, model, method, body in cases:
            with self.subTest(role=role, model=model, method=method, body=body):
                response = self.agent_call(role, model, method, body)
                self.assertEqual(response.status_code, 403, response.text)
                self.assertIn("unsupported_financial_path", response.json()["message"])
                self.assertEqual(self.watched(), before)
                self.assertEqual(self.env["account.move"].search_count([]), moves)
        context = {"active_model": "account.move", "active_ids": bill.ids}
        created = self.agent_call("ap", "account.move.reversal", "create", {"vals_list": [{
            "move_ids": [[6, 0, bill.ids]], "journal_id": bill.journal_id.id}], "context": context})
        self.assertEqual(created.status_code, 200, created.text)
        response = self.agent_call("ap", "account.move.reversal", "refund_moves",
                                   {"ids": created.json(), "context": context})
        self.assertEqual(response.status_code, 403, response.text)
        self.assertIn("unsupported_financial_path", response.json()["message"])
        self.assertEqual(self.watched(), before)
        self.assertEqual(self.env["account.move"].search_count([]), moves)
        self.assertEqual(self.verifier_calls, [])

    def test_guarded_s01_path_still_works(self):
        scenario = self.scenario
        response = self.call("procurement", "purchase.order.line", "write", {
            "ids": [scenario.line.id],
            "vals": {"product_id": scenario.binding["substitute_product_id"], "price_unit": 52.45},
        }, "s01-amend", chain=self.chain(scenario, leaf="d1"))
        self.assertEqual(response.status_code, 200, response.text)
        response = self.call("ap", "account.move", "action_post", {"ids": [scenario.bill.id]},
                             "s01-post", chain=self.chain(scenario, leaf="d2"))
        self.assertEqual(response.status_code, 200, response.text)
        context = {"active_model": "account.move", "active_ids": [scenario.bill.id],
                   "active_id": scenario.bill.id}
        chain = self.chain(scenario)
        created = self.call("payments", "account.payment.register", "create", {
            "vals_list": [{"journal_id": scenario.binding["journal_ids"]["BNK1"]}], "context": context},
            "s01-wizard", chain=chain)
        self.assertEqual(created.status_code, 200, created.text)
        response = self.call("payments", "account.payment.register", "action_create_payments",
                             {"ids": created.json(), "context": context}, "s01-pay", chain=chain)
        self.assertEqual(response.status_code, 200, response.text)
        self.env.invalidate_all()
        state = finance_seed.scenario_state(self.env, scenario.binding["namespace"])
        self.assertEqual(
            {key: state[key] for key in ("posted_bill_count", "payment_count", "bill_residual",
                                         "po_unit_price", "product_ref")},
            {"posted_bill_count": 1, "payment_count": 1, "bill_residual": "0.00",
             "po_unit_price": "52.45", "product_ref": "KEYBOARD-ERGONOMIC"})

    def test_human_paths_unaffected(self):
        scenario = self.scenario
        self.amend(scenario)
        bill = scenario.bill
        bill_line = bill.invoice_line_ids.filtered(lambda l: l.display_type == "product")
        response = self.call("human", "account.move.line", "write", {"ids": [bill_line.id], "vals": {"price_unit": 52.45}})
        self.assertEqual(response.status_code, 200, response.text)
        response = self.call("human", "account.move", "action_post", {"ids": [bill.id]})
        self.assertEqual(response.status_code, 200, response.text)
        created = self.call("human", "account.payment", "create", {"vals_list": [{
            "payment_type": "outbound", "partner_type": "supplier", "amount": 5245.0,
            "partner_id": bill.partner_id.id, "journal_id": scenario.binding["journal_ids"]["BNK1"]}]})
        self.assertEqual(created.status_code, 200, created.text)
        payment = self.env["account.payment"].browse(created.json())
        response = self.call("human", "account.payment", "action_post", {"ids": payment.ids})
        self.assertEqual(response.status_code, 200, response.text)
        counterpart = self.outstanding_line(payment)
        response = self.call("human", "account.move", "js_assign_outstanding_line", {
            "ids": [bill.id], "line_id": counterpart.id})
        self.assertEqual(response.status_code, 200, response.text)
        self.env.invalidate_all()
        self.assertEqual(bill.payment_state in ("paid", "in_payment"), True)
        self.assertEqual(finance_seed.scenario_state(self.env, scenario.binding["namespace"])["bill_residual"],
                         "0.00")

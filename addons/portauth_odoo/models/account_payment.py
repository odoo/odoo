from odoo import api, models

from .. import finance_guard, finance_seed, guard, ingress

OPERATION = finance_guard.PAY_OPERATION


class AccountPaymentRegister(models.TransientModel):
    _inherit = "account.payment.register"

    def action_create_payments(self):
        # Wizard create/write stay unguarded preparation; only this method pays.
        if not ingress.is_agent(self.env.user):
            return super().action_create_payments()
        headers = guard.request_headers(OPERATION)
        if len(self) != 1 or len(self.line_ids.move_id) != 1:
            guard.reject(OPERATION, "unsupported_payment_batch", headers=headers)
        wizard = finance_guard.with_trusted_context(self)
        bill = wizard.line_ids.move_id
        # The target identity is derived without checking payment state, so an
        # identical completed payment reaches the replay check instead of a refusal.
        return finance_guard.execute(
            wizard.env, operation=OPERATION, resource=finance_guard.payment_resource(bill),
            fingerprint_data=finance_guard.payment_fingerprint(wizard),
            action=lambda: wizard._portauth_pay(headers, bill))

    def check_portauth_payment(self):
        """Evaluate the exact payment authorization without creating a payment."""
        headers = guard.request_headers(OPERATION)
        if len(self) != 1 or len(self.line_ids.move_id) != 1:
            guard.reject(OPERATION, "unsupported_payment_batch", headers=headers)
        wizard = finance_guard.with_trusted_context(self)
        bill = wizard.line_ids.move_id
        wizard.check_access("write")
        finance_guard.lock_bill(bill)
        candidate = finance_guard.bill_candidate(bill, headers, OPERATION, expected_state="posted")
        currency, journal, vendor = bill.currency_id, wizard.journal_id, bill.commercial_partner_id
        if (wizard.company_id != bill.company_id or wizard.currency_id != currency
                or wizard.partner_id.commercial_partner_id != vendor
                or journal.type not in ("bank", "cash")
                or currency.compare_amounts(wizard.amount, bill.amount_residual) != 0):
            guard.reject(OPERATION, "unsupported_payment_preview", headers=headers)
        context = {**candidate.context, "amount": wizard.amount, "journalCode": journal.code}
        return guard.preview_authorization(
            wizard.env, OPERATION, finance_guard.payment_resource(bill), context)

    def _portauth_pay(self, headers, bill):
        def refuse(reason):
            guard.reject(OPERATION, reason, headers=headers)

        with self.env.cr.savepoint():
            self.check_access("write")
            finance_guard.lock_bill(bill)
            candidate = finance_guard.bill_candidate(bill, headers, OPERATION, expected_state="posted")
            currency, journal, vendor = bill.currency_id, self.journal_id, bill.commercial_partner_id
            if bill.payment_state != "not_paid":
                refuse("bill_already_paid")
            if self.company_id != bill.company_id:
                refuse("payment_company_mismatch")
            if self.currency_id != currency:
                refuse("payment_currency_mismatch")
            if (self.partner_id.commercial_partner_id != vendor
                    or (self.partner_bank_id and self.partner_bank_id.partner_id.commercial_partner_id != vendor)):
                refuse("payment_vendor_mismatch")
            if journal.type not in ("bank", "cash"):
                refuse("unsupported_journal")
            amount = self.amount
            if currency.compare_amounts(amount, bill.amount_residual) != 0 or not currency.is_zero(
                    self.payment_difference):
                refuse("partial_payment_unsupported")
            context = {**candidate.context, "amount": amount, "journalCode": journal.code}
            guard.require_authorized(self.env, OPERATION, finance_guard.payment_resource(bill), context)
            before = finance_seed.active_payments(bill)
            # The window covers every posting the wizard makes: the payment entry,
            # reconciliation and any exchange-difference or cash-basis moves.
            with finance_guard.authorized_mutation():
                result = super().action_create_payments()
            # Compare what was persisted with what the engine allowed. No second verifier call.
            self.env.flush_all()
            self.env.invalidate_all()
            created = finance_seed.active_payments(bill) - before
            if (len(created) != 1
                    or currency.compare_amounts(created.amount, amount) != 0
                    or created.journal_id != journal or created.currency_id != currency
                    or created.partner_id.commercial_partner_id != vendor
                    or not currency.is_zero(bill.amount_residual)
                    or finance_guard.bill_snapshot(bill) != candidate.snapshot):
                refuse("authorized_state_changed")
            return result


class AccountPayment(models.Model):
    _inherit = "account.payment"

    @api.model_create_multi
    def create(self, vals_list):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().create(vals_list)

    def write(self, vals):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().write(vals)

    def unlink(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().unlink()

    def action_post(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().action_post()

    def action_validate(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().action_validate()

    def action_cancel(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().action_cancel()

    def action_draft(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().action_draft()


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    @api.model_create_multi
    def create(self, vals_list):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().create(vals_list)

    def write(self, vals):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().write(vals)

    def unlink(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().unlink()

    def reconcile(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().reconcile()

    def remove_move_reconcile(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().remove_move_reconcile()


class AccountBankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    @api.model_create_multi
    def create(self, vals_list):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().create(vals_list)


class AccountPartialReconcile(models.Model):
    _inherit = "account.partial.reconcile"

    @api.model_create_multi
    def create(self, vals_list):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().create(vals_list)

    def write(self, vals):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().write(vals)

    def unlink(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().unlink()


class AccountFullReconcile(models.Model):
    _inherit = "account.full.reconcile"

    @api.model_create_multi
    def create(self, vals_list):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().create(vals_list)

    def write(self, vals):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().write(vals)

    def unlink(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().unlink()


class AccountPaymentMethodLine(models.Model):
    # A method line sets the outstanding account an authorized payment books to.
    _inherit = "account.payment.method.line"

    @api.model_create_multi
    def create(self, vals_list):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().create(vals_list)

    def write(self, vals):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().write(vals)

    def unlink(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().unlink()


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    @api.model_create_multi
    def create(self, vals_list):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().create(vals_list)

    def write(self, vals):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().write(vals)

    def unlink(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().unlink()

from odoo import api, models

from .. import finance_guard, guard, ingress

OPERATION = finance_guard.POST_OPERATION


class AccountMove(models.Model):
    _inherit = "account.move"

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

    def button_draft(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().button_draft()

    def button_cancel(self):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().button_cancel()

    def js_assign_outstanding_line(self, line_id):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().js_assign_outstanding_line(line_id)

    def js_remove_outstanding_partial(self, partial_id):
        finance_guard.refuse_unguarded(self, OPERATION)
        return super().js_remove_outstanding_partial(partial_id)

    def action_post(self):
        # Odoo posts a payment's own entry through this method while an already
        # authorized payment runs; that inner post is part of the verified action.
        if not ingress.is_agent(self.env.user) or finance_guard.in_authorized_mutation():
            return super().action_post()
        headers = guard.request_headers(OPERATION)
        if len(self) != 1:
            guard.reject(OPERATION, "unsupported_bill_batch", headers=headers)
        bill = finance_guard.with_trusted_context(self)
        return finance_guard.execute(
            bill.env, operation=OPERATION, resource=finance_guard.bill_resource(bill),
            fingerprint_data={"billId": str(bill.id)}, action=lambda: bill._portauth_post(headers))

    def check_portauth_post(self):
        """Evaluate the exact post authorization without mutating the bill."""
        headers = guard.request_headers(OPERATION)
        if len(self) != 1:
            guard.reject(OPERATION, "unsupported_bill_batch", headers=headers)
        bill = finance_guard.with_trusted_context(self)
        bill.check_access("write")
        finance_guard.lock_bill(bill)
        candidate = finance_guard.bill_candidate(bill, headers, OPERATION, expected_state="draft")
        return guard.preview_authorization(
            bill.env, OPERATION, finance_guard.bill_resource(bill), candidate.context)

    def _post(self, soft=True):
        # action_post is the agents' only authorized posting route. Other public
        # routes (action_validate_moves_with_confirmation, validate.account.move)
        # reach this method outside the window opened after verification.
        if ingress.is_agent(self.env.user) and not finance_guard.in_authorized_mutation():
            guard.reject(OPERATION, "unsupported_post_route", headers=ingress.current())
        return super()._post(soft=soft)

    def _portauth_post(self, headers):
        with self.env.cr.savepoint():
            self.check_access("write")
            finance_guard.lock_bill(self)
            candidate = finance_guard.bill_candidate(self, headers, OPERATION, expected_state="draft")
            resource = finance_guard.bill_resource(self)
            guard.require_authorized(self.env, OPERATION, resource, candidate.context)
            with finance_guard.authorized_mutation():
                result = super().action_post()
            # Flush recomputations before comparing what was actually persisted
            # with the bill the engine allowed. No second verifier call.
            self.env.flush_all()
            if self.state != "posted" or finance_guard.bill_snapshot(self) != candidate.snapshot:
                guard.reject(OPERATION, "authorized_state_changed", headers=headers)
            return result

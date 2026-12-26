from odoo import api, models, fields


class ResPartner(models.Model):
    _inherit = "res.partner"

    payment_promise_ids = fields.One2many(
        "account.payment.promise",
        "partner_id",
    )
    promise_reliability = fields.Float(
        "Reliability",
        compute="_compute_promise_stats",
        groups="account_promise.group_account_promise_user,account_promise.group_account_promise_accountant",
        store=True,
    )
    last_broken_date_of_promise = fields.Date(
        "Last Broken Promise",
        compute="_compute_promise_stats",
        groups="account_promise.group_account_promise_user,account_promise.group_account_promise_accountant",
        store=True,
    )
    promise_count = fields.Integer(
        "Total Promises",
        compute="_compute_promise_stats",
        groups="account_promise.group_account_promise_user,account_promise.group_account_promise_accountant",
        store=True,
    )

    @api.depends(
        "payment_promise_ids",
        "payment_promise_ids.state",
        "payment_promise_ids.date_promised",
    )
    def _compute_promise_stats(self):
        promises = self.env["account.payment.promise"]

        for partner in self:
            promises = promises.search([("partner_id", "in", partner.ids)])

            partner.promise_count = len(promises)

            completed_promises = promises.filtered(
                lambda promise: promise.state in ("kept", "partially_kept", "broken"),
            )

            partner.promise_reliability = (
                (
                    len(
                        completed_promises.filtered(
                            lambda promise: promise.state == "kept",
                        ),
                    )
                    / (len(completed_promises))
                )
                if completed_promises
                else 0.0
            )

            broken_promises = promises.filtered(
                lambda promise: promise.state == "broken",
            )

            partner.last_broken_date_of_promise = (
                max(broken_promises.mapped("date_promised"))
                if broken_promises
                else False
            )

    def action_view_payment_promise(self):
        self.ensure_one()

        return {
            "type": "ir.actions.act_window",
            "name": "Promises",
            "res_model": "account.payment.promise",
            "view_mode": "list,form",
            "domain": [("partner_id", "=", self.id)],
            "target": "current",
        }

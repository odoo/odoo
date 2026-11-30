from odoo import models, fields


class ResPartner(models.Model):
    _inherit = "res.partner"

    promise_reliability = fields.Float(
        "Reliability",
        compute="_compute_promise_stats",
        store=True,
    )
    last_broken_date_of_promise = fields.Date(
        "Last Broken Promise",
        compute="_compute_promise_stats",
        store=True,
    )
    promise_count = fields.Integer(
        "Total Promises",
        compute="_compute_promise_stats",
        store=True,
    )

    def _compute_promise_stats(self):
        promises = self.env["account.payment.promise"]

        for partner in self:
            promises = promises.search([("partner_id", "=", partner.id)])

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

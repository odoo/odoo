from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    payment_promise_ids = fields.Many2many(
        "account.payment.promise",
        relation="account_payment_promise_invoice_rel",
        column1="invoice_id",
        column2="promise_id",
        # dont block duplicate invoice creation
        copy=False,
    )

    has_open_promise = fields.Boolean(
        compute="_compute_has_open_promise",
        groups="account_promise.group_account_promise_user,account_promise.group_account_promise_accountant",
    )

    promise_amount = fields.Monetary(
        compute="_compute_has_open_promise",
        currency_field="currency_id",
        groups="account_promise.group_account_promise_user,account_promise.group_account_promise_accountant",
    )

    promise_date = fields.Date(
        compute="_compute_has_open_promise",
        groups="account_promise.group_account_promise_user,account_promise.group_account_promise_accountant",
    )

    promise_count = fields.Integer(
        "Total Promises",
        compute="_compute_total_promises",
        groups="account_promise.group_account_promise_user,account_promise.group_account_promise_accountant",
    )

    @api.depends(
        "payment_promise_ids.state",
        "payment_promise_ids.amount",
        "payment_promise_ids.date_promised",
    )
    def _compute_has_open_promise(self):
        for move in self:
            promise = (
                move.payment_promise_ids.filtered(lambda p: p.state == "open")[:1]
                if move.move_type == "out_invoice"
                else move.payment_promise_ids.browse()
            )

            move.has_open_promise = bool(promise)
            move.promise_amount = promise.amount
            move.promise_date = promise.date_promised

    @api.depends("payment_promise_ids")
    def _compute_total_promises(self):
        for record in self:
            record.promise_count = len(record.payment_promise_ids)

    def button_cancel(self):
        result = super().button_cancel()

        promises = (
            self.env["account.payment.promise"]
            .sudo()
            .search(
                [
                    ("invoice_ids", "in", self.ids),
                    ("state", "=", "open"),
                ],
            )
        )

        promises.write(
            {
                "state": "cancelled",
                "note": "Promise cancelled because invoice is cancelled",
            },
        )

        return result

    def button_draft(self):
        result = super().button_draft()

        promises = (
            self.env["account.payment.promise"]
            .sudo()
            .search(
                [
                    ("invoice_ids", "in", self.ids),
                    ("state", "=", "open"),
                ],
            )
        )

        promises.write(
            {
                "state": "cancelled",
                "note": "Promise cancelled because invoice got reset to draft",
            },
        )

        return result

    def action_view_payment_promise(self):
        self.ensure_one()

        return {
            "type": "ir.actions.act_window",
            "name": "Promises",
            "res_model": "account.payment.promise",
            "view_mode": "list,form",
            "domain": [("invoice_ids", "in", self.ids)],
            "target": "current",
        }

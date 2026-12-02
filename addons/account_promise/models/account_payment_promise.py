from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.float_utils import float_compare


class AccountPaymentPromise(models.Model):
    _name = "account.payment.promise"
    _description = "Promise to Pay"

    partner_id = fields.Many2one(
        "res.partner",
        required=True,
        index="btree_not_null",
    )
    collector_id = fields.Many2one("res.users", required=True)
    invoice_ids = fields.Many2many(
        "account.move",
        relation="account_payment_promise_invoice_rel",
        column1="promise_id",
        column2="invoice_id",
    )
    amount = fields.Monetary(currency_field="currency_id", required=True)
    date_promised = fields.Date(required=True)
    state = fields.Selection(
        [
            ("open", "Open"),
            ("kept", "Kept"),
            ("partially_kept", "Partially Kept"),
            ("broken", "Broken"),
            ("cancelled", "Cancelled"),
        ],
        default="open",
        required=True,
    )
    promise_method = fields.Selection(
        [
            ("call", "Call"),
            ("email", "Email"),
            ("visit", "Visit"),
            ("portal", "Portal"),
        ],
        default="call",
        required=True,
    )
    company_id = fields.Many2one(
        "res.company",
        default=lambda self: self.env.company,
        required=True,
    )
    currency_id = fields.Many2one(
        "res.currency",
        related="company_id.currency_id",
        store=True,
    )
    note = fields.Text()
    grace_period = fields.Integer(
        default=lambda self: self.env.company.promise_grace_period,
    )
    residual_at_promise = fields.Monetary(
        string="Residual at Promise",
        currency_field="currency_id",
        readonly=True,
        copy=False,
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            commands = vals.get("invoice_ids", [])
            invoice_ids = []

            for command in commands:
                if command[0] == 6:
                    invoice_ids.extend(command[2])
                elif command[0] == 4:
                    invoice_ids.append(command[1])

            invoices = self.env["account.move"].browse(invoice_ids)

            if any(invoice.state == "cancel" for invoice in invoices):
                raise ValidationError(
                    self.env._("You cannot make a promise for the cancelled invoice"),
                )

            # record the current amount for cron
            vals["residual_at_promise"] = sum(invoices.mapped("amount_residual"))

        return super().create(vals_list)

    def _cron_check_promise_status(self):
        promises = self.search(
            [
                ("state", "=", "open"),
            ],
        )
        today = fields.Date.today()

        for record in promises:
            if fields.Date.add(record.date_promised, days=record.grace_period) > today:
                continue

            invoices = record.invoice_ids.filtered(
                lambda inv: inv.state == "posted",
            )

            if not invoices:
                record.state = "cancelled"
                continue

            total_paid_since_promise = record.residual_at_promise - sum(
                invoices.mapped("amount_residual"),
            )
            precision = record.currency_id.decimal_places or 2

            if (
                float_compare(
                    total_paid_since_promise,
                    record.amount,
                    precision_digits=precision,
                )
                >= 0
            ):
                record.state = "kept"

            elif (
                float_compare(total_paid_since_promise, 0.0, precision_digits=precision)
                > 0
            ):
                record.state = "partially_kept"

            else:
                record.state = "broken"

                invoices.activity_schedule(
                    "mail.mail_activity_data_todo",
                    date_deadline=fields.Date.today(),
                    summary="Follow up on broken promise",
                    note="Contact the customer regarding the broken payment promise",
                    user_id=record.collector_id.id,
                )

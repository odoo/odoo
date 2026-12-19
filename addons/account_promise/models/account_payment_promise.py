from odoo import Command, api, fields, models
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
    payment_ids_at_promise = fields.Many2many(
        "account.payment",
        relation="account_payment_promise_payment_snapshot_rel",
        column1="promise_id",
        column2="payment_id",
        copy=False,
    )
    amount = fields.Monetary(currency_field="currency_id", required=True)
    promised_amount_currency = fields.Monetary(
        string="Promised Amount",
        currency_field="promised_currency_id",
        required=True,
    )
    promised_currency_id = fields.Many2one(
        "res.currency",
        string="Promise Currency",
        required=True,
    )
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

    @api.constrains("invoice_ids", "partner_id", "company_id")
    def _check_invoices(self):
        for record in self:
            if any(invoice.move_type != "out_invoice" for invoice in record.invoice_ids):
                raise ValidationError(
                    self.env._("Payment promises can only be created for customer invoices."),
                )

            if any(
                invoice.company_id != record.company_id
                for invoice in record.invoice_ids
            ):
                raise ValidationError(
                    self.env._("All invoices must belong to the same company."),
                )

            if any(
                invoice.commercial_partner_id != record.partner_id.commercial_partner_id
                for invoice in record.invoice_ids
            ):
                raise ValidationError(
                    self.env._("All invoices must belong to the same customer."),
                )

    @api.model_create_multi
    def create(self, vals_list):
        invoice_ids_in_batch = set()

        for vals in vals_list:
            commands = vals.get("invoice_ids", [])
            invoice_ids = []

            for command in commands:
                if command[0] == 6:
                    invoice_ids.extend(command[2])
                elif command[0] == 4:
                    invoice_ids.append(command[1])

            invoices = self.env["account.move"].browse(invoice_ids)

            if any(invoice.move_type != "out_invoice" for invoice in invoices):
                raise ValidationError(
                    self.env._("Payment promises can only be created for customer invoices."),
                )

            if any(invoice.state == "cancel" for invoice in invoices):
                raise ValidationError(
                    self.env._("You cannot make a promise for the cancelled invoice"),
                )

            # Only one open promise per invoice
            if vals.get("state", "open") == "open" and invoice_ids:
                existing_promise = self.search_count(
                    [
                        ("invoice_ids", "in", invoice_ids),
                        ("state", "=", "open"),
                    ],
                )

                if existing_promise or invoice_ids_in_batch.intersection(invoice_ids):
                    raise ValidationError(
                        self.env._("This invoice already has an active promise!"),
                    )

                invoice_ids_in_batch.update(invoice_ids)

            # Snapshot payments so only later payments count.
            vals["payment_ids_at_promise"] = [
                Command.set(invoices.mapped("matched_payment_ids").ids),
            ]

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

            payments = (
                invoices.mapped("matched_payment_ids")
                - record.payment_ids_at_promise
            ).filtered(
                lambda payment: payment.payment_type == "inbound"
                and payment.state in ("in_process", "paid"),
            )
            total_paid_since_promise = sum(
                payments.mapped("amount_company_currency_signed"),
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

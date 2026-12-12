# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain
from odoo.tools import OrderedSet, groupby


class AccountMove(models.Model):
    _name = "account.move"
    _inherit = ["account.move", "utm.mixin"]

    team_id = fields.Many2one(
        "crm.team",
        string="Sales Team",
        compute="_compute_team_id",
        store=True,
        readonly=False,
        ondelete="set null",
        tracking=True,
        ui_domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )

    # UTMs - enforcing the fact that we want to 'set null' when relation is unlinked
    campaign_id = fields.Many2one(ondelete="set null")
    medium_id = fields.Many2one(ondelete="set null")
    source_id = fields.Many2one(ondelete="set null")
    sale_order_count = fields.Integer(
        compute="_compute_origin_so_count", string="Sale Order Count", compute_sudo=True
    )
    sale_warning_text = fields.Text(
        string="Sale Warning",
        help="Internal warning for the partner or the products as set by the user.",
        compute="_compute_sale_warning_text",
    )
    service_line_count = fields.Integer(compute="_compute_service_line_count", compute_sudo=True)

    def _delete_extra(self):
        yield from super()._delete_extra()
        yield self.line_ids.sale_line_ids.filtered(
            lambda line: line.is_downpayment and line.invoice_lines <= self.line_ids
        )

    @api.depends("invoice_user_id")
    def _compute_team_id(self):
        sale_moves = self.filtered(lambda move: move.is_sale_document(include_receipts=True))
        for (user_id, company_id), moves in groupby(
            sale_moves, key=lambda m: (m.invoice_user_id.id, m.company_id.id)
        ):
            self.env["account.move"].concat(moves).team_id = (
                self
                .env["crm.team"]
                .with_context(allowed_company_ids=[company_id])
                ._get_default_team_id(user_id=user_id)
            )

    @api.depends("line_ids.sale_line_ids")
    def _compute_origin_so_count(self):
        for move in self:
            move.sale_order_count = len(move.line_ids.sale_line_ids.order_id)

    def _domain_services_analytic_line(self):
        return Domain("reinvoice_move_id", "in", self.ids)

    @api.depends("line_ids.sale_line_ids")
    def _compute_service_line_count(self):
        services_data = self.env["account.analytic.line"]._read_group(
            self._domain_services_analytic_line(), ["reinvoice_move_id"], ["__count"]
        )
        mapped_services_data = dict(services_data)
        for move in self:
            move.service_line_count = mapped_services_data.get(move, 0)

    @api.depends(
        "partner_id.name",
        "partner_id.sale_warn_msg",
        "invoice_line_ids.product_id.sale_line_warn_msg",
        "invoice_line_ids.product_id.display_name",
    )
    def _compute_sale_warning_text(self):
        for move in self:
            if move.move_type != "out_invoice":
                move.sale_warning_text = ""
                continue
            warnings = OrderedSet()
            if partner_msg := move.partner_id.sale_warn_msg:
                warnings.add(
                    (move.partner_id.name or move.partner_id.display_name) + " - " + partner_msg
                )
            if partner_parent_msg := move.partner_id.parent_id.sale_warn_msg:
                parent = move.partner_id.parent_id
                warnings.add((parent.name or parent.display_name) + " - " + partner_parent_msg)
            for product in move.invoice_line_ids.product_id:
                if product_msg := product.sale_line_warn_msg:
                    warnings.add(product.display_name + " - " + product_msg)
            move.sale_warning_text = "\n".join(warnings)

    def _reverse_moves(self, default_values_list=None, cancel=False):
        if not default_values_list:
            default_values_list = [{} for move in self]
        for move, default_values in zip(self, default_values_list):
            default_values.update({
                "campaign_id": move.campaign_id.id,
                "medium_id": move.medium_id.id,
                "source_id": move.source_id.id,
            })
        return super()._reverse_moves(default_values_list=default_values_list, cancel=cancel)

    def action_post(self):
        res = super().action_post()

        # Update the description of DP lines (Draft -> Posted)
        dp_lines = self.line_ids.sale_line_ids.filtered(
            lambda sol: sol.is_downpayment and not sol.display_type
        )
        dp_lines._compute_name()

        # Update down payment lines taxes and amounts
        # Changes on invoices are not forwarded to locked SOs
        downpayment_lines = dp_lines.filtered(lambda sol: not sol.order_id.locked)
        other_so_lines = downpayment_lines.order_id.order_line - downpayment_lines
        real_invoices = set(other_so_lines.invoice_lines.move_id)
        for so_dpl in downpayment_lines:
            so_dpl.price_unit = so_dpl._get_downpayment_line_price_unit(real_invoices)
            so_dpl.tax_ids = so_dpl.invoice_lines.tax_ids

        return res

    def button_draft(self):
        res = super().button_draft()

        self.line_ids.filtered("is_downpayment").sale_line_ids.filtered(
            lambda sol: not sol.display_type
        )._compute_name()

        return res

    def button_cancel(self):
        res = super().button_cancel()

        # Update the description of DP lines
        dp_lines = self.line_ids.sale_line_ids.filtered(
            lambda sol: sol.is_downpayment and not sol.display_type
        )
        dp_lines._compute_name()

        # Update down payment lines amounts
        # Changes on invoices are not forwarded to locked SOs
        downpayment_lines = dp_lines.filtered(lambda sol: not sol.order_id.locked)
        other_so_lines = downpayment_lines.order_id.order_line - downpayment_lines
        real_invoices = set(other_so_lines.invoice_lines.move_id)
        for so_dpl in downpayment_lines:
            so_dpl.price_unit = so_dpl._get_downpayment_line_price_unit(real_invoices)

        return res

    def _post(self, soft=True):
        # Auto-reconcile the invoice with payments coming from transactions or from its orders.
        # It's useful when you have a "paid" sale order (using a payment transaction) and you
        # invoice it later.
        posted = super()._post(soft)

        for invoice in posted.filtered(lambda move: move.is_invoice()):
            payments = invoice.mapped("transaction_ids.payment_id").filtered(
                lambda x: x.state in ("paid", "reconciled")
            )
            move_lines = payments.move_id.line_ids.filtered(
                lambda line: (
                    line.account_type in ("asset_receivable", "liability_payable")
                    and not line.reconciled
                )
            )
            for line in move_lines:
                invoice.js_assign_outstanding_line(line.id)
        posted._reconcile_order_payments()
        return posted

    def _get_amounts_received(self):
        """Return the money received on the invoice as (payment, amount) pairs."""
        self.ensure_one()
        amounts_received = [
            (payment, min(self._get_total_of_payments(payment), self.amount_total))
            for payment in self.matched_payment_ids
            if not payment.move_id and payment.state in ("paid", "reconciled")
        ]
        amount_awaiting_bank = sum(amount for _payment, amount in amounts_received)
        for _partial, amount, line in self._get_reconciled_invoices_partials()[0]:
            if payment := line.move_id.origin_payment_id:
                amounts_received.append((payment, amount))
            elif line.move_id.statement_line_id:
                # The statement of a payment without journal entry is not additional money
                already_counted = min(amount, amount_awaiting_bank)
                amount_awaiting_bank -= already_counted
                if amount > already_counted:
                    amounts_received.append((self.env["account.payment"], amount - already_counted))
        return amounts_received

    def _get_total_of_payments(self, payments):
        self.ensure_one()
        return sum(
            payment.currency_id._convert(
                payment.amount, self.currency_id, self.company_id, payment.date
            )
            for payment in payments
        )

    def _reconcile_order_payments(self):
        for invoice in self.filtered(lambda move: move.move_type == "out_invoice").sorted("id"):
            # The payment of a transaction is created after its invoice, and pays it
            pending_amount = sum(
                invoice.transaction_ids.filtered(
                    lambda tx: tx.state == "done" and not tx.payment_id
                ).mapped("amount")
            )
            amount_left = invoice._get_amount_left_to_pay()
            if invoice.currency_id.compare_amounts(pending_amount, amount_left) >= 0:
                continue
            orders = invoice.line_ids.sale_line_ids.order_id
            # The invoice isn't linked to the online transactions paid without journal entry
            payments = (orders.payment_ids | orders.transaction_ids.payment_id).filtered(
                lambda payment: (
                    payment.payment_type == "inbound" and payment.state in ("paid", "reconciled")
                )
            )
            invoice._reconcile_payment_entries(payments)
            invoice._link_payments_without_entry(payments)

    def _get_amount_left_to_pay(self):
        """Return the residual, minus the linked payments without journal entry as they don't
        lower it yet."""
        self.ensure_one()
        linked_payments = self.matched_payment_ids.filtered(
            lambda payment: not payment.move_id and payment.state == "paid"
        )
        return self.amount_residual - self._get_total_of_payments(linked_payments)

    def _reconcile_payment_entries(self, payments):
        self.ensure_one()
        receivable_accounts = self.line_ids.filtered(
            lambda line: line.account_type == "asset_receivable"
        ).account_id
        payment_lines = payments.move_id.line_ids.filtered(
            lambda line: line.account_id in receivable_accounts and not line.reconciled
        )
        for line in payment_lines:
            if self.currency_id.compare_amounts(self._get_amount_left_to_pay(), 0) <= 0:
                break
            self.js_assign_outstanding_line(line.id)

    def _link_payments_without_entry(self, payments):
        """Link the payments without journal entry only if they cover the amount left to pay, as
        linking one marks the whole invoice as paid."""
        self.ensure_one()
        payments_without_entry = payments.filtered(
            lambda payment: (
                not payment.move_id
                and not payment.invoice_ids.filtered(lambda move: move.state != "cancel")
            )
        )
        refunds = payments_without_entry.payment_transaction_id.child_transaction_ids.filtered(
            lambda tx: tx.operation == "refund" and tx.state == "done"
        )
        amount_without_entry = (
            self._get_total_of_payments(payments_without_entry)
            + sum(refunds.mapped("amount"))  # Refund amounts are negative
        )
        amount_left = self._get_amount_left_to_pay()
        if (
            self.currency_id.compare_amounts(amount_left, 0) > 0
            and self.currency_id.compare_amounts(amount_without_entry, amount_left) >= 0
        ):
            self.matched_payment_ids |= payments_without_entry

    def _invoice_paid_hook(self):
        res = super()._invoice_paid_hook()
        todo = set()
        for invoice in self.filtered(lambda move: move.is_invoice()):
            for line in invoice.invoice_line_ids:
                for sale_line in line.sale_line_ids:
                    todo.add((sale_line.order_id, invoice.name))
        for order, name in todo:
            order.message_post(body=self.env._("Invoice %s paid", name))
        return res

    def _action_invoice_ready_to_be_sent(self):
        res = super()._action_invoice_ready_to_be_sent()

        # Make sure the send invoice CRON is called when an invoice becomes ready to be sent.
        send_invoice_cron = self.env.ref("sale.send_invoice_cron", raise_if_not_found=False)
        if send_invoice_cron:
            send_invoice_cron._trigger()

        return res

    def action_view_source_sale_orders(self):
        self.ensure_one()
        source_orders = self.line_ids.sale_line_ids.order_id
        result = self.env["ir.actions.act_window"]._for_xml_id("sale.action_orders")
        if len(source_orders) > 1:
            result["domain"] = [("id", "in", source_orders.ids)]
        elif len(source_orders) == 1:
            result["views"] = [(self.env.ref("sale.view_order_form", False).id, "form")]
            result["res_id"] = source_orders.id
        else:
            result = {"type": "ir.actions.act_window_close"}
        return result

    def action_view_services_analytic_lines(self):
        self.ensure_one()
        result = self.env["ir.actions.act_window"]._for_xml_id("sale.action_service_material")
        result["domain"] = self._domain_services_analytic_line()
        return result

    def _is_downpayment(self):
        # OVERRIDE
        self.ensure_one()
        return (
            self.line_ids.sale_line_ids
            and all(sale_line.is_downpayment for sale_line in self.line_ids.sale_line_ids)
        ) or False

    def _get_sale_order_invoiced_amount(self, order):
        """Return the invoiced amounts for a given order.

        Consider all lines on any invoice in self that stem from the sales order `order`.
        (All those invoices belong to order.company_id)
        This function returns the sum of the totals of all those lines.
        Note that this amount may be bigger than `order.amount_total`.
        """
        order_amount = 0
        for invoice in self:
            prices = sum(
                invoice.line_ids.filtered(
                    lambda x: (
                        x.display_type not in ("line_note", "line_section")
                        and order in x.sale_line_ids.order_id
                    )
                ).mapped("price_total")
            )
            order_amount += invoice.currency_id._convert(
                prices * -invoice.direction_sign,
                order.currency_id,
                invoice.company_id,
                invoice.date,
            )
        return order_amount

    def _get_partner_credit_warning_exclude_amount(self):
        # EXTENDS module 'account'
        # Consider the warning on a draft invoice created from a sales order.
        # After confirming the invoice the (partial) amount (on the invoice)
        # stemming from sales orders will be substracted from the credit_to_invoice.
        # This will reduce the total credit of the partner.
        # The computation should reflect the change of credit_to_invoice from 'res.partner'.
        # (see _compute_credit_to_invoice and _compute_amount_to_invoice from 'sale.order' )
        exclude_amount = super()._get_partner_credit_warning_exclude_amount()
        for order in self.line_ids.sale_line_ids.order_id:
            order_amount = min(
                self._get_sale_order_invoiced_amount(order),
                order.with_context(credit_limit=True).amount_to_invoice,
            )
            order_amount_company = order.currency_id._convert(
                max(order_amount, 0), self.company_id.currency_id, self.company_id
            )
            exclude_amount += order_amount_company
        return exclude_amount

    def _link_analytic_lines_to_invoice(self):
        """Link analytic lines originating from a sale order to the corresponding invoice.

        When an invoice is generated from a sale order, this method associates all
        related analytic lines with the invoice by setting their `reinvoice_move_id` field.

        This allows tracking which analytic entries have already been invoiced.
        """
        invoices = self.filtered(lambda i: i.move_type == "out_invoice" and i.state == "draft")
        for invoice in invoices:
            invoice._get_reinvoiced_analytic_lines_to_link().reinvoice_move_id = invoice

    def _get_reinvoiced_analytic_lines_to_link(self):
        # This method is kept separate because some modules require more granular control
        # over how analytic lines are retrieved. Instead of aggregating all sale order lines
        # from invoice lines at once, certain implementations need to search analytic lines
        # per invoice line individually. See the override in `sale_subscription_timesheet`.
        so_lines = self.invoice_line_ids.sale_line_ids.filtered(
            lambda line: line._is_line_reinvoicable()
        )
        if not so_lines:
            return self.env["account.analytic.line"]

        return (
            self
            .env["account.analytic.line"]
            .sudo()
            .search(self._analytic_line_domain_get_invoiced_lines(so_lines))
        )

    @api.model
    def _analytic_line_domain_get_invoiced_lines(self, so_lines):
        return (
            Domain("so_line", "in", so_lines.ids)
            & Domain("category", "!=", "invoice")  # don't link AALs created by posting an invoice
            & (
                Domain("reinvoice_move_id", "=", False)
                | Domain(
                    "reinvoice_move_id",
                    "any",
                    (
                        Domain("payment_state", "=", "reversed")
                        | (
                            Domain("state", "=", "cancel")
                            & Domain("payment_state", "!=", "invoicing_legacy")
                        )
                    ),
                )
            )
        )

    @api.constrains('currency_id')
    def _constrains_currency_id(self):
        for move in self:
            if len(move.currency_id | move.line_ids.sale_line_ids.order_id.currency_id) != 1:
                raise ValidationError(self.env._("Invoices should be in the same currency as linked sale orders."))

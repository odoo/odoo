# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models


class AccountPaymentWithholdingLine(models.Model):
    """
    Database-persisted version of the withholding lines; used on the account.payment model.
    """
    _name = 'account.payment.withholding.line'
    _inherit = "account.withholding.line"
    _description = 'Payment withholding line'
    _check_company_auto = True

    # ------------------
    # Fields declaration
    # ------------------

    payment_id = fields.Many2one(
        comodel_name='account.payment',
        required=True,
        index=True,
        ondelete='cascade',
    )

    # --------------------------------
    # Compute, inverse, search methods
    # --------------------------------

    @api.depends('payment_id.amount', 'payment_id.currency_rate')
    def _compute_original_amounts(self):
        """ Adds a dependency to the payment amount and rate to ensure recomputation when necessary. """
        super()._compute_original_amounts()

    @api.depends('payment_id.payment_type', 'tax_id')
    def _compute_type_tax_use(self):
        for line in self:
            type_tax_use = line.tax_id.type_tax_use
            if type_tax_use == 'none':
                # Taxes of type 'none' can only be used inside a group, so they take the type of their group.
                parent_types = set(line.tax_id.parent_tax_ids.mapped('type_tax_use'))
                type_tax_use = parent_types.pop() if len(parent_types) == 1 else False
            line.type_tax_use = type_tax_use or ('sale' if line.payment_id.payment_type == 'inbound' else 'purchase')

    @api.depends('payment_id.date')
    def _compute_comodel_date(self):
        for line in self:
            line.comodel_date = line.payment_id.date

    @api.depends('payment_id.payment_type')
    def _compute_comodel_payment_type(self):
        for line in self:
            line.comodel_payment_type = line.payment_id.payment_type

    @api.depends('payment_id')
    def _compute_company_id(self):
        for line in self:
            line.company_id = line.payment_id.company_id

    @api.depends('payment_id')
    def _compute_comodel_currency_id(self):
        for line in self:
            line.comodel_currency_id = line.payment_id.currency_id

    @api.depends('payment_id.withhold', 'payment_id.amount')
    def _compute_comodel_percentage_paid_factor(self):
        """
        Adjust the paid factor for withholding-only payments so that
        withholding lines are prorated according to the payment amount.
        """
        for line in self:
            payment = line.payment_id
            if payment.withhold != 'withhold':
                line.comodel_percentage_paid_factor = 1.0
                continue
            total_withholding = sum(
                move.currency_id._convert(
                    from_amount=move.withholding_total_amount_currency,
                    to_currency=payment.currency_id,
                    company=payment.company_id,
                    date=payment.date,
                )
                for move in payment.invoice_ids
            )
            line.comodel_percentage_paid_factor = payment.amount / total_withholding if total_withholding else 0.0

    # -----------------------
    # CRUD, inherited methods
    # -----------------------

    def _prepare_withholding_amls_create_values(self):
        """
        Simply adds a check to ensure that we don't call this method on lines belonging to multiple payments; as it
        is not intended.
        """
        assert len(self.payment_id) == 1, self.env._("All withholding lines in self must have the same payment.")
        return super()._prepare_withholding_amls_create_values()

    # ----------------
    # Business methods
    # ----------------

    def _get_valid_liquidity_accounts(self):
        """
        Get the valid liquidity accounts for the payment;
        If the account of the line matches one of these, the resulting entry will be wrong, thus we need to check the
        account against these to avoid such issue.
        """
        return (
            self.payment_id.journal_id.default_account_id |
            self.payment_id.payment_method_line_id.payment_account_id |
            self.payment_id.journal_id.inbound_payment_method_line_ids.payment_account_id |
            self.payment_id.journal_id.outbound_payment_method_line_ids.payment_account_id |
            self.payment_id.outstanding_account_id
        )

    def _get_comodel_partner(self):
        return self.payment_id.partner_id

    def _get_comodel_currency_rate(self):
        # EXTENDS 'l10n_account_withholding_tax'
        # Use the rate of the payment, possibly edited by the user.
        return self.payment_id.currency_rate or super()._get_comodel_currency_rate()

# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import Command, api, fields, models
from odoo.exceptions import UserError


class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    # ------------------
    # Fields declaration
    # ------------------

    display_withholding = fields.Boolean(compute='_compute_display_withholding')
    withhold = fields.Selection(
        selection=[
            ('withhold_pay', 'Withhold and Pay'),
            ('withhold', 'Withhold Only'),
            ('payment', 'Payment Only'),
        ],
        copy=False,
    )
    withholding_line_ids = fields.One2many(
        string="Withholding Lines",
        comodel_name='account.payment.register.withholding.line',
        inverse_name='payment_register_id',
        compute='_compute_withholding_line_ids',
        store=True,
        readonly=False,
    )
    withholding_net_amount = fields.Monetary(
        string='Net Amount',
        help="Net amount after deducting the withholding lines",
        compute='_compute_withholding_net_amount',
        store=True,
    )
    # We need to define the outstanding account of the payment in order for it to have the proper journal entry.
    # To that end, we'll have this field required if we have a withholding tax impacting the payment, and we don't have a payment account set on the payment method.
    withholding_default_account_id = fields.Many2one(
        related='journal_id.default_account_id',
    )
    withholding_outstanding_account_id = fields.Many2one(
        comodel_name='account.account',
        string="Outstanding Account",
        copy=False,
        domain="['|', ('account_type', 'in', ('asset_current', 'liability_current')), ('id', '=', withholding_default_account_id)]",
        check_company=True,
        compute="_compute_withholding_outstanding_account_id",
        store=True,
        readonly=False,
    )
    withholding_payment_account_id = fields.Many2one(related="payment_method_line_id.payment_account_id")
    withholding_hide_tax_base_account = fields.Boolean(compute='_compute_withholding_hide_tax_base_account')
    withholding_hide_name = fields.Boolean(compute='_compute_withholding_hide_name')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if 'withhold' in fields_list:

            if self.env.context.get('active_model') == 'account.move':
                moves = self.env['account.move'].browse(self.env.context.get('active_ids', []))
            elif self.env.context.get('active_model') == 'account.move.line':
                moves = self.env['account.move.line'].browse(self.env.context.get('active_ids', [])).move_id
            else:
                moves = self.env['account.move']

            res['withhold'] = self._get_default_withhold(moves)

        return res

    @api.model
    def _get_default_withhold(self, moves):
        """ Return the withholding mode the wizard defaults to when registering a payment on the given documents. """
        withholding_residual = sum(moves.mapped('withholding_residual_amount_currency'))
        withholding_net_residual = sum(moves.mapped('withholding_net_residual_amount_currency'))

        if withholding_residual > 0:
            return 'withhold_pay' if withholding_net_residual else 'withhold'
        return 'payment'

    # --------------------------------
    # Compute, inverse, search methods
    # --------------------------------

    @api.depends('withholding_line_ids.amount', 'amount')
    def _compute_withholding_net_amount(self):
        """
        The net amount is the one that will actually be paid by the payer.
        It is simply the payment amount - the sum of withholding taxes.
        """
        for wizard in self:
            if wizard.can_edit_wizard and wizard.withhold != 'withhold':
                wizard.withholding_net_amount = wizard.amount - sum(wizard.withholding_line_ids.mapped('amount'))
            else:
                wizard.withholding_net_amount = 0.0

    @api.depends('withholding_line_ids.tax_id', 'withholding_line_ids.base_amount')
    def _compute_actionable_errors(self):
        super()._compute_actionable_errors()
        for wizard in self:
            tax_changed = any(
                withholding_line.source_tax_id and withholding_line.tax_id != withholding_line.source_tax_id
                for withholding_line in wizard.withholding_line_ids
            )
            if tax_changed:
                if wizard._can_update_move_withholding_taxes():
                    message = self.env._("The withholding tax on the document being paid will also be updated when the payment is created.")
                else:
                    message = self.env._("The withholding tax on the document(s) being paid will not change — this edit applies to the payment only.")
                actionable_errors = wizard.actionable_errors or {}
                actionable_errors['withholding_tax_edited'] = {
                    'message': message,
                    'level': 'info',
                }
                wizard.actionable_errors = actionable_errors

    @api.depends('withholding_payment_account_id', 'withhold')
    def _compute_withholding_outstanding_account_id(self):
        """
        We propose a default account by getting one from the latest payment which:
         - Has the same payment method line id (and thus indirectly the same journal, and thus the same company)
         - That payment method has no payment_account_id
         - Yet the payment has an outstanding_account_id
         """
        for wizard in self:
            if wizard.withhold == 'payment':
                wizard.withholding_outstanding_account_id = False
                continue
            if wizard.withholding_payment_account_id:
                continue
            latest_payment = self.env['account.payment'].search_read(
                domain=[
                    ('payment_method_line_id', '=', wizard.payment_method_line_id.id),
                    ('payment_method_line_id.payment_account_id', '=', False),
                    ('outstanding_account_id', '!=', False),
                ],
                fields=['outstanding_account_id'],
                limit=1,
                order='id desc',
            )
            if not latest_payment:
                wizard.withholding_outstanding_account_id = wizard.withholding_outstanding_account_id
            else:
                wizard.withholding_outstanding_account_id = latest_payment[0]['outstanding_account_id'][0]

    @api.depends('company_id', 'can_edit_wizard', 'can_group_payments', 'group_payment')
    def _compute_display_withholding(self):
        """ The withholding feature should not show on companies which does not contain any withholding taxes. """
        for company, wizards in self.grouped('company_id').items():
            if not company:
                wizards.display_withholding = False
                continue

            withholding_taxes = self.env['account.tax'].search([
                *self.env['account.tax']._check_company_domain(company),
                ('is_withholding_tax', '=', True),
            ])
            for wizard in self:
                # To avoid displaying things for nothing, also ensure to only consider withholding taxes matching the payment type.
                payment_type = wizard.payment_type
                if any(line.is_refund for line in wizard.line_ids):
                    # In case of refunds, the payment type won't match the type_tax_use, we need to invert it.
                    if wizard.payment_type == 'inbound':
                        payment_type = 'outbound'
                    else:
                        payment_type = 'inbound'

                wizard_domain = self.env['account.withholding.line']._get_withholding_tax_domain(company=wizard.company_id, payment_type=payment_type)
                wizard_withholding_taxes = withholding_taxes.filtered_domain(wizard_domain)

                will_create_multiple_entry = not wizard.can_edit_wizard or (wizard.can_group_payments and not wizard.group_payment)
                wizard.display_withholding = bool(wizard_withholding_taxes) and not will_create_multiple_entry

    @api.depends(
        'can_edit_wizard',
        'display_withholding',
    )
    def _compute_withholding_line_ids(self):
        """
        When opening the wizard, we want to compute the default withholding lines by looking at the invoice lines to see
        if they have withholding taxes set on them.
        """
        for wizard in self:
            # Disable the withholding lines.
            if not wizard.display_withholding or not wizard.can_edit_wizard:
                wizard.withholding_line_ids = [Command.clear()]
                continue

            # Compute the lines themselves once; when opening the wizard.
            if not wizard.withholding_line_ids:
                batch = wizard._get_batches()[0]
                base_lines = []
                for move in batch['lines'].move_id.filtered(lambda m: m.withholding_residual_amount_currency):
                    move_base_lines, _move_tax_lines = move._get_rounded_base_and_tax_lines()
                    base_lines += move_base_lines

                if base_lines:
                    wizard.withholding_line_ids = wizard.withholding_line_ids._prepare_withholding_lines_commands(
                        base_lines=base_lines,
                        company=wizard.company_id or self.env.company,
                    )

    @api.depends('company_id')
    def _compute_withholding_hide_tax_base_account(self):
        """
        When the withholding tax base account is set in the setting, simplify the view by hiding the account
        column on the lines as we will default to that tax base account.
        """
        for wizard in self:
            wizard.withholding_hide_tax_base_account = bool(wizard.company_id.withholding_tax_base_account_id)

    @api.depends('can_edit_wizard', 'display_withholding', 'withhold')
    def _compute_amount(self):
        super()._compute_amount()
        for wizard in self:
            if wizard.can_edit_wizard and wizard.display_withholding:
                batches = wizard._get_batches()
                total_amount_values = wizard._get_total_amounts_to_pay(batches)
                base_amount = (
                    total_amount_values['amount_by_default']
                    if total_amount_values['epd_applied']
                    else max(0.0, total_amount_values['amount_by_default'] - wizard.unreconciled_paid_amount)
                )
                moves = batches[0]['lines'].move_id
                withholding_residual = sum(moves.mapped('withholding_residual_amount_currency'))
                if wizard.withhold == 'withhold':
                    wizard.amount = withholding_residual
                elif wizard.withhold == 'payment':
                    wizard.amount = max(0.0, base_amount - withholding_residual) if withholding_residual > 0 else base_amount
                elif wizard.withhold == 'withhold_pay':
                    wizard.amount = base_amount

    @api.depends('withhold', 'payment_difference')
    def _compute_show_payment_difference(self):
        super()._compute_show_payment_difference()
        for wizard in self:
            if wizard.withhold == 'payment':
                withholding_residual = sum(
                    move.currency_id._convert(
                        from_amount=move.withholding_residual_amount_currency,
                        to_currency=wizard.currency_id,
                        company=wizard.company_id,
                        date=wizard.payment_date,
                    )
                    for move in wizard._get_batches()[0]['lines'].move_id
                )
                if wizard.payment_difference == withholding_residual:
                    wizard.show_payment_difference = False

    @api.depends('withhold')
    def _compute_journal_id(self):
        for wizard in self:
            if wizard.withhold == 'withhold':
                wizard.journal_id = self.env['account.journal'].search([
                    *self.env['account.journal']._check_company_domain(wizard.company_id),
                    ('type', '=', 'general'),
                ], limit=1)
            elif not wizard.journal_id or wizard.journal_id.type == 'general':
                # Compute if not set or not withhold only and general journal set (most likely from previous setting).
                super(AccountPaymentRegister, wizard)._compute_journal_id()

    @api.depends("withholding_line_ids.withholding_sequence_id")
    def _compute_withholding_hide_name(self):
        for wizard in self:
            wizard.withholding_hide_name = not any(line.withholding_sequence_id for line in wizard.withholding_line_ids)

    @api.depends('withhold')
    def _compute_available_journal_ids(self):
        withhold_only = self.filtered(lambda w: w.withhold == 'withhold')
        super(AccountPaymentRegister, self - withhold_only)._compute_available_journal_ids()
        for wizard in withhold_only:
            wizard.available_journal_ids = self.env['account.journal'].search([
                *self.env['account.journal']._check_company_domain(wizard.company_id),
                ('type', '=', 'general'),
            ])

    # ----------------------------
    # Onchange, Constraint methods
    # ----------------------------

    @api.onchange('withholding_line_ids')
    def _onchange_withholding_line_ids(self):
        """
        Any time a line is edited, we want to check if we need to recompute the placeholders.
        The idea is to try and display accurate placeholders on lines whose tax have a sequence set.
        """
        self.ensure_one()
        if (
            not self.display_withholding
            or not self.can_edit_wizard
            or not self.withholding_line_ids._need_update_withholding_lines_placeholder()
        ):
            return

        self.withholding_line_ids._update_placeholders()

    # -----------------------
    # CRUD, inherited methods
    # -----------------------

    def _create_payment_vals_from_wizard(self, batch_result):
        """
        Update the computation of the payment vals in order to correctly set the outstanding account as well as the
        withholding line when needed.
        """
        # EXTEND 'account'
        payment_vals = super()._create_payment_vals_from_wizard(batch_result)
        payment_vals['withhold'] = self.withhold

        if not self.withholding_line_ids or self.withhold == 'payment':
            return payment_vals

        if self.withholding_net_amount < 0:
            raise UserError(self.env._("The withholding net amount cannot be negative."))

        # Prepare the withholding lines.
        withholding_account = self.withholding_outstanding_account_id
        if withholding_account:
            payment_vals['outstanding_account_id'] = withholding_account.id
        payment_vals['withholding_line_ids'] = []
        for withholding_line_values in self.withholding_line_ids.with_context(active_test=False).copy_data():
            del withholding_line_values['payment_register_id']
            del withholding_line_values['placeholder_value']
            payment_vals['withholding_line_ids'].append(Command.create(withholding_line_values))
        return payment_vals

    def _create_payments(self):
        # In the clean single-withholding case, propagate an edited withholding tax back to the
        # source document
        move = old_tax = new_tax = None
        if self._can_update_move_withholding_taxes():
            withholding_line = self.withholding_line_ids
            if withholding_line.tax_id != withholding_line.source_tax_id:
                move = self.line_ids.move_id
                old_tax = withholding_line.source_tax_id
                new_tax = withholding_line.tax_id

        payments = super()._create_payments()

        if move:
            lines_to_update = move.invoice_line_ids.filtered(lambda aml: old_tax in aml.tax_ids)
            lines_to_update.write({'tax_ids': [Command.unlink(old_tax.id), Command.link(new_tax.id)]})
        return payments

    # ----------------
    # Business methods
    # ----------------

    def _get_total_amount_in_wizard_currency(self):
        """
        Returns the total amount of the first batch, in the currency of the wizard.
        This information can be used to determine if we are doing a partial payment or not.
        """
        self.ensure_one()
        if not self.can_edit_wizard:
            return 0.0

        moves = self._get_batches()[0]['lines'].move_id  # Use the move to get the TOTAL amount, including all installment.
        wizard_curr = self.currency_id
        comp_curr = self.company_currency_id

        total = 0.0
        for line in moves.line_ids.filtered(lambda batch_line: batch_line.display_type == 'payment_term'):
            currency = line.currency_id
            if currency == wizard_curr:
                # Same currency
                total += line.amount_currency
            elif currency != comp_curr and wizard_curr == comp_curr:
                # Foreign currency on source line but the company currency one on the opposite line.
                total += currency._convert(line.amount_currency, comp_curr, self.company_id, self.payment_date)
            elif currency == comp_curr and wizard_curr != comp_curr:
                # Company currency on source line but a foreign currency one on the opposite line.
                total += comp_curr._convert(line.balance, wizard_curr, self.company_id, self.payment_date)
            else:
                # Foreign currency on payment different from the one set on the journal entries.
                total += comp_curr._convert(line.balance, wizard_curr, self.company_id, self.payment_date)
        return total

    def _can_update_move_withholding_taxes(self):
        """
        Return whether wizard tax changes can be safely propagated to the move.

        Propagation is allowed only when unambiguous: a single withholding line
        with a source tax on a single unlocked move that has no prior withholding
        deducted and is being settled in full. The current user must also be
        allowed to write on the document's invoice lines; when not, the payment
        is still created but the document is left untouched.
        """
        self.ensure_one()
        if (
            len(self.withholding_line_ids) == 1
            and self.withholding_line_ids.source_tax_id
            and len(self.line_ids.move_id) == 1
        ):
            withholding_line = self.withholding_line_ids
            move = self.line_ids.move_id
            if (
                move.withholding_deducted_amount_currency == 0.0
                and withholding_line.base_amount == withholding_line.original_base_amount
                and move.invoice_line_ids.has_access('write')
                and not move._get_violated_lock_dates(move.date, has_tax=True)
                and not (
                    move.company_id._get_lock_date_violations(
                        move.taxable_supply_date,
                        fiscalyear=False, sale=False, purchase=False, tax=True, hard=True,
                    )
                )
            ):
                return True

        return False

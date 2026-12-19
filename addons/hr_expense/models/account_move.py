# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models, fields, api, _
from odoo.api import ondelete
from odoo.exceptions import UserError
from odoo.tools.misc import frozendict


class AccountMove(models.Model):
    _inherit = "account.move"

    expense_sheet_id = fields.Many2one(comodel_name='hr.expense.sheet', ondelete='set null', copy=False, index='btree_not_null')
    show_commercial_partner_warning = fields.Boolean(compute='_compute_show_commercial_partner_warning')

    @api.depends('partner_id', 'expense_sheet_id', 'company_id')
    def _compute_commercial_partner_id(self):
        own_expense_moves = self.filtered(lambda move: move.sudo().expense_sheet_id.payment_mode == 'own_account')
        for move in own_expense_moves:
            if move.expense_sheet_id.payment_mode == 'own_account':
                move.commercial_partner_id = (
                    move.partner_id.commercial_partner_id
                    if move.partner_id.commercial_partner_id != move.company_id.partner_id
                    else move.partner_id
                )
        super(AccountMove, self - own_expense_moves)._compute_commercial_partner_id()

    def action_open_expense_report(self):
        self.ensure_one()
        return {
            'name': self.expense_sheet_id.name,
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'res_model': 'hr.expense.sheet',
            'res_id': self.expense_sheet_id.id
        }

    @api.depends('commercial_partner_id')
    def _compute_show_commercial_partner_warning(self):
        for move in self:
            move.show_commercial_partner_warning = (
                    move.commercial_partner_id == self.env.company.partner_id
                    and move.move_type == 'in_invoice'
                    and move.partner_id.sudo().employee_ids
            )

    # Expenses can be written on journal other than purchase, hence don't include them in the constraint check
    def _check_journal_move_type(self):
        return super(AccountMove, self.filtered(lambda x: not x.expense_sheet_id))._check_journal_move_type()

    def _creation_message(self):
        if self.expense_sheet_id:
            return _("Expense entry created from: %s", self.expense_sheet_id._get_html_link())
        return super()._creation_message()

    @api.depends('expense_sheet_id')
    def _compute_needed_terms(self):
        # EXTENDS account
        # We want to set the account destination based on the 'payment_mode'.
        super()._compute_needed_terms()
        for move in self:
            if move.expense_sheet_id and move.expense_sheet_id.payment_mode == 'company_account':
                term_lines = move.line_ids.filtered(lambda l: l.display_type != 'payment_term')
                move.needed_terms = {
                    frozendict(
                        {
                            "move_id": move.id,
                            "date_maturity": move.expense_sheet_id.accounting_date or fields.Date.context_today(move.expense_sheet_id),
                        }
                    ): {
                        "balance": -sum(term_lines.mapped("balance")),
                        "amount_currency": -sum(term_lines.mapped("amount_currency")),
                        "name": move.payment_reference or "",
                        "account_id": move.expense_sheet_id._get_expense_account_destination(),
                    }
                }

    def _prepare_product_base_line_for_taxes_computation(self, product_line):
        # EXTENDS 'account'
        results = super()._prepare_product_base_line_for_taxes_computation(product_line)
        if product_line.expense_id.payment_mode == 'own_account':
            results['special_mode'] = 'total_included'
        return results

    def _reverse_moves(self, default_values_list=None, cancel=False):
        # EXTENDS account
        own_expense_moves = self.filtered(lambda move: move.expense_sheet_id.payment_mode == 'own_account')
        own_expense_moves.write({'expense_sheet_id': False, 'ref': False})
        # else, when restarting the expense flow we get duplicate issue on vendor.bill
        return super()._reverse_moves(default_values_list=default_values_list, cancel=cancel)

    @ondelete(at_uninstall=True)
    def _must_delete_all_expense_entries(self):
        if self.expense_sheet_id and self.expense_sheet_id.account_move_ids - self:  # If not all the payments are to be deleted
            raise UserError(_("You cannot delete only some entries linked to an expense report. All entries must be deleted at the same time."))

    def button_cancel(self):
        # EXTENDS account
        # We need to override this method to remove the link with the move, else we cannot reimburse them anymore.
        # And cancelling the move != cancelling the expense
        res = super().button_cancel()
        with_expense = self.filtered('expense_sheet_id')
        # Only clear reference for moves with expense sheets.
        with_expense.write({'expense_sheet_id': False, 'ref': False})
        return res

    @api.depends(
        'expense_sheet_id',
        'line_ids.amount_residual',
        'line_ids.amount_residual_currency',
        'line_ids.reconciled',
        'line_ids.matched_debit_ids.debit_move_id.move_id.origin_payment_id.is_matched',
        'line_ids.matched_credit_ids.credit_move_id.move_id.origin_payment_id.is_matched',
    )
    def _compute_payment_state(self):
        # EXTENDS account
        super()._compute_payment_state()
        legacy_expense_moves = self.filtered(
            lambda move: move.move_type == 'entry'
            and move.state == 'posted'
            and move.expense_sheet_id
            and move.payment_state not in ('invoicing_legacy', 'blocked')
            and move.sudo().expense_sheet_id.payment_mode == 'own_account'
        )
        for move in legacy_expense_moves.sudo():
            payable_lines = move.line_ids.filtered(
                lambda line: line.account_id.account_type == 'liability_payable'
            )
            if not payable_lines:
                continue
            partials = payable_lines.matched_debit_ids | payable_lines.matched_credit_ids
            counterpart_moves = (
                (partials.debit_move_id | partials.credit_move_id).move_id - move
            )
            is_fully_reconciled = all(
                line.reconciled
                or (
                    line.company_currency_id.is_zero(line.amount_residual)
                    and (
                        not line.currency_id
                        or line.currency_id.is_zero(line.amount_residual_currency)
                    )
                )
                for line in payable_lines
            )
            if is_fully_reconciled:
                if not counterpart_moves:
                    move.payment_state = 'paid'
                    continue
                payments = counterpart_moves.origin_payment_id
                if payments or counterpart_moves.statement_line_id:
                    move.payment_state = (
                        'paid'
                        if all(payments.mapped('is_matched'))
                        else move._get_invoice_in_payment_state()
                    )
                elif set(counterpart_moves.mapped('move_type')) == {'entry'}:
                    move.payment_state = 'reversed'
                else:
                    move.payment_state = 'paid'
            elif move.matched_payment_ids.filtered(
                lambda p: not p.move_id and p.state in ('in_process', 'paid')
            ):
                move.payment_state = move._get_invoice_in_payment_state()
            elif counterpart_moves:
                move.payment_state = 'partial'
            else:
                move.payment_state = 'not_paid'

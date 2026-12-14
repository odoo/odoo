# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models

from .l10n_cn_edi_document import RED_FORM_REASONS


class AccountMoveReversal(models.TransientModel):
    _inherit = 'account.move.reversal'

    l10n_cn_edi_red_form_reason = fields.Selection(
        selection=RED_FORM_REASONS,
        string="Red Form Reason",
        help="Reason code sent with the red form of the credit note.",
    )
    l10n_cn_edi_use_red_form_reason = fields.Boolean(compute='_compute_l10n_cn_edi_use_red_form_reason')

    @api.depends('move_ids.l10n_cn_edi_fapiao_no', 'move_type', 'company_id')
    def _compute_l10n_cn_edi_use_red_form_reason(self):
        for wizard in self:
            wizard.l10n_cn_edi_use_red_form_reason = (
                wizard.company_id.account_fiscal_country_id.code == 'CN'
                and wizard.move_type in ('out_invoice', 'in_invoice')
                and any(move.l10n_cn_edi_fapiao_no for move in wizard.move_ids)
                and wizard.company_id._l10n_cn_edi_is_ready()
            )

    @api.onchange('l10n_cn_edi_red_form_reason')
    def _onchange_l10n_cn_edi_red_form_reason(self):
        for wizard in self:
            if wizard.l10n_cn_edi_use_red_form_reason and wizard.l10n_cn_edi_red_form_reason:
                label = dict(RED_FORM_REASONS).get(wizard.l10n_cn_edi_red_form_reason)
                wizard.reason = (label and label[3:]) or False

    def reverse_moves(self, is_modify=False):
        # EXTENDS 'account'
        if not (is_modify and self.l10n_cn_edi_use_red_form_reason and self.move_type == 'out_invoice'):
            return super().reverse_moves(is_modify=is_modify)
        # The credit note can only be posted once its red fapiao is issued: leave it in draft, next to the new invoice.
        super().reverse_moves()
        moves_vals_list = []
        for move in self.move_ids.with_context(include_business_fields=True):
            data = move.copy_data(self._modify_default_reverse_values(move))[0]
            data['line_ids'] = [line for line in data['line_ids'] if line[2]['display_type'] in ('product', 'line_section', 'line_subsection', 'line_note')]
            moves_vals_list.append(data)
        new_invoices = self.env['account.move'].create(moves_vals_list)
        new_invoices._compute_partner_bank_id()
        self.new_move_ids |= new_invoices
        return {
            'name': self.env._("Reverse Moves"),
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.new_move_ids.ids)],
        }

    def _prepare_default_reversal(self, move):
        # EXTENDS 'account'
        values = super()._prepare_default_reversal(move)
        if self.l10n_cn_edi_red_form_reason:
            values['l10n_cn_edi_red_form_reason'] = self.l10n_cn_edi_red_form_reason
        return values

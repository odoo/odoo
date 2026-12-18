from odoo import api, models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _l10n_eg_edi_pos_ereceipt_order(self):
        # sudo: the invoice can be handled by users without any access to POS orders.
        return self.sudo().pos_order_ids.filtered("l10n_eg_edi_pos_qr")[:1]

    def _is_l10n_eg_edi_applicable(self, mode):
        # EXTENDS 'l10n_eg_edi_eta'
        return super()._is_l10n_eg_edi_applicable(mode) and not self._l10n_eg_edi_pos_ereceipt_order()

    def action_post_sign_invoices(self):
        # EXTENDS 'l10n_eg_edi_eta'
        invoices = self.filtered(lambda move: not move._l10n_eg_edi_pos_ereceipt_order())
        return super(AccountMove, invoices).action_post_sign_invoices()

    @api.depends("pos_order_ids.l10n_eg_edi_pos_qr")
    def _compute_eta_qr_code_str(self):
        # EXTENDS 'l10n_eg_edi_eta'
        super()._compute_eta_qr_code_str()
        for move in self:
            if ereceipt_order := move._l10n_eg_edi_pos_ereceipt_order():
                move.l10n_eg_qr_code = ereceipt_order.l10n_eg_edi_pos_qr

    def _l10n_eg_eta_should_print_qr_code(self):
        # EXTENDS 'l10n_eg_edi_eta'
        return bool(self._l10n_eg_edi_pos_ereceipt_order()) or super()._l10n_eg_eta_should_print_qr_code()

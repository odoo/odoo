from odoo import models


class AccountEdiXmlUbl_21Zatca(models.AbstractModel):
    _inherit = 'account.edi.xml.ubl_21.zatca'

    def _add_invoice_base_lines_vals(self, vals):
        # EXTENDS account_edi_ubl_cii
        super()._add_invoice_base_lines_vals(vals)
        prepayment_moves = self.env['account.move'].union(vals['prepayment_moves_base_lines'])
        payment_lines = (vals['invoice'] | prepayment_moves).invoice_line_ids._l10n_sa_filter_gift_card_and_ewallet_lines()
        vals['base_lines'] = [
            base_line
            for base_line in vals['base_lines']
            if base_line['record'] not in payment_lines
        ]
        vals['prepayment_moves_base_lines'] = {
            prepayment_move: [base_line for base_line in base_lines if base_line['record'] not in payment_lines]
            for prepayment_move, base_lines in vals['prepayment_moves_base_lines'].items()
        }

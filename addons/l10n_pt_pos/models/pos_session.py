from odoo import Command, api, fields, models

from odoo.addons.l10n_pt_certification.const import PT_CERTIFICATION_NUMBER
from odoo.addons.l10n_pt_certification.models.account_tax import (
    L10N_PT_TAX_EXEMPTION_PRINTED_REASONS,
)


class PosSession(models.Model):
    _inherit = 'pos.session'

    @api.model
    def _load_pos_data_read(self, records, config):
        data = super()._load_pos_data_read(records, config)
        if data and config.country_code == 'PT':
            data[0]['_l10n_pt_tax_exemption_reasons'] = L10N_PT_TAX_EXEMPTION_PRINTED_REASONS
            data[0]['_l10n_pt_certification_number'] = PT_CERTIFICATION_NUMBER
        return data

    def _l10n_pt_is_receipted_by_invoice(self, payment):
        """
        Whether ``payment`` needs no receipt (RG): an FR or FS is the receipt of its payment, and an NC receives
        no money. An FT, or a due settled at the till without invoice, still gets one.
        """
        return payment.pos_order_id.account_move.l10n_pt_document_type in (
            'out_invoice_receipt', 'out_receipt', 'out_refund',
        )

    def _create_combine_account_payment(self, payment_method, amounts, diff_amount):
        if self.company_id.account_fiscal_country_id.code != 'PT':
            return super()._create_combine_account_payment(payment_method, amounts, diff_amount)

        # Two payments: one with a receipt (RG), for the money that needs one, one for the money whose invoices
        # are its receipt.
        payments = self._get_closed_orders().payment_ids.filtered(lambda p: (
            p.payment_method_id == payment_method and not self.currency_id.is_zero(p.amount)
        ))
        receipted = payments.filtered(self._l10n_pt_is_receipted_by_invoice)
        to_receipt = payments - receipted
        receipt_amounts = {'amount': 0.0, 'amount_converted': 0.0}
        for payment in to_receipt:
            receipt_amounts = self._update_amounts(receipt_amounts, {'amount': payment.amount}, payment.payment_date)

        lines = self.env['account.move.line']
        if to_receipt:
            lines |= super()._create_combine_account_payment(payment_method, receipt_amounts, 0)
        if receipted:
            receipted_amounts = {key: amounts[key] - receipt_amounts[key] for key in receipt_amounts}
            session = self.with_context(default_l10n_pt_receipted_by_invoice=True)
            lines |= super(PosSession, session)._create_combine_account_payment(
                payment_method, receipted_amounts, diff_amount,
            ).with_env(self.env)
        elif diff_amount:
            # A receipt states what the customers paid: unlike core, book the closing difference apart.
            self._l10n_pt_create_diff_account_move(payment_method, diff_amount, lines.payment_id.outstanding_account_id)
        return lines

    def _l10n_pt_create_diff_account_move(self, payment_method, diff_amount, outstanding_account):
        if diff_vals := self._get_diff_vals(payment_method.id, diff_amount, outstanding_account):
            self.env['account.move'].create({
                'journal_id': payment_method.journal_id.id,
                'date': fields.Date.context_today(self),
                'ref': self._get_diff_account_move_ref(payment_method),
                'line_ids': [Command.create(vals) for vals in diff_vals],
            })._post()

    def _get_split_account_payment_vals(self, payment, amounts, accounting_partner, destination_account):
        vals = super()._get_split_account_payment_vals(payment, amounts, accounting_partner, destination_account)
        if self.company_id.account_fiscal_country_id.code == 'PT':
            vals['l10n_pt_receipted_by_invoice'] = self._l10n_pt_is_receipted_by_invoice(payment)
        return vals

from odoo import api, models
from odoo.exceptions import UserError


class AccountMoveSend(models.AbstractModel):
    _inherit = 'account.move.send'

    @api.model
    def _is_fiscalization_applicable(self, move):
        return (
            move.move_type in ('out_invoice', 'out_refund')
            and move.country_code == 'HR'
            and move.company_id.l10n_hr_fiscalization_certificate
            # B2C, or B2B paid on the spot in cash or by card (Article 39(1))
            and (not move.commercial_partner_id.has_vat or move.l10n_hr_payment_method_type in ('G', 'K'))
        )

    def _get_alerts(self, moves, moves_data):
        # EXTENDS 'account'
        alerts = super()._get_alerts(moves, moves_data)
        hr_moves = moves.filtered(lambda m: m.country_code == 'HR')
        if hr_moves.filtered(
            lambda m: m.l10n_hr_payment_method_type in ('G', 'K')
            and 'mojeracun' in moves_data[m]['sending_methods']
            and not m.l10n_hr_mer_document_eid
        ):
            # Articles 39(2) and 15(6)
            alerts['l10n_hr_fiscalization_cash_card_mojeracun'] = {
                'level': 'danger',
                'message': self.env._(
                    "Invoices paid in cash or by card cannot be sent through Moj-eRačun. "
                    "Send them through fiscalization instead, including the buyer's OIB, "
                    "or change the payment method."
                ),
            }
        if hr_moves.filtered(
            lambda m: m.l10n_hr_payment_method_type == 'G'
            and m.commercial_partner_id.has_vat
            and m.company_currency_id.compare_amounts(abs(m.amount_total_signed), 700) > 0
        ):
            # Article 30(3)
            alerts['l10n_hr_fiscalization_b2b_cash_limit'] = {
                'level': 'danger',
                'message': self.env._(
                    "Cash payments between businesses cannot exceed EUR 700.00. "
                    "Use 'Transakcijski račun' (T) as payment method and send the invoice through Moj-eRačun instead."
                ),
            }
        if hr_moves.filtered(
            lambda m: self._is_fiscalization_applicable(m)
            and not m._l10n_hr_is_fiscalized()
            and 'fiscalization' not in moves_data[m]['extra_edis']
        ):
            alerts['l10n_hr_fiscalization_missing'] = {
                'level': 'warning',
                'message': self.env._(
                    "Invoices paid in cash or by card, or issued to buyers without a VAT number, "
                    "must be fiscalized. Tick 'Fiscalization' to report them to the Tax Administration."
                ),
            }
        return alerts

    def _get_all_extra_edis(self):
        res = super()._get_all_extra_edis()
        res.update({
            'fiscalization': {
                'label': self.env._("Fiscalization"),
                'is_applicable': self._is_fiscalization_applicable
            }
        })
        return res

    def _call_web_service_before_invoice_pdf_render(self, invoices_data):
        super()._call_web_service_before_invoice_pdf_render(invoices_data)

        for invoice, invoice_data in invoices_data.items():
            if 'fiscalization' in invoice_data['extra_edis']:
                try:
                    invoice.l10n_hr_fiscalize_invoice()
                except Exception as e:  # noqa: BLE001
                    invoice_data['error'] = {
                        'error_title': self.env._("Error when sending the invoice for fiscalization:"),
                        'errors': [str(e)],
                    }
                    continue
                if invoice.invoice_pdf_report_file:
                    # force it to regenerate
                    invoice.write({'invoice_pdf_report_file': False})
                if self._can_commit():
                    self.env.cr.commit()

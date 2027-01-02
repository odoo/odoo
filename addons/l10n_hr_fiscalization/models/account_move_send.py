import zoneinfo

from odoo import api, fields, models


class AccountMoveSend(models.AbstractModel):
    _inherit = 'account.move.send'

    @api.model
    def _is_fiscalization_applicable(self, move):
        return (
            move.move_type in ('out_invoice', 'out_refund')
            and move.country_code == 'HR'
            and move.company_id.l10n_hr_fiscalization_certificate
            # B2C, or B2B paid on the spot in cash or by card (Article 39(1)),
            # or already fiscalized: a payment method change must still reach the CIS
            and (
                not move.commercial_partner_id.has_vat
                or move.l10n_hr_payment_method_type in ('G', 'K')
                or move._l10n_hr_is_fiscalized()
            )
            # Already fiscalized: only a payment method change needs to be sent again
            and not (move._l10n_hr_is_fiscalized() and move.l10n_hr_payment_method_type == move.l10n_hr_old_payment_method_type)
            # Already sent through Moj-eRačun: no double reporting (Article 39(2))
            and not move.l10n_hr_mer_document_eid
        )

    def _is_applicable_to_move(self, method, move, **move_data):
        # EXTENDS 'l10n_hr_edi'
        if method == 'mojeracun' and move.l10n_hr_fiscalization_jir:
            return False  # Already reported through fiscalization: no double reporting (Article 39(2))
        return super()._is_applicable_to_move(method, move, **move_data)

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
                    "or change the payment method to 'Ostalo'."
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

    @api.model
    def _generate_and_send_invoices(self, moves, from_cron=False, allow_raising=True, allow_fallback_pdf=False, **custom_settings):
        for move in moves:
            if (
                move.country_code == 'HR'
                and move.is_sale_document()
                and not move.l10n_hr_edi_addendum_id
                and self._is_fiscalization_applicable(move)
            ):
                move.l10n_hr_edi_addendum_id = self.env['l10n_hr_edi.addendum'].create({
                    'move_id': move.id,
                    'fiscalization_number': move._get_l10n_hr_fiscalization_number(move.name),
                    'invoice_sending_time': fields.Datetime.now(zoneinfo.ZoneInfo('Europe/Zagreb')),
                })
        return super()._generate_and_send_invoices(moves, from_cron=from_cron, allow_raising=allow_raising, allow_fallback_pdf=allow_fallback_pdf, **custom_settings)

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

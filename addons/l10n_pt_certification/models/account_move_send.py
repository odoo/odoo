from itertools import groupby

from odoo import api, models
from odoo.exceptions import RedirectWarning, UserError


class AccountMoveSend(models.AbstractModel):
    _inherit = 'account.move.send'

    @api.model
    def _generate_and_send_invoices(self, moves, from_cron=False, allow_raising=True, allow_fallback_pdf=False, **custom_settings):
        # EXTENDS account
        # Sending an invoice issues it, before any of its documents (PDF, e-invoice XML) is generated. In a batch or
        # from the cron, one that cannot be issued is skipped, with the reason in its chatter.
        to_issue = moves.filtered(lambda m: m._l10n_pt_country_ok() and not m.l10n_pt_document_number)
        if to_issue and (from_cron or not allow_raising):
            moves -= (to_issue - self._l10n_pt_issue_or_log(to_issue))
        else:
            to_issue._l10n_pt_issue()
        return super()._generate_and_send_invoices(
            moves, from_cron=from_cron, allow_raising=allow_raising, allow_fallback_pdf=allow_fallback_pdf, **custom_settings,
        )

    @api.model
    def _l10n_pt_issue_or_log(self, moves):
        """
        Issue ``moves``, one AT series at a time, and return those that were issued.

        A series is issued as a whole or not at all: what prevents issuing (a gap, the company's VAT) affects all of
        it. When the signing service is unreachable, the remaining series are not tried.
        """
        issued = moves.browse()
        pending = moves
        for series_moves in moves.grouped('l10n_pt_at_series_id').values():
            try:
                with self.env.cr.savepoint():
                    # As the user who asked to send each invoice. `groupby` in number order, not `grouped`: issuing an
                    # invoice also issues the earlier ones of its series, which must keep their own author.
                    for author_id, author_moves in groupby(
                        series_moves.sorted('sequence_number'),
                        key=lambda m: (m.sending_data or {}).get('author_user_id'),
                    ):
                        author_moves = self.env['account.move'].concat(*author_moves)
                        author_moves.with_context(l10n_pt_issue_user_id=author_id)._l10n_pt_issue()
            except (UserError, RedirectWarning) as error:
                if getattr(error, 'l10n_pt_retry_later', False):
                    self._l10n_pt_log_not_issued(pending, error)
                    break
                self._l10n_pt_log_not_issued(series_moves, error)
            else:
                issued |= series_moves
            pending -= series_moves
        return issued

    @api.model
    def _l10n_pt_log_not_issued(self, moves, error):
        """Give up sending ``moves``, with the reason in their chatter."""
        moves.sending_data = False
        for move in moves:
            move.message_post(body=self.env._("This invoice could not be issued, so it was not sent: %s", error.args[0]))

    def _get_alerts(self, moves, moves_data):
        """Printed dates must read 'YYYY-MM-DD' or 'DD-MM-YYYY' (PT requirement)."""
        alerts = super()._get_alerts(moves, moves_data)
        if pt_moves := moves.filtered(lambda m: m.country_code == 'PT'):
            lang_codes = pt_moves.mapped('partner_id.lang')
            langs = self.env['res.lang'].search([
                ('code', 'in', lang_codes),
                ('date_format', 'not in', ("%Y-%m-%d", "%d-%m-%Y")),
            ])
            if langs:
                alerts['l10n_pt_configure_partner_language'] = {
                    'message': self.env._("Some partners have a language with a date format that does not match Portugal's "
                                 "requirements (either 'YYYY-MM-DD' or 'DD-MM-YYYY'). "
                                 "Please configure the date format in these languages."),
                    'level': 'info',
                    'action_text': self.env._("View Language(s)"),
                    'action': langs._get_records_action(),
                }
        return alerts

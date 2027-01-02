import json

from odoo import api, models
from odoo.exceptions import UserError


class AccountResequenceWizard(models.TransientModel):
    _inherit = 'account.resequence.wizard'

    def resequence(self):
        # EXTENDS account
        pt_moves = self.move_ids.filtered(lambda m: m._l10n_pt_country_ok() and m.l10n_pt_at_series_id)
        if not pt_moves:
            return super().resequence()
        self._l10n_pt_check_resequence(pt_moves)
        res = super(AccountResequenceWizard, self.with_context(l10n_pt_resequence=True)).resequence()
        self._l10n_pt_update_next_numbers(pt_moves.l10n_pt_at_series_id)
        return res

    def _l10n_pt_check_resequence(self, pt_moves):
        """Only unissued invoices are renumbered, within their AT series, after its last issued number."""
        if issued := pt_moves.filtered('l10n_pt_document_number'):
            raise UserError(self.env._(
                "Issued Portuguese invoices cannot be resequenced: %(invoices)s.",
                invoices=issued.mapped('name'),
            ))
        new_values = json.loads(self.new_values)
        new_name_key = 'new_by_name' if self.ordering == 'keep' else 'new_by_date'
        last_issued_numbers = self._l10n_pt_get_last_numbers(
            pt_moves.l10n_pt_at_series_id, [('l10n_pt_document_number', '!=', False)],
        )
        for at_series, moves in pt_moves.grouped('l10n_pt_at_series_id').items():
            prefix = f"{at_series.document_identifier}/"
            new_names = [new_values[str(move.id)][new_name_key] for move in moves]
            if wrong := [name for name in new_names if not name.startswith(prefix) or not name.removeprefix(prefix).isdigit()]:
                raise UserError(self.env._(
                    "The invoices of the AT series %(series)s keep its numbering (%(prefix)s...): %(names)s.",
                    series=at_series.document_identifier,
                    prefix=prefix,
                    names=wrong,
                ))
            last_issued = last_issued_numbers.get(at_series, 0)
            if min(int(name.removeprefix(prefix)) for name in new_names) <= last_issued:
                raise UserError(self.env._(
                    "The invoices of the AT series %(series)s can only be renumbered after its last issued number, %(number)s.",
                    series=at_series.document_identifier,
                    number=last_issued,
                ))

    def _l10n_pt_update_next_numbers(self, all_at_series):
        """Continue each series of ``all_at_series`` from the highest number its invoices hold."""
        last_held_numbers = self._l10n_pt_get_last_numbers(
            all_at_series, self.env['account.move']._l10n_pt_numbered_domain(),
        )
        for at_series in all_at_series:
            # sudo: users renumbering invoices have no write access to sequences.
            at_series._l10n_pt_get_document_number_sequence().sudo().number_next = last_held_numbers.get(at_series, 0) + 1

    @api.model
    def _l10n_pt_get_last_numbers(self, all_at_series, domain):
        """The highest number of the invoices matching ``domain``, by series."""
        # sudo: a series shared across branches holds invoices of companies the user may not see.
        groups = self.env['account.move'].sudo()._read_group(
            [('l10n_pt_at_series_id', 'in', all_at_series.ids), *domain],
            groupby=['l10n_pt_at_series_id'],
            aggregates=['sequence_number:max'],
        )
        return {at_series.sudo(False): last_number or 0 for at_series, last_number in groups}

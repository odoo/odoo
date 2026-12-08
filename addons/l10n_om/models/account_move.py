from odoo import models


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _l10n_om_is_simplified(self):
        # Oman allows a Simplified Tax Invoice when the supplies, excluding tax, are below
        # OMR 500 (Decision No. 456/2022, article 146). Debit notes keep the Tax Invoice title.
        self.ensure_one()
        return (
            # debit_origin_id comes from account_debit_note, which l10n_om does not depend on
            not ('debit_origin_id' in self._fields and self.debit_origin_id)  # noqa: OLS03028
            and self.company_currency_id.compare_amounts(self.amount_untaxed_signed, 500) < 0
        )

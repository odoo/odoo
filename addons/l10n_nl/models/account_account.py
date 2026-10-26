from odoo import api, models


RGS_TAG_XMLID_PREFIX = 'l10n_nl_account_tag_rgs_'


class AccountAccount(models.Model):
    _inherit = 'account.account'

    @api.model
    def _l10n_nl_get_rgs_tag_ids(self):
        # The RGS tags are recognized by their xmlid, whatever the user's access to ir.model.data
        return set(self.env['ir.model.data'].sudo().search([
            ('module', '=', 'l10n_nl'),
            ('model', '=', 'account.account.tag'),
            ('name', '=like', f'{RGS_TAG_XMLID_PREFIX}%'),
        ]).mapped('res_id'))

    @api.model
    def _l10n_nl_get_default_rgs_accounts(self, company):
        """Return the accounts that are created in code rather than from the NL chart template,
        grouped by the RGS code they should carry."""
        journals = self.env['account.journal'].search([
            *self.env['account.journal']._check_company_domain(company),
            ('type', 'in', ('bank', 'cash')),
        ])
        ChartTemplate = self.env['account.chart.template'].with_company(company)
        return {
            'BLimBanRba': journals.filtered(lambda j: j.type == 'bank').default_account_id,
            'BLimKasKas': journals.filtered(lambda j: j.type == 'cash').default_account_id,
            'BLimKruSto': company.transfer_account_id,
            'BVorTusTov': company.account_journal_suspense_account_id,
            'BVorDebTus': ChartTemplate.ref('account_journal_payment_debit_account_id', raise_if_not_found=False),
            'BSchCreTus': ChartTemplate.ref('account_journal_payment_credit_account_id', raise_if_not_found=False),
            'WBedAdlKav': company.default_cash_difference_income_account_id | company.default_cash_difference_expense_account_id,
        }

    @api.model
    def _l10n_nl_apply_default_rgs_tags(self, company, accounts_to_retag=None):
        """Give the accounts created in code for a Dutch company (journal, suspense, outstanding,
        cash difference and liquidity transfer accounts) their RGS tag.

        An RGS tag already on an account is kept as the user's choice, except on `accounts_to_retag`:
        accounts that were just created, and only carry the RGS tag of the account with the closest
        lower code (see `_compute_account_tags`)."""
        accounts_to_retag = accounts_to_retag or self.env['account.account']
        rgs_tag_ids = self._l10n_nl_get_rgs_tag_ids()

        for code, accounts in self._l10n_nl_get_default_rgs_accounts(company).items():
            tag = self.env.ref(f'l10n_nl.{RGS_TAG_XMLID_PREFIX}{code}', raise_if_not_found=False)
            if not tag:
                continue
            for account in accounts:
                current_rgs_tags = account.tag_ids.filtered(lambda t: t.id in rgs_tag_ids)
                if account in accounts_to_retag or not current_rgs_tags:
                    account.tag_ids = account.tag_ids - current_rgs_tags + tag

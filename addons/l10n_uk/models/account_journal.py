from odoo import Command, api, models


class AccountJournal(models.Model):
    _inherit = 'account.journal'

    def _l10n_uk_add_micro_tag(self, company, account_vals, letter):
        """ Put the account created with a journal on its line of the micro-entity balance sheet. Without a tag, it
        would copy the tags of the account with the closest lower code: a credit card account, coded like the bank
        accounts, would end up in the current assets.
        """
        if company.account_fiscal_country_id.code == 'GB':
            account_vals.setdefault('tag_ids', []).append(
                Command.link(self.env.ref(f'l10n_uk.account_tag_uk_micro_{letter}').id),
            )
        return account_vals

    @api.model
    def _prepare_liquidity_account_vals(self, company, code, vals):
        # EXTENDS account: bank and cash accounts are current assets (C)
        account_vals = super()._prepare_liquidity_account_vals(company, code, vals)
        return self._l10n_uk_add_micro_tag(company, account_vals, 'c')

    @api.model
    def _prepare_credit_account_vals(self, company, code, vals):
        # EXTENDS account: credit card accounts are creditors falling due within one year (E)
        account_vals = super()._prepare_credit_account_vals(company, code, vals)
        return self._l10n_uk_add_micro_tag(company, account_vals, 'e')

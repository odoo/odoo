# -*- coding: utf-8 -*-

from odoo import api, fields, models, _

from .account_account import RGS_TAG_XMLID_PREFIX


class AccountJournal(models.Model):
    _inherit = 'account.journal'

    @api.model
    def _prepare_liquidity_account_vals(self, company, code, vals):
        # OVERRIDE
        account_vals = super()._prepare_liquidity_account_vals(company, code, vals)

        if company.account_fiscal_country_id.code == 'NL':
            # Ensure the newly liquidity accounts have the right account tag in order to be part
            # of the Dutch financial reports.
            account_vals.setdefault('tag_ids', [])
            account_vals['tag_ids'].append((4, self.env.ref('l10n_nl.account_tag_25').id))

            # Ensure the new liquidity accounts have the right RGS tag
            rgs_code = 'BLimKasKas' if vals.get('type') == 'cash' else 'BLimBanRba'
            if rgs_tag := self.env.ref(f'l10n_nl.{RGS_TAG_XMLID_PREFIX}{rgs_code}', raise_if_not_found=False):
                account_vals['tag_ids'].append((4, rgs_tag.id))

        return account_vals

from odoo import api, models


class AccountAccount(models.Model):
    _name = 'account.account'
    _inherit = ['account.account', 'pos.load.mixin']

    @api.model
    def _load_pos_data_fields(self, config):
        return [
            'id', 'non_trade',
        ]

    @api.model
    def _load_pos_data_domain(self, data):
        partners = data['res.partner']
        if not partners:
            return [('id', 'in', [])]
        # sudo(): partners is already access-filtered; avoid re-evaluating partner record rules.
        groups = self.env['res.partner'].sudo().with_context(active_test=False)._read_group(
            [('id', 'in', partners.ids)],
            groupby=['property_account_receivable_id'],
        )
        return [('id', 'in', [account.id for (account,) in groups if account])]

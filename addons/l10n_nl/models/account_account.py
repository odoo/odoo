from odoo import api, models


RGS_TAG_XMLID_PREFIX = 'l10n_nl_account_tag_rgs_'


class AccountAccount(models.Model):
    _inherit = 'account.account'

    @api.model
    def _l10n_nl_get_rgs_tag_ids(self):
        return set(self.env['ir.model.data'].sudo().search([
            ('module', '=', 'l10n_nl'),
            ('model', '=', 'account.account.tag'),
            ('name', '=like', f'{RGS_TAG_XMLID_PREFIX}%'),
        ]).mapped('res_id'))

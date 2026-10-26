from odoo import api, models
from odoo.exceptions import AccessError

from .account_account import RGS_TAG_XMLID_PREFIX


class AccountAccountTag(models.Model):
    _inherit = 'account.account.tag'

    def _l10n_nl_is_rgs_tags(self):
        """ Whether at least one of the tags is an RGS tag """
        return bool(self.env['ir.model.data'].sudo().search_count([
            ('module', '=', 'l10n_nl'),
            ('model', '=', 'account.account.tag'),
            ('name', '=like', f'{RGS_TAG_XMLID_PREFIX}%'),
            ('res_id', 'in', self.ids),
        ], limit=1))

    def _l10n_nl_check_rgs_tags_access(self):
        """ The RGS code of an account is read from its RGS tag: deleting or archiving one of these tags
        removes the code from every account using it, so only accounting administrators may do it. """
        if self.env.su or self.env.user.has_group('account.group_account_manager'):
            return
        if self._l10n_nl_is_rgs_tags():
            group_name = self.env.ref('account.group_account_manager').name
            raise AccessError(self.env._("Only users with the access group '%s' can delete or archive RGS tags.", group_name))

    def write(self, vals):
        if 'active' in vals and not vals['active']:
            self._l10n_nl_check_rgs_tags_access()
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_rgs_tag(self):
        self._l10n_nl_check_rgs_tags_access()

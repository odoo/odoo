from odoo import models
from odoo.exceptions import UserError


class ResUsers(models.Model):
    _inherit = 'res.users'

    def write(self, vals):
        if vals.get('password'):
            self._l10n_pt_check_password_set_by_self()
        return super().write(vals)

    def _l10n_pt_check_password_set_by_self(self):
        """
        Only the user may know their password, not even an administrator (Despacho 8632/2014 3.1.1). Superuser writes
        are allowed: users change their own password that way.
        """
        if self.env.su:
            return
        if others := self.filtered(lambda u: (
            u != self.env.user
            and u.company_ids.filtered(lambda c: c.account_fiscal_country_id.code == 'PT')
        )):
            raise UserError(self.env._(
                "You cannot set the password of %(users)s: users of a Portuguese company choose their own "
                "password, which nobody else may know. Use \"Send Password Reset Instructions\" instead.",
                users=others.mapped('name'),
            ))

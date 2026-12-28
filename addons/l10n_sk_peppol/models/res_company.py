from odoo import api, fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    income_tax_id = fields.Char(
        related='partner_id.l10n_sk_dic',
        string='DIČ',
        readonly=False,
        store=True,  # avoid changing the field's storage behavior from l10n_sk, in accordance with Odoo's stable policy
    )
    peppol_validation_token = fields.Char(
        groups="account.group_account_manager",
        help="Verification token used to authenticate the user.",
    )

    def _get_connection_params(self, peppol_identifier, public_key, auth_token):
        # EXTENDS account_peppol
        return {
            "peppol_validation_token": self.peppol_validation_token,
            **super()._get_connection_params(peppol_identifier, public_key, auth_token)
        }

    @api.model_create_multi
    def create(self, vals_list):
        # The partner is created before the company, so when the income_tax_id is False, it overwrites the partner's DIČ
        for vals in vals_list:
            if not vals.get('income_tax_id'):
                vals.pop('income_tax_id', None)
        return super().create(vals_list)

    def _get_einvoicing_tax_authority_name(self):
        self.ensure_one()
        if self.peppol_eas == '0245':
            return self.env._("the Slovak Financial Administration")
        return super()._get_einvoicing_tax_authority_name()

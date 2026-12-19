# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    l10n_th_edi_inet_staging_mode = fields.Boolean(
        string="INET Staging Mode",
        groups='base.group_system',
    )
    l10n_th_edi_inet_authorization_code = fields.Char(
        string="INET Authorization Code",
        groups='base.group_system',
    )
    l10n_th_subdistrict_id = fields.Many2one(
        comodel_name='l10n_th.subdistrict',
        string="Sub-district",
        compute='_compute_address',
        inverse='_inverse_l10n_th_subdistrict_id',
        domain="[('state_id', '=?', state_id)]",
    )

    def _get_company_root_delegated_field_names(self):
        # EXTENDS 'base': INET registers a tax ID, the branches of a company send with its account.
        return super()._get_company_root_delegated_field_names() + [
            'l10n_th_edi_inet_staging_mode',
            'l10n_th_edi_inet_authorization_code',
        ]

    def _get_company_address_field_names(self):
        # EXTENDS 'base'
        return super()._get_company_address_field_names() + ['l10n_th_subdistrict_id']

    def _inverse_l10n_th_subdistrict_id(self):
        for company in self:
            company.partner_id.l10n_th_subdistrict_id = company.l10n_th_subdistrict_id

    def _l10n_th_edi_get_branch_code(self):
        self.ensure_one()
        return self.partner_id._get_additional_identifier('TH_BRANCH_CODE') or '00000'

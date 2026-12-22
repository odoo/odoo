# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    l10n_kr_representative_name = fields.Char(related='partner_id.l10n_kr_representative_name', readonly=False)
    l10n_kr_edi_staging_mode = fields.Boolean(string="Barobill Staging Mode", groups='base.group_system')
    l10n_kr_edi_barobill_id = fields.Char(string="Barobill ID", groups='base.group_system')
    l10n_kr_edi_certificate_key = fields.Char(string="Certificate Key", groups='base.group_system')

    def _l10n_kr_edi_is_activated(self):
        self.ensure_one()
        company_sudo = self.sudo()
        return bool(
            company_sudo.account_fiscal_country_id.code == 'KR'
            and company_sudo.l10n_kr_edi_barobill_id
            and company_sudo.l10n_kr_edi_certificate_key
        )

# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    # A Yunshui user is bound to an e-tax account of one tax ID: one per company.
    l10n_cn_edi_yunshui_username = fields.Char(
        string="Yunshui Username",
        company_dependent=True,
        user_writeable=True,
        help="Your user in Aisino Yunshui, bound there to your e-tax account (电子税务局账号): "
             "you log in to the tax bureau and issue e-Fapiao with it.",
    )
    l10n_cn_edi_yunshui_relogin = fields.Boolean(
        string="Yunshui Forced Relogin",
        company_dependent=True,
        groups='base.group_system',
        help="Set when the tax bureau asked this user to log in again (3203): the next login must be forced (reloginflag).",
    )
    l10n_cn_edi_company_country_code = fields.Char(compute='_compute_l10n_cn_edi_company_country_code')

    @api.depends_context('company')
    def _compute_l10n_cn_edi_company_country_code(self):
        self.l10n_cn_edi_company_country_code = self.env.company.account_fiscal_country_id.code

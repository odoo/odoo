# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models
from odoo.exceptions import UserError

from odoo.addons.l10n_cn_edi_yunshui.tools import YunshuiClient


class ResCompany(models.Model):
    _inherit = 'res.company'

    l10n_cn_edi_inbound_red_form_last_date = fields.Date(
        string="Last Inbound Red Form Poll Date",
        copy=False,
        help="Last date reached by inbound red form catch-up polling.",
    )

    l10n_cn_edi_yunshui_identity_code = fields.Char(
        string="Yunshui Identity Code (授权码)",
        groups='base.group_system',
    )
    l10n_cn_edi_yunshui_platform_code = fields.Char(
        string="Yunshui Platform Code (组织编码)",
        groups='base.group_system',
    )
    l10n_cn_edi_yunshui_gateway = fields.Selection(
        selection=[('test', "Sandbox"), ('prod', "Production")],
        string="Yunshui Gateway",
        default='test',
        required=True,
    )
    l10n_cn_edi_yunshui_region_code = fields.Char(
        string="Yunshui Region Code (地区编码)",
        groups='base.group_system',
        help="Optional tax-bureau region code (dqbm), e.g. 4403.",
    )
    l10n_cn_edi_yunshui_relogin = fields.Boolean(
        string="Yunshui Forced Relogin",
        copy=False,
        groups='base.group_system',
        help="Set when issuing returned 3203: the next tax-bureau login must be forced (reloginflag).",
    )

    def _l10n_cn_edi_get_client(self, username=None):
        """A client acting as ``username`` in Yunshui, by default the current user's."""
        self.ensure_one()
        return YunshuiClient(self, self.env.user.l10n_cn_edi_yunshui_username if username is None else username)

    def _l10n_cn_edi_is_ready(self):
        self.ensure_one()
        company = self.sudo()
        return bool(
            company.vat
            and company.l10n_cn_edi_yunshui_identity_code
            and company.l10n_cn_edi_yunshui_platform_code,
        )

    def _l10n_cn_edi_action_login(self, invoices=None):
        self.ensure_one()
        if self not in self.env.user.company_ids:
            raise UserError(self.env._("You don't have access to this company, so you can't log it in to the tax bureau."))
        client = self._l10n_cn_edi_get_client()
        client.ensure_ready()
        if invoices and invoices.filtered(lambda move: move.company_id != self):
            raise UserError(self.env._("These invoices belong to another company. Switch to that company to log in."))
        try:
            session_state = client.get_session_state()
        except UserError:
            session_state = 'login'
        if session_state == 'verify':
            raise UserError(client._verify_error())
        wizard = self.env['l10n_cn_edi_yunshui.login'].create({
            'company_id': self.id,
            'invoice_ids': invoices.ids if invoices else [],
            'step_name': 'login',
        })
        return wizard._run_step('login') or wizard._action_reopen()

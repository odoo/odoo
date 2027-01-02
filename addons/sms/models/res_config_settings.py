from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    sms_provider = fields.Selection(related='company_id.sms_provider', required=True, readonly=False)

    def action_open_sms_iap_account(self):
        iap_account = self.env['iap.account'].get('sms')
        return iap_account.action_manage()

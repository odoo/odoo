from odoo import models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    def action_open_sms_twilio_account_manage(self):
        return self.company_id._action_open_sms_twilio_account_manage()

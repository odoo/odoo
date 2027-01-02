from odoo import _, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    sms_textsms_api_key = fields.Char(related='company_id.sms_textsms_api_key', readonly=False)
    sms_textsms_partner_code = fields.Char(related='company_id.sms_textsms_partner_code', readonly=False)
    sms_textsms_sender_transactional = fields.Char(related='company_id.sms_textsms_sender_transactional', readonly=False)
    sms_textsms_sender_promotional = fields.Char(related='company_id.sms_textsms_sender_promotional', readonly=False)

    def action_sms_textsms_check_balance(self):
        self.ensure_one()
        credit, error = self.company_id._get_textsms_api()._get_balance()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _("TextSMS"),
                'message': error or _("Remaining balance: %s", credit),
                'type': 'danger' if error else 'success',
                'sticky': False,
            },
        }

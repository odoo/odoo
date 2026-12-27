from odoo import fields, models

from odoo.addons.sms_textsms.tools.sms_api import SmsApiTextSMS


class ResCompany(models.Model):
    _inherit = 'res.company'

    sms_provider = fields.Selection(
        selection_add=[('textsms', 'Send via TextSMS')],
        ondelete={'textsms': 'set default'},
    )
    sms_textsms_api_key = fields.Char("TextSMS API Key", groups='base.group_system')
    sms_textsms_partner_code = fields.Char("TextSMS Partner ID", groups='base.group_system')
    sms_textsms_sender_transactional = fields.Char("TextSMS Transactional Sender ID", groups='base.group_system')
    sms_textsms_sender_promotional = fields.Char("TextSMS Promotional Sender ID", groups='base.group_system')

    def _get_sms_api_class(self):
        self.ensure_one()
        if self.sms_provider == 'textsms':
            return SmsApiTextSMS
        return super()._get_sms_api_class()

    def _get_textsms_api(self):
        """ TextSMS API of the company, even if it now uses another provider. """
        self.ensure_one()
        sms_api = SmsApiTextSMS(self.env)
        sms_api._set_company(self)
        return sms_api

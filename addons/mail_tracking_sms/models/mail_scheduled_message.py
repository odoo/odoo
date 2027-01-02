import json

from odoo import models


class MailScheduledMessage(models.Model):
    _inherit = 'mail.scheduled.message'

    def _get_sms_post_values(self):
        values = super()._get_sms_post_values()
        if template_id := json.loads(self.notification_parameters or '{}').get('source_sms_template_id'):
            values['source_sms_template_id'] = template_id
        return values

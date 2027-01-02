from odoo import api, models


class MailScheduledMessage(models.Model):
    _inherit = 'mail.scheduled.message'

    @api.model
    def _notification_parameters_whitelist(self):
        return super()._notification_parameters_whitelist() | {
            'source_template_id',
            'source_view_id',
        }

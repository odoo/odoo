from odoo import fields, models


class MailNotification(models.Model):
    _inherit = 'mail.notification'

    failure_type = fields.Selection(
        selection_add=[
            ('textsms_invalid_sender', 'Invalid Sender ID'),
            ('textsms_wrong_credentials', 'TextSMS Wrong Credentials'),
        ],
        ondelete={
            'textsms_invalid_sender': 'set unknown',
            'textsms_wrong_credentials': 'set unknown',
        },
    )

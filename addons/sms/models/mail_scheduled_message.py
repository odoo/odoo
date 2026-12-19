import json

from odoo import _, fields, models
from odoo.tools import html2plaintext


class MailScheduledMessage(models.Model):
    _inherit = 'mail.scheduled.message'

    send_method = fields.Selection(
        selection=[
            ('email', 'Email'),
            ('sms', 'SMS'),
        ],
        string="Send Method",
        default='email',
        required=True
    )

    def _post_message_send(self, record):
        self.ensure_one()

        if self.send_method == 'sms':
            return self.env['sms.composer']._action_send_sms_comment_record(
                record=record,
                body=html2plaintext(self.body, include_references=False) if isinstance(self.body, str) else self.body,
                subtype_id=self.env['ir.model.data']._xmlid_to_res_id('mail.mt_note') if self.is_note else False,
                **self._get_sms_post_values(),
            )

        return super()._post_message_send(record)

    def _get_sms_post_values(self):
        """ Values given to '_message_sms': recipient chosen when scheduling
        (SMS scheduled before it was stored find it when posted). """
        self.ensure_one()
        number = json.loads(self.notification_parameters or '{}').get('sms_number')
        if not number:
            return {}
        if self.partner_ids:
            return {'partner_ids': self.partner_ids.ids, 'sms_pid_to_number': dict.fromkeys(self.partner_ids.ids, number)}
        return {'sms_numbers': [number]}

    def open_edit_form(self):
        self.ensure_one()

        if self.send_method == 'sms':
            return {
                'name': _('Edit Scheduled SMS'),
                'type': 'ir.actions.act_window',
                'res_model': 'sms.composer',
                'view_mode': 'form',
                'views': [(False, 'form')],
                'target': 'new',
                'context': {
                    'default_mail_scheduled_message_id': self.id,
                    'default_body': html2plaintext(self.body, include_references=False) if isinstance(self.body, str) else self.body,
                    'dialog_size': 'medium',
                },
            }

        return super().open_edit_form()

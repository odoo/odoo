# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class EventTrackSpeaker(models.Model):
    _inherit = 'event.track.speaker'
    _mailing_enabled = True

    def _mailing_get_default_domain(self, mailing):
        return [('track_id.stage_id.is_cancel', '=', False)]

    def _mail_get_primary_email(self):
        return {
            speaker.id: speaker[fname] if (fname := speaker._get_mail_email_fname()) else (speaker.contact_email or speaker.email)
            for speaker in self
        }

    def _phone_get_number_fields(self):
        return ['contact_phone', 'phone']

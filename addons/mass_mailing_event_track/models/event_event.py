# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models, _


class EventEvent(models.Model):
    _inherit = "event.event"

    def action_mass_mailing_track_speakers(self):
        mass_mailing_action = dict(
            name='Mass Mail Attendees',
            type='ir.actions.act_window',
            res_model='mailing.mailing',
            view_mode='form',
            target='current',
            context=dict(
                default_mailing_model_id=self.env.ref('website_event_track.model_event_track_speaker').id,
                default_mailing_domain=repr([('track_id.event_id', 'in', self.ids), ('track_id.stage_id.is_cancel', '!=', True)]),
                default_subject=_("Event: %s", self.name),
                # even if excluded, consider speaker communication might be important
                # (venue, organization, ...)
                default_use_exclusion_list=False,
            ),
        )
        return mass_mailing_action

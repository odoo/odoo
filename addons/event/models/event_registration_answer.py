# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.tools import format_date, format_datetime


class EventRegistrationAnswer(models.Model):
    """ Represents the user input answer for a single event.question """
    _name = 'event.registration.answer'
    _description = 'Event Registration Answer'
    _rec_names_search = ('value_answer_id', 'value_text_box')

    question_id = fields.Many2one(
        'event.question', ondelete='restrict', required=True, index=True,
        ui_domain="[('event_ids', 'in', event_id)]")
    registration_id = fields.Many2one('event.registration', required=True, index=True, ondelete='cascade')
    partner_id = fields.Many2one('res.partner', related='registration_id.partner_id')
    event_id = fields.Many2one('event.event', related='registration_id.event_id')
    question_type = fields.Selection(related='question_id.question_type')
    value_answer_id = fields.Many2one('event.question.answer', string="Suggested answer")
    value_text_box = fields.Text('Text answer')
    value_date = fields.Date('Date answer')
    value_datetime = fields.Datetime('Datetime answer')

    _value_check = models.Constraint(
        "CHECK(value_answer_id IS NOT NULL OR COALESCE(value_text_box, '') <> '' "
        "OR value_date IS NOT NULL OR value_datetime IS NOT NULL)",
        'There must be an answer.',
    )

    # for displaying selected answers by attendees in attendees list view
    @api.depends('value_answer_id', 'question_type', 'value_text_box', 'value_date', 'value_datetime')
    @api.depends_context('lang', 'tz', 'uid')
    def _compute_display_name(self):
        for reg in self:
            if reg.question_type == 'date':
                reg.display_name = format_date(self.env, reg.value_date) if reg.value_date else False
            elif reg.question_type == 'datetime':
                reg.display_name = format_datetime(
                    self.env, reg.value_datetime, tz=self.env.context.get('tz'),
                ) if reg.value_datetime else False
            else:
                reg.display_name = reg.value_answer_id.name if reg.question_type == "simple_choice" else reg.value_text_box

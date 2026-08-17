# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from datetime import datetime, timedelta

from odoo import _, api, fields, models
from odoo.fields import Domain
from odoo.tools import SQL

from odoo.addons.mail.tools.discuss import Store


class ResPartner(models.Model):
    _inherit = 'res.partner'

    meeting_count = fields.Integer("# Meetings", compute='_compute_meeting_count')
    meeting_ids = fields.Many2many('calendar.event', 'calendar_event_res_partner_rel', 'res_partner_id',
                                   'calendar_event_id', string='Meetings', copy=False)
    meeting_next_date = fields.Date(string="Next Meeting", compute="_compute_meeting_display")
    meeting_display_label = fields.Char(compute="_compute_meeting_display")
    upcoming_meeting_ids = fields.Many2many("calendar.event", compute="_compute_upcoming_meeting_ids")

    calendar_last_notif_ack = fields.Datetime(
        'Last notification marked as read from base Calendar', default=fields.Datetime.now)

    def _compute_meeting_count(self):
        result = self._compute_meeting()
        for p in self:
            p.meeting_count = len(result.get(p.id, []))

    @api.depends('meeting_count', 'meeting_ids', 'meeting_ids.start')
    def _compute_meeting_display(self):
        upcoming_meeting_per_partner = dict(self.env['calendar.event']._read_group(
            domain=Domain.AND([
                self.env['calendar.event']._get_valid_event_domain(),
                Domain('start', '>=', fields.Datetime.now()),
            ]),
            groupby=['partner_ids'],
            aggregates=['start:min'],
        ))
        for partner in self:
            if next_meeting_start := upcoming_meeting_per_partner.get(partner):
                partner.meeting_display_label = _('Next Meeting')
                partner.meeting_next_date = fields.Datetime.context_timestamp(partner, next_meeting_start).date()
            elif partner.meeting_count:
                partner.meeting_display_label = _('Meetings')
                partner.meeting_next_date = False
            else:
                partner.meeting_display_label = _('No Meetings')
                partner.meeting_next_date = False

    def _compute_meeting(self):
        if self.ids:
            # prefetch 'parent_id'
            all_partners = self.with_context(active_test=False).search_fetch(
                [('id', 'child_of', self.ids)], ['parent_id'],
            )

            query = self.env['calendar.event']._search(self.env['calendar.event']._get_valid_event_domain())  # ir.rules will be applied
            meeting_data = self.env.execute_query(SQL("""
                SELECT res_partner_id, calendar_event_id, count(1)
                  FROM calendar_event_res_partner_rel
                 WHERE res_partner_id IN %s AND calendar_event_id IN %s
              GROUP BY res_partner_id, calendar_event_id
                """,
                all_partners._ids,
                query.subselect(),
            ))

            # Create a dict {partner_id: event_ids} and fill with events linked to the partner
            meetings = {}
            for p_id, m_id, _ in meeting_data:
                meetings.setdefault(p_id, set()).add(m_id)

            # Add the events linked to the children of the partner
            for p in self.browse(meetings.keys()):
                partner = p
                while partner.parent_id and partner.parent_id in all_partners:
                    partner = partner.parent_id
                    if partner in self:
                        meetings[partner.id] = meetings.get(partner.id, set()) | meetings[p.id]
            return {p_id: list(meetings.get(p_id, set())) for p_id in self.ids}
        return {}

    def _compute_upcoming_meeting_ids(self):
        self.upcoming_meeting_ids = False
        partners = self.filtered("id")  # new records have no meetings yet
        if not partners:
            return

        now = self.env.cr.now()
        attendees = self.env["calendar.attendee"].search_fetch(
            [
                ("state", "=", "accepted"),
                ("event_id.active", "=", True),
                ("event_id.show_as", "=", "busy"),
                ("event_id.effective_privacy", "=", "public"),
                ("event_id.allday", "=", False),
                ("event_id.start", "<=", now + timedelta(days=1)),
                ("event_id.stop", ">=", now),
                ("partner_id", "in", partners.ids),
            ],
            ["partner_id", "event_id"],
        )
        attendees.event_id.fetch(["start", "stop"])

        for partner, partner_attendees in attendees.grouped("partner_id").items():
            partner.upcoming_meeting_ids = partner_attendees.event_id

    def get_attendee_detail(self, meeting_ids):
        """ Return a list of dict of the given meetings with the attendees details
            Used by:

            - many2many_attendee.js: Many2ManyAttendee
            - calendar_model.js (calendar.CalendarModel)
        """
        attendees_details = []
        meetings = self.env['calendar.event'].browse(filter(None, meeting_ids))
        for attendee in meetings.attendee_ids:
            if attendee.partner_id not in self:
                continue
            attendee_is_organizer = self.env.user == attendee.event_id.user_id and attendee.partner_id == self.env.user.partner_id
            attendees_details.append({
                'id': attendee.partner_id.id,
                'name': attendee.partner_id.display_name,
                'status': attendee.state,
                'event_id': attendee.event_id.id,
                'attendee_id': attendee.id,
                'is_alone': attendee.event_id.is_organizer_alone and attendee_is_organizer,
                # attendees data is sorted according to this key in JS.
                'is_organizer': 1 if attendee.partner_id == attendee.event_id.user_id.partner_id else 0,
                'is_internal': not attendee.partner_id.partner_share,
            })
        return attendees_details

    def _creation_message(self):
        self.ensure_one()
        if self.env.context.get('mail_create_log_from_calendar_sync'):
            return _('Contact created through Calendar sync.')
        return super()._creation_message()

    @api.model
    def _set_calendar_last_notif_ack(self):
        partner = self.env['res.users'].browse(self.env.context.get('uid', self.env.uid)).partner_id
        partner.write({'calendar_last_notif_ack': datetime.now()})

    def action_schedule_meeting(self):
        self.ensure_one()
        partner_ids = self.ids
        partner_ids.append(self.env.user.partner_id.id)
        action = self.env["ir.actions.actions"]._for_xml_id("calendar.action_calendar_event")
        action['context'] = {
            'default_partner_ids': partner_ids,
            'calendar_include_user_events': True,
        }
        if not self.meeting_next_date and self.meeting_count:
            action['views'] = sorted(action['views'], key=lambda view: view[1] != 'list')
        action['domain'] = Domain.AND([
            self.env['calendar.event']._get_valid_event_domain(),
            Domain(['|', ('id', 'in', self._compute_meeting()[self.id]), ('partner_ids', 'in', self.ids)]),
        ])
        return action

    def _store_partner_fields(self, res: Store.FieldList):
        super()._store_partner_fields(res)
        odoobot_id = self.env["ir.model.data"]._xmlid_to_res_id("base.partner_root")
        res.many(
            "upcoming_meeting_ids", ["start", "stop"], predicate=lambda p: p.id != odoobot_id, internal=True,
        )

    def _store_avatar_card_fields(self, res: Store.FieldList):
        super()._store_avatar_card_fields(res)
        odoobot_id = self.env["ir.model.data"]._xmlid_to_res_id("base.partner_root")
        res.many(
            "upcoming_meeting_ids", ["start", "stop"], predicate=lambda p: p.id != odoobot_id, internal=True,
        )

    def _get_busy_calendar_events(self, start_datetime, end_datetime):
        """Get a mapping from partner id to attended events intersecting with the time interval.
        The events are retrieved as sudo-ed recordsets to ensure we can read the private 'partner_ids' field.

        :rtype: dict[int, <calendar.event>]
        """
        # Sudo is used to ensure that we get the 'partner_ids' field even on private events, otherwise
        # they would be ignored in the loop below.
        events = self.env['calendar.event'].search([
            ('stop', '>=', start_datetime.replace(tzinfo=None)),
            ('start', '<=', end_datetime.replace(tzinfo=None)),
            ('partner_ids', 'in', self.ids),
            ('show_as', '=', 'busy'),
        ])

        event_by_partner_id = defaultdict(lambda: self.env['calendar.event'])
        for event in events.sudo():
            for partner in event.partner_ids:
                event_by_partner_id[partner.id] |= event
        return dict(event_by_partner_id)

# Part of Odoo. See LICENSE file for full copyright and licensing details.

import datetime
from zoneinfo import ZoneInfo

from odoo import api, Command, fields, models, modules, _
from odoo.addons.mail.tools.discuss import Store
from odoo.fields import Domain


class ResUsers(models.Model):
    _inherit = 'res.users'

    calendar_user_ids = fields.One2many('calendar.user', 'user_id')
    calendar_ids = fields.One2many('calendar.calendar', compute='_compute_calendar_ids', readonly=False, user_writeable=True)
    owned_calendar_ids = fields.One2many('calendar.calendar', compute='_compute_calendar_ids')
    writable_calendar_ids = fields.One2many('calendar.calendar', compute='_compute_calendar_ids')
    primary_calendar_id = fields.Many2one('calendar.calendar', compute='_compute_primary_calendar', store=True)

    @api.depends('calendar_user_ids.is_primary', 'calendar_user_ids.access_role', 'calendar_user_ids.calendar_id')
    def _compute_primary_calendar(self):
        for user in self:
            user.primary_calendar_id = user.calendar_user_ids.filtered(
                lambda l: l.is_primary and l.access_role == 'owner').calendar_id

    @api.depends('calendar_user_ids')
    def _compute_calendar_ids(self):
        calendar_user_records = self.env['calendar.user'].sudo().search([('user_id', 'in', self.ids)])
        for user in self:
            user.calendar_ids = calendar_user_records.filtered(lambda l: l.user_id.id == user.id).calendar_id
            user.owned_calendar_ids = calendar_user_records.filtered(
                lambda l: l.user_id.id == user.id and l.access_role == 'owner').calendar_id
            user.writable_calendar_ids = calendar_user_records.filtered(
                lambda l: l.user_id.id == user.id and l.access_role in ('owner', 'writer')).calendar_id

    @api.model
    def _find_or_create_primary_calendar(self):
        self.ensure_one()
        if self.primary_calendar_id:
            return self.primary_calendar_id

        self._generate_primary_calendar()
        # Field should be recomputed after the creation of the primary calendar
        return self.primary_calendar_id

    def _generate_primary_calendar(self):
        self.env['calendar.calendar'].sudo().create([
            {
                'name': user.display_name,
                'calendar_default_privacy': self.env['ir.config_parameter'].sudo().get_str('calendar.default_privacy', 'public'),
                'calendar_user_ids': [Command.create({
                    'user_id': user.id,
                    'is_primary': True,
                    'access_role': 'owner',
                    'is_filter_active': True,
                    'is_filter_checked': True,
                    'name': user.display_name,
                })],
            }
            for user in self
        ])

    def get_selected_calendars_partner_ids(self, include_user=True):
        """
        Retrieves the partner IDs of the attendees selected in the calendar view.

        :param bool include_user: Determines whether to include the current user's partner ID in the results.
        :return: A list of integer IDs representing the partners selected in the calendar view.
                 If 'include_user' is True, the list will also include the current user's partner ID.
        :rtype: list
        """
        self.ensure_one()
        partner_ids = self.env['calendar.filters'].search([
            ('user_id', '=', self.id),
        ]).partner_id.ids

        if include_user:
            partner_ids += [self.env.user.partner_id.id]
        return partner_ids

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        users.filtered(lambda u: not u.share)._generate_primary_calendar()
        return users

    def _systray_get_calendar_event_domain(self):
        # Determine the domain for which the users should be notified. This method sends notification to
        # events for which there's a reminder set and occurring between now and the end of the day.
        # Note that "now" needs to be computed in the user TZ and converted into UTC to compare with the records values
        # and "the end of the day" needs also conversion. Otherwise TZ diverting a lot from UTC would send notification
        # for events occurring tomorrow.
        # The user is notified if the start is occurring between now and the end of the day
        # if the event is not finished.
        #   |           |
        #   |===========|===> DAY A (`start_dt`): now in the user TZ
        #   |           |
        #   |           | <--- `start_dt_utc`: now is on the right if the user lives
        #   |           |               in West Longitude (America for example)
        #   |           |
        #   |  -------  | <--- `start`: the start of the event (in UTC)
        #   | | event | |
        #   |  -------  | <--- `stop`: the stop of the event (in UTC)
        #   |           |
        #   |           |
        #   |           | <--- `stop_dt_utc` = `stop_dt` if user lives in an area of East longitude (positive shift compared to UTC, Belgium for example)
        #   |           |
        #   |           |
        #   |-----------| <--- `stop_dt` = end of the day for DAY A from user point of view (23:59 in this TZ)
        #   |===========|===> DAY B
        #   |           |
        #   |           | <--- `stop_dt_utc` = `stop_dt` if user lives in an area of West longitude (positive shift compared to UTC, America for example)
        #   |           |
        start_dt_utc = start_dt = datetime.datetime.now(datetime.UTC)
        stop_dt_utc = datetime.datetime.combine(start_dt_utc.date(), datetime.time.max.replace(tzinfo=datetime.UTC))

        tz = self.env.user.tz
        if tz:
            user_tz = ZoneInfo(tz)
            start_dt = start_dt_utc.astimezone(user_tz)
            stop_dt = datetime.datetime.combine(start_dt.date(), datetime.time.max.replace(tzinfo=user_tz, fold=1))
            stop_dt_utc = stop_dt.astimezone(datetime.UTC)

        start_date = start_dt.date()

        current_user_non_declined_attendee_ids = self.env['calendar.attendee']._search([
            ('partner_id', '=', self.env.user.partner_id.id),
            ('state', '!=', 'declined'),
        ])

        is_today_allday = Domain.AND([
            Domain('allday', '=', True),
            Domain('start_date', '=', fields.Date.to_string(start_date)),
        ])
        is_today_ongoing_or_future = Domain.AND([
            Domain.OR([
                Domain('start', '>=', fields.Datetime.to_string(start_dt_utc)),
                Domain('stop', '>=', fields.Datetime.to_string(start_dt_utc)),
            ]),
            Domain('start', '<=', fields.Datetime.to_string(stop_dt_utc)),
        ])

        return Domain.AND([
            Domain('alarm_ids', "!=", False),
            Domain('attendee_ids', 'in', current_user_non_declined_attendee_ids),
            Domain.OR([
                is_today_allday,
                is_today_ongoing_or_future,
            ])
        ])

    @api.model
    def _get_activity_groups(self):
        res = super()._get_activity_groups()
        EventModel = self.env['calendar.event']
        meetings_lines = EventModel.search_read(
            self._systray_get_calendar_event_domain(),
            ['id', 'start', 'name', 'allday'],
            order='start',
            limit=2,
        )
        if meetings_lines:
            meeting_label = _("Upcoming Meetings")
            meetings_systray = {
                'id': self.env['ir.model']._get('calendar.event').id,
                'type': 'meeting',
                'name': meeting_label,
                'is_today_meetings': True,
                'model': 'calendar.event',
                'icon': modules.module.get_module_icon(EventModel._original_module),
                'domain': [('active', 'in', [True, False])],
                'meetings': meetings_lines,
                "view_type": EventModel._systray_view,
            }
            res.insert(0, meetings_systray)
        return res

    @api.model
    def check_calendar_credentials(self):
        return {}

    def check_synchronization_status(self):
        return {}

    @api.model
    def get_calendar_sync_email(self):
        """Meant to be overridden by a specific calendar provider"""
        return False

    @api.model
    def get_calendar_model_data(self):
        return {
            'credential_status': self.env.user.check_calendar_credentials(),
            'sync_status': self.env.user.check_synchronization_status(),
            'sync_email': self.env.user.get_calendar_sync_email(),
            'default_duration': self.env['calendar.event'].get_default_duration(),
        }

    def _has_any_active_synchronization(self):
        """
        Overridable method for checking if user has any synchronization active in inherited modules.

        :return: boolean indicating if any synchronization is active.
        """
        return False

    def _store_im_status_fields(self, res: Store.FieldList):
        super()._store_im_status_fields(res)
        # sudo: res.partner - portal users can read their own flag, which is restricted to group_user
        res.attr("is_in_meeting", lambda u: u.partner_id.sudo().is_in_meeting, version=False)

    @api.model
    def _add_im_status_changes(self, stores, since, until):
        super()._add_im_status_changes(stores, since, until)
        # sudo: calendar.attendee - im_status flags are sent to the internal presence channels
        attendees = (
            self.env["calendar.attendee"]
            .sudo()
            .search(self.env["res.partner"]._get_busy_attendee_domain_between(since, until))
        )

        def busy_at(dt):
            return attendees.filtered(lambda a: a._is_busy_at(dt)).partner_id

        busy_since, busy_until = busy_at(since), busy_at(until)
        for is_in_meeting, partners in (
            (True, busy_until - busy_since),
            (False, busy_since - busy_until),
        ):
            for user in partners.user_ids.filtered(lambda u: not u.share):
                stores[user, "presence_internal"].add(
                    user,
                    lambda res, value=is_in_meeting: res.attr("is_in_meeting", value, version=False),
                )

    @api.model
    def _send_is_in_meeting(self, partners):
        """Send the current is_in_meeting value of ``partners`` on their internal presence
        channel.

        Used when an event or attendee is edited in a way that changes whether someone
        is in a meeting right now, e.g. adding them to an ongoing event or deleting it.
        The im_status cron only picks up meetings that start or end as time passes, so
        it would miss these changes.
        """
        if not partners:
            return
        partners.invalidate_recordset(["is_in_meeting"])
        stores = Store.Stores()
        for user in partners.user_ids.filtered(lambda u: not u.share):
            stores[user, "presence_internal"].add(
                user,
                lambda res, value=user.partner_id.is_in_meeting: res.attr("is_in_meeting", value, version=False),
            )

    @api.model
    def _get_next_im_status_change(self, after):
        next_changes = [super()._get_next_im_status_change(after)]
        # sudo: calendar.event - im_status flags are sent to the internal presence channels
        events_sudo = self.env["calendar.event"].sudo()
        busy = Domain("attendee_ids", "any", self.env["res.partner"]._get_busy_attendee_domain())
        for field, operator in [("start", ">"), ("stop", ">=")]:
            event = events_sudo.search(
                busy & Domain("allday", "=", False) & Domain(field, operator, after),
                order=field,
                limit=1,
            )
            next_changes.append(event[field])
        # all-day events change at their attendees' local midnights: take those of the
        # coming day; a later event can't change anything before its first day starts
        # in UTC+14, the cron looks again then
        day = datetime.timedelta(days=1)
        attendees = (
            self.env["calendar.attendee"]
            .sudo()
            .search(
                self.env["res.partner"]._get_busy_attendee_domain_between(after, after + day)
                & Domain("event_id.allday", "=", True)
            )
        )
        for attendee in attendees:
            next_changes += [dt for dt in attendee._get_busy_interval() if dt >= after]
        later = events_sudo.search(
            busy & Domain("allday", "=", True) & Domain("start_date", ">", (after + day).date() + day),
            order="start_date",
            limit=1,
        )
        if later:
            next_changes.append(
                datetime.datetime.combine(later.start_date, datetime.time.min) - datetime.timedelta(hours=14)
            )
        return min(filter(None, next_changes), default=None)

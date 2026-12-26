# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
from collections import defaultdict
from datetime import timedelta, UTC
from random import randint
from textwrap import shorten
from zoneinfo import ZoneInfo

import werkzeug.urls
from markupsafe import Markup

from odoo import api, fields, models, tools
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools import SQL
from odoo.tools.mail import email_normalize, html_to_inner_content, is_html_empty
from odoo.tools.translate import _, html_translate

_logger = logging.getLogger(__name__)

try:
    import vobject
except ImportError:
    _logger.warning("`vobject` Python module not found, iCal file generation disabled. Consider installing this module if you want to generate iCal files")
    vobject = None

GOOGLE_CALENDAR_URL = 'https://www.google.com/calendar/render?'


class EventTrack(models.Model):
    _name = 'event.track'
    _description = 'Event Track'
    _order = 'priority desc, date'
    _inherit = [
        'mail.thread',
        'mail.activity.mixin',
        'website.seo.metadata',
        'website.published.mixin',
        'website.searchable.mixin'
    ]

    @api.model
    def _get_default_stage_id(self):
        return self.env['event.track.stage'].search([], limit=1).id

    # description
    name = fields.Char('Title', required=True, translate=True, tracking=True)
    event_id = fields.Many2one('event.event', 'Event', required=True, index=True)
    active = fields.Boolean(default=True)
    user_id = fields.Many2one('res.users', 'Responsible', tracking=True, default=lambda self: self.env.user)
    company_id = fields.Many2one('res.company', related='event_id.company_id')
    tag_ids = fields.Many2many('event.track.tag', string='Tags')
    description = fields.Html(translate=html_translate, sanitize_attributes=False, sanitize_form=False)
    color = fields.Integer('Agenda Color')
    priority = fields.Selection([
        ('0', 'Low'), ('1', 'Medium'),
        ('2', 'High'), ('3', 'Highest')],
        'Priority', required=True, default='1')
    # management
    stage_id = fields.Many2one(
        'event.track.stage', string='Stage', ondelete='restrict',
        index=True, copy=False, default=_get_default_stage_id,
        group_expand='_read_group_expand_full',  # Always display all stages
        required=True, tracking=True)
    legend_blocked = fields.Char(related='stage_id.legend_blocked',
        string='Kanban Blocked Explanation', readonly=True)
    legend_done = fields.Char(related='stage_id.legend_done',
        string='Kanban Valid Explanation', readonly=True)
    legend_normal = fields.Char(related='stage_id.legend_normal',
        string='Kanban Ongoing Explanation', readonly=True)
    kanban_state = fields.Selection([
        ('normal', 'Grey'),
        ('done', 'Green'),
        ('blocked', 'Red')], string='Kanban State',
        copy=False, default='normal', required=True,
        help="A track's kanban state indicates special situations affecting it:\n"
             " * Grey is the default situation\n"
             " * Red indicates something is preventing the progress of this track\n"
             " * Green indicates the track is ready to be pulled to the next stage")
    kanban_state_label = fields.Char(
        string='Kanban State Label', compute='_compute_kanban_state_label', store=True,
        tracking=True)
    # speaker information
    speaker_ids = fields.One2many('event.track.speaker', 'track_id', 'Speakers', copy=True)
    speaker_names = fields.Char('Speaker Names', compute='_compute_speaker_names')
    speaker_has_biography = fields.Boolean('Speaker Has Biography', compute='_compute_speaker_has_biography')
    speaker_partner_ids = fields.Many2many(
        'res.partner', compute='_compute_speaker_partner_ids', string='Speaker Contacts')
    location_id = fields.Many2one('event.track.location', 'Location')
    # time information
    date = fields.Datetime('Track Date', compute='_compute_date', inverse="_inverse_date", store=True)
    date_end = fields.Datetime('Track End Date', compute='_compute_end_date', inverse="_inverse_end_date", store=True)
    duration = fields.Float('Duration', default=0.5)
    # conflicts
    conflicting_track_ids = fields.Many2many(
        'event.track', string='Conflicting Tracks', compute='_compute_conflicts')
    conflict_count = fields.Integer('# Conflicts', compute='_compute_conflicts')
    has_conflict = fields.Boolean(
        'Has Conflict', compute='_compute_conflicts', search='_search_has_conflict')
    has_location_conflict = fields.Boolean('Location Double-Booked', compute='_compute_conflicts')
    has_speaker_conflict = fields.Boolean('Speaker Double-Booked', compute='_compute_conflicts')
    conflict_speaker_names = fields.Char('Double-Booked Speakers', compute='_compute_conflicts')
    is_track_live = fields.Boolean(
        'Is Track Live', compute='_compute_track_time_data')
    is_track_soon = fields.Boolean(
        'Is Track Soon', compute='_compute_track_time_data')
    is_track_today = fields.Boolean(
        'Is Track Today', compute='_compute_track_time_data')
    is_track_upcoming = fields.Boolean(
        'Is Track Upcoming', compute='_compute_track_time_data')
    is_track_done = fields.Boolean(
        'Is Track Done', compute='_compute_track_time_data')
    is_one_day = fields.Boolean(compute='_compute_field_is_one_day')
    track_start_remaining = fields.Integer(
        'Minutes before track starts', compute='_compute_track_time_data',
        help="Remaining time before track starts (seconds)")
    track_start_relative = fields.Integer(
        'Minutes compare to track start', compute='_compute_track_time_data',
        help="Relative time compared to track start (seconds)")
    # frontend description
    website_image = fields.Image(string="Website Image", max_width=1024, max_height=1024)
    website_image_url = fields.Char(
        string='Image URL', compute='_compute_website_image_url',
        compute_sudo=True, store=False)
    header_visible = fields.Boolean(related='event_id.header_visible', readonly=False)
    footer_visible = fields.Boolean(related='event_id.footer_visible', readonly=False)
    # wishlist / visitors management
    event_track_visitor_ids = fields.One2many(
        'event.track.visitor', 'track_id', string="Track Visitors",
        groups="event.group_event_user")
    is_reminder_on = fields.Boolean('Is Reminder On', compute='_compute_is_reminder_on')
    wishlist_visitor_ids = fields.Many2many(
        'website.visitor', string="Visitor Wishlist",
        compute="_compute_wishlist_visitor_ids", compute_sudo=True,
        search="_search_wishlist_visitor_ids",
        groups="event.group_event_user")
    wishlist_visitor_count = fields.Integer(
        string="# Wishlisted",
        compute="_compute_wishlist_visitor_ids", compute_sudo=True,
        groups="event.group_event_user")
    wishlisted_by_default = fields.Boolean(
        string='Always Wishlisted',
        help="""If set, the talk will be set as favorite for each attendee registered to the event.""")
    # Call to action
    website_cta = fields.Boolean('Magic Button',
                                 help="Display a Call to Action button to your Attendees while they watch your Track.")
    website_cta_title = fields.Char('Button Title')
    website_cta_url = fields.Char('Button Target URL')
    website_cta_delay = fields.Integer('Show Button')
    # time information for CTA
    is_website_cta_live = fields.Boolean(
        'Is CTA Live', compute='_compute_cta_time_data',
        help="CTA button is available")
    website_cta_start_remaining = fields.Integer(
        'Minutes before CTA starts', compute='_compute_cta_time_data',
        help="Remaining time before CTA starts (seconds)")

    @api.depends('name')
    def _compute_website_url(self):
        super()._compute_website_url()
        for track in self:
            if track.id:
                track.website_url = '/event/%s/track/%s' % (self.env['ir.http']._slug(track.event_id), self.env['ir.http']._slug(track))

    # STAGES

    @api.depends('stage_id', 'kanban_state')
    def _compute_kanban_state_label(self):
        for track in self:
            if track.kanban_state == 'normal':
                track.kanban_state_label = track.stage_id.legend_normal
            elif track.kanban_state == 'blocked':
                track.kanban_state_label = track.stage_id.legend_blocked
            else:
                track.kanban_state_label = track.stage_id.legend_done

    # SPEAKER

    @api.depends('speaker_ids.sequence', 'speaker_ids.name')
    def _compute_speaker_names(self):
        for track in self:
            # sorted as the cached order is not updated when a sequence changes
            track.speaker_names = ', '.join(track.speaker_ids.sorted().filtered('name').mapped('name'))

    @api.depends('speaker_ids.biography')
    def _compute_speaker_has_biography(self):
        for track in self:
            track.speaker_has_biography = any(not is_html_empty(speaker.biography) for speaker in track.speaker_ids)

    @api.depends('speaker_ids.partner_id')
    def _compute_speaker_partner_ids(self):
        for track in self:
            track.speaker_partner_ids = track.speaker_ids.partner_id

    # TIME

    @api.depends('date_end', 'duration')
    def _compute_date(self):
        for track in self:
            if track.date_end:
                delta = timedelta(minutes=60 * track.duration)
                track.date = track.date_end - delta
            else:
                track.date = False

    def _inverse_date(self):
        for track in self:
            if track.date and track.date_end:
                track.duration = (track.date_end - track.date).total_seconds() / 3600

    @api.depends('date', 'duration')
    def _compute_end_date(self):
        for track in self:
            if track.date:
                delta = timedelta(minutes=60 * track.duration)
                track.date_end = track.date + delta
            else:
                track.date_end = False

    def _inverse_end_date(self):
        for track in self:
            if track.date and track.date_end:
                track.duration = (track.date_end - track.date).total_seconds() / 3600

    # CONFLICTS

    @api.depends('date', 'date_end', 'active', 'stage_id.is_cancel', 'event_id', 'location_id',
                 'speaker_ids.partner_id', 'speaker_ids.email', 'speaker_ids.name')
    def _compute_conflicts(self):
        conflicts = self._get_conflict_data()
        for track in self:
            data = conflicts.get(track)
            others = self.env['event.track'].browse(sorted(data['track_ids'])) if data else self.env['event.track']
            track.conflicting_track_ids = others
            track.conflict_count = len(others)
            track.has_conflict = bool(others)
            track.has_location_conflict = bool(data and data['location'])
            track.has_speaker_conflict = bool(data and data['speaker'])
            track.conflict_speaker_names = ', '.join(sorted(data['speaker_names'])) if data and data['speaker_names'] else False

    def _search_has_conflict(self, operator, value):
        """ Same rules as '_compute_conflicts', in SQL: tracks are booked by
        their location (per event) and by their speakers (contact or email,
        across events), and conflict when two bookings of the same resource
        overlap. Formatted emails are matched on their address. """
        if operator != 'in' or list(value) != [True]:
            return NotImplemented
        self.env['event.track'].flush_model(['active', 'date', 'date_end', 'event_id', 'location_id', 'stage_id'])
        self.env['event.track.stage'].flush_model(['is_cancel'])
        self.env['event.track.speaker'].flush_model(['track_id', 'partner_id', 'email'])
        rows = self.env.execute_query(SQL(r"""
            WITH candidate AS (
                SELECT track.id, track.event_id, track.location_id, track.date, track.date_end
                  FROM event_track track
             LEFT JOIN event_track_stage stage ON stage.id = track.stage_id
                 WHERE track.active
                   AND track.date_end > track.date
                   AND track.date_end > %(now)s
                   AND stage.is_cancel IS NOT TRUE
            ), booking AS (
                SELECT candidate.id AS track_id, 'location-' || candidate.event_id || '-' || candidate.location_id AS resource
                  FROM candidate
                 WHERE candidate.location_id IS NOT NULL
                 UNION
                SELECT speaker.track_id, 'partner-' || speaker.partner_id
                  FROM event_track_speaker speaker
                  JOIN candidate ON candidate.id = speaker.track_id
                 WHERE speaker.partner_id IS NOT NULL
                 UNION
                SELECT speaker.track_id, 'email-' || COALESCE(
                           SUBSTRING(LOWER(speaker.email) FROM '<\s*([^<>\s]+@[^<>\s]+)\s*>'),
                           LOWER(TRIM(speaker.email)))
                  FROM event_track_speaker speaker
                  JOIN candidate ON candidate.id = speaker.track_id
                 WHERE speaker.email LIKE '%%@%%'
            )
            SELECT DISTINCT booking.track_id
              FROM booking
              JOIN booking other ON other.resource = booking.resource AND other.track_id != booking.track_id
              JOIN candidate track ON track.id = booking.track_id
              JOIN candidate other_track ON other_track.id = other.track_id
             WHERE track.date < other_track.date_end
               AND other_track.date < track.date_end
        """, now=fields.Datetime.now()))
        return Domain('id', 'in', [track_id for (track_id,) in rows])

    def _is_conflict_candidate(self):
        self.ensure_one()
        return bool(
            self.active
            and self.date and self.date_end and self.date_end > self.date
            and self.date_end > fields.Datetime.now()
            and not self.stage_id.is_cancel,
        )

    @api.model
    def _get_speaker_booking_keys(self, speaker):
        """ A speaker is identified by their contact and by their email, so
        that a speaker only typed with an email (e.g. coming from a website
        proposal) is matched with the same person linked to a contact. """
        keys = set()
        if speaker.partner_id:
            keys.add(('partner', speaker.partner_id.id))
        if email := email_normalize(speaker.email):
            keys.add(('email', email))
        return keys

    @api.model
    def _conflict_sweep(self, tracks):
        """ Return {track: {'track_ids': set, 'location': bool, 'speaker': bool, 'speaker_names': set}}
        for the given tracks, compared with each other. A location is booked
        per event, a speaker across all events. """
        bookings = defaultdict(list)  # resource -> [(track, speaker or None)]
        for track in tracks:
            if track.location_id:
                bookings['location', track.event_id.id, track.location_id.id].append((track, None))
            for speaker in track.speaker_ids:
                for key in self._get_speaker_booking_keys(speaker):
                    bookings['speaker', *key].append((track, speaker))

        result = defaultdict(lambda: {'track_ids': set(), 'location': False, 'speaker': False, 'speaker_names': set()})
        for (kind, *_res_ids), booked in bookings.items():
            booked.sort(key=lambda booking: booking[0].date)
            running = []  # bookings still going on while sweeping in start order
            for track, speaker in booked:
                running = [booking for booking in running if booking[0].date_end > track.date]
                for other, other_speaker in running:
                    if other == track:  # same person listed twice on the same track
                        continue
                    for first, first_speaker, second in ((track, speaker, other), (other, other_speaker, track)):
                        data = result[first]
                        # for an unsaved record, report the stored id of the other one
                        data['track_ids'].add(second._origin.id or second.id)
                        if kind == 'location':
                            data['location'] = True
                        else:
                            data['speaker'] = True
                            if speaker_name := first_speaker.name or first_speaker.partner_id.display_name:
                                data['speaker_names'].add(speaker_name)
                running.append((track, speaker))
        return result

    def _get_conflict_data(self):
        candidates = self.filtered(lambda track: track._is_conflict_candidate())
        if not candidates or not (candidates.location_id or candidates.speaker_ids):
            return {}
        same_location = (
            Domain('location_id', 'in', candidates.location_id.ids)
            & Domain('event_id', 'in', candidates.event_id.ids)
        )
        # broad email match (stored emails may be formatted), refined by the sweep
        emails = {email for email in map(email_normalize, candidates.speaker_ids.mapped('email')) if email}
        same_speaker = Domain.OR([
            Domain('speaker_ids.partner_id', 'in', candidates.speaker_ids.partner_id.ids),
            *(Domain('speaker_ids.email', 'ilike', email) for email in emails),
        ])
        others = self.env['event.track'].search(
            Domain('date', '<', max(candidates.mapped('date_end')))
            & Domain('date_end', '>', max(min(candidates.mapped('date')), fields.Datetime.now()))
            & Domain('stage_id.is_cancel', '=', False)
            & Domain('id', 'not in', candidates._origin.ids)
            & (same_location | same_speaker),
        )
        pool = candidates | others.filtered(lambda track: track._is_conflict_candidate())
        return self._conflict_sweep(pool)

    # FRONTEND DESCRIPTION

    @api.depends('website_image')
    def _compute_website_image_url(self):
        for track in self:
            if track.website_image:
                track.website_image_url = self.env['website'].image_url(track, 'website_image', size=1024)
            else:
                track.website_image_url = '/website_event_track/static/src/img/event_track_default_%d.jpeg' % (track.id % 2)

    # WISHLIST / VISITOR MANAGEMENT

    @api.depends('wishlisted_by_default', 'event_track_visitor_ids.visitor_id',
                 'event_track_visitor_ids.partner_id', 'event_track_visitor_ids.is_wishlisted',
                 'event_track_visitor_ids.is_blacklisted')
    @api.depends_context('uid')
    def _compute_is_reminder_on(self):
        current_visitor = self.env['ir.http']._get_visitor_from_request()
        if self.env.user._is_public() and not current_visitor:
            for track in self:
                track.is_reminder_on = track.wishlisted_by_default
        else:
            if self.env.user._is_public():
                domain = [('visitor_id', '=', current_visitor.id)]
            elif current_visitor:
                domain = [
                    '|',
                    ('partner_id', '=', self.env.user.partner_id.id),
                    ('visitor_id', '=', current_visitor.id)
                ]
            else:
                domain = [('partner_id', '=', self.env.user.partner_id.id)]

            event_track_visitors = self.env['event.track.visitor'].sudo().search_fetch(
                Domain.AND([
                    domain,
                    [('track_id', 'in', self.ids)]
                ]), field_names=['track_id', 'is_wishlisted', 'is_blacklisted']
            )

            wishlist_map = {
                track_visitor.track_id.id: {
                    'is_wishlisted': track_visitor.is_wishlisted,
                    'is_blacklisted': track_visitor.is_blacklisted
                } for track_visitor in event_track_visitors
            }
            for track in self:
                if wishlist_map.get(track.id):
                    track.is_reminder_on = wishlist_map.get(track.id)['is_wishlisted'] or (track.wishlisted_by_default and not wishlist_map[track.id]['is_blacklisted'])
                else:
                    track.is_reminder_on = track.wishlisted_by_default

    @api.depends('event_track_visitor_ids.visitor_id', 'event_track_visitor_ids.is_wishlisted')
    def _compute_wishlist_visitor_ids(self):
        """Compute the number of track visitors, and the associated website visitors.

        Note that there may be more track visitors than visitors, as some may be linked to partners.
        """
        results = self.env['event.track.visitor']._read_group(
            [('track_id', 'in', self.ids), ('is_wishlisted', '=', True)],
            ['track_id'],
            ['visitor_id:recordset', '__count'],
        )
        track_visitor_data = {track.id: (visitors, visitor_count) for track, visitors, visitor_count in results}
        for track in self:
            visitors, visitor_count = track_visitor_data.get(track.id, (self.env['website.visitor'], 0))
            track.wishlist_visitor_ids = visitors
            track.wishlist_visitor_count = visitor_count

    def _search_wishlist_visitor_ids(self, operator, operand):
        if operator in ('not in', 'not any'):
            raise UserError(self.env._("Unsupported 'Not In' operation on track wishlist visitors"))

        subquery = self.env['event.track.visitor'].sudo()._search([
            ('visitor_id', operator, operand),
            ('is_wishlisted', '=', True)
        ])
        return [('id', 'in', subquery.subselect(subquery.table.track_id))]

    # TIME

    @api.depends('date', 'date_end')
    def _compute_track_time_data(self):
        """ Compute start and remaining time for track itself. Do everything in
        UTC as we compute only time deltas here. """
        now_utc = fields.Datetime.now().replace(microsecond=0, tzinfo=UTC)
        for track in self:
            if not (track.date or track.date_end):
                track.is_track_live = track.is_track_soon = track.is_track_today = track.is_track_upcoming = track.is_track_done = False
                track.track_start_relative = track.track_start_remaining = 0
                continue
            date_begin_utc = track.date.replace(tzinfo=UTC)
            date_end_utc = track.date_end.replace(tzinfo=UTC)
            track.is_track_live = date_begin_utc <= now_utc < date_end_utc
            track.is_track_soon = (date_begin_utc - now_utc).total_seconds() < 30*60 if date_begin_utc > now_utc else False
            track.is_track_today = date_begin_utc.date() == now_utc.date()
            track.is_track_upcoming = date_begin_utc > now_utc
            track.is_track_done = date_end_utc <= now_utc
            if date_begin_utc >= now_utc:
                track.track_start_relative = int((date_begin_utc - now_utc).total_seconds())
                track.track_start_remaining = track.track_start_relative
            else:
                track.track_start_relative = int((now_utc - date_begin_utc).total_seconds())
                track.track_start_remaining = 0

    @api.depends('date', 'date_end', 'website_cta', 'website_cta_delay')
    def _compute_cta_time_data(self):
        """ Compute start and remaining time for track itself. Do everything in
        UTC as we compute only time deltas here. """
        now_utc = fields.Datetime.now().replace(microsecond=0, tzinfo=UTC)
        for track in self:
            if not track.website_cta:
                track.is_website_cta_live = track.website_cta_start_remaining = False
                continue

            date_begin_utc = track.date.replace(tzinfo=UTC) + timedelta(minutes=track.website_cta_delay or 0)
            date_end_utc = track.date_end.replace(tzinfo=UTC)
            track.is_website_cta_live = date_begin_utc <= now_utc <= date_end_utc
            if date_begin_utc >= now_utc:
                td = date_begin_utc - now_utc
                track.website_cta_start_remaining = int(td.total_seconds())
            else:
                track.website_cta_start_remaining = 0

    @api.depends('date', 'date_end', 'event_id')
    def _compute_field_is_one_day(self):
        for track in self:
            # Need to localize because it could begin late and finish early in
            # another timezone
            if not (track.date or track.date_end):
                track.is_one_day = False
                continue
            track = track.with_context(tz=track.event_id.date_tz or 'UTC')
            begin_tz = fields.Datetime.context_timestamp(track, track.date)
            end_tz = fields.Datetime.context_timestamp(track, track.date_end)
            track.is_one_day = (begin_tz.date() == end_tz.date())

    # ------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if values.get('website_cta_url'):
                values['website_cta_url'] = self.env['res.partner']._clean_website(values['website_cta_url'])

        tracks = super().create(vals_list)

        post_values = {} if self.env.user.email else {'email_from': self.env.company.catchall_formatted}
        for track in tracks:
            track.event_id.message_post_with_source(
                'website_event_track.event_track_template_new',
                render_values={
                    'track': track,
                    'is_html_empty': is_html_empty,
                },
                subtype_xmlid='website_event_track.mt_event_track',
                **post_values,
            )
            track._synchronize_with_stage(track.stage_id)

        return tracks

    def write(self, vals):
        if vals.get('website_cta_url'):
            vals['website_cta_url'] = self.env['res.partner']._clean_website(vals['website_cta_url'])
        if 'stage_id' in vals and 'kanban_state' not in vals:
            vals['kanban_state'] = 'normal'
        if vals.get('stage_id'):
            stage = self.env['event.track.stage'].browse(vals['stage_id'])
            self._synchronize_with_stage(stage)
        res = super().write(vals)
        return res

    def _synchronize_with_stage(self, stage):
        if stage.is_fully_accessible:
            self.is_published = True
        elif stage.is_cancel:
            self.is_published = False

    # ------------------------------------------------------------
    # MIXINS
    # ------------------------------------------------------------

    def get_base_url(self):
        return self.event_id.get_base_url()

    @api.model
    def _search_get_detail(self, website, order, options):
        event_id = self.env['ir.http']._unslug(options['event'])[1]
        domain = [
            '&',
            ('event_id', '=', event_id),
            '|',
            ('is_published', '=', True),
            ('stage_id.is_visible_in_agenda', '=', True),
        ]
        mapping = {
            'name': {'name': 'name', 'type': 'text', 'match': True},
            'website_url': {'name': 'website_url', 'type': 'text', 'truncate': False},
            'search_item_metadata': {'name': 'speaker_names', 'type': 'text', 'match': True},
            'description': {'name': 'description', 'type': 'text', 'truncate': True, 'html': True, 'match': True},
        }
        return {
            'model': 'event.track',
            'base_domain': [domain],
            'search_fields': ['name', 'speaker_ids.name'],
            'fetch_fields': ['name', 'website_url', 'speaker_names', 'description'],
            'mapping': mapping,
            'icon': 'mic',
            'order': order,
            'group_name': self.env._("Talks"),
        }

    # ------------------------------------------------------------
    # MESSAGING
    # ------------------------------------------------------------

    def _mail_get_partner_fields(self, introspect_fields=False):
        return ['speaker_partner_ids']

    def _mail_get_timezone(self):
        return self.event_id._mail_get_timezone() or super()._mail_get_timezone()

    def _message_add_default_recipients(self):
        recipients = super()._message_add_default_recipients()
        for track in self:
            speaker_emails = [
                speaker[fname]
                for speaker in track.speaker_ids.filtered(lambda s: not s.partner_id.email_normalized)
                if (fname := speaker._get_mail_email_fname())
            ]
            speaker_emails = list(dict.fromkeys(speaker_emails))
            if not speaker_emails:
                continue  # No speaker joinable
            recipients[track.id]['email_to_lst'] = [
                email
                for speaker_email in speaker_emails
                for email in (tools.mail.email_split_and_format_normalize(speaker_email) or [speaker_email])
            ]
        return recipients

    def _message_get_default_recipients(self, with_cc=False, all_tos=False):
        # the generic implementation drops the emails as soon as a partner is
        # found: keep the speakers without partner next to the ones with one
        defaults = super()._message_get_default_recipients(with_cc=with_cc, all_tos=all_tos)
        found = self._message_add_default_recipients()
        for track in self:
            track_defaults = defaults[track.id]
            if track_defaults['partner_ids'] and not track_defaults['email_to'] and found[track.id]['email_to_lst']:
                track_defaults['email_to'] = ','.join(found[track.id]['email_to_lst'])
        return defaults

    def _message_post_after_hook(self, message):
        #  OVERRIDE
        #  If contacts were created from chatter (Suggested Recipients) for speakers
        #  without partner, find the expected one and write it on the matching speakers.
        if message.partner_ids:
            for speaker in self.speaker_ids.filtered(lambda s: not s.partner_id):
                if speaker.partner_id:  # already linked by a previous iteration (same email)
                    continue
                mail_email_fname = speaker._get_mail_email_fname()
                if not mail_email_fname:
                    continue
                main_email = speaker[mail_email_fname]
                main_email_normalized = tools.email_normalize(main_email)
                new_partner = message.partner_ids.filtered(
                    lambda partner: partner.email == main_email or (main_email_normalized and partner.email_normalized == main_email_normalized)
                )[:1]
                if not new_partner:
                    continue
                if new_partner.email_normalized:
                    email_domain = (mail_email_fname, 'in', [new_partner.email, new_partner.email_normalized])
                else:
                    email_domain = (mail_email_fname, '=', new_partner.email)
                self.env['event.track.speaker'].search([
                    ('partner_id', '=', False), email_domain, ('track_id.stage_id.is_cancel', '=', False),
                ]).write({'partner_id': new_partner.id})
        return super()._message_post_after_hook(message)

    def _track_template_parameters(self, tracked_fields):
        res = super()._track_template_parameters(tracked_fields)
        track = self[0]
        if 'stage_id' in tracked_fields and track.stage_id.mail_template_id:
            res['stage_id'] = (track.stage_id.mail_template_id, {
                'auto_delete_keep_log': False,
                'composition_mode': 'comment',
                'subtype_id': self.env['ir.model.data']._xmlid_to_res_id('mail.mt_note'),
            })
        return res

    def _track_log_get_default_subtype(self, track_init_values):
        self.ensure_one()
        if 'kanban_state' in track_init_values and self.kanban_state == 'blocked':
            return self.env.ref('website_event_track.mt_track_blocked')
        elif 'kanban_state' in track_init_values and self.kanban_state == 'done':
            return self.env.ref('website_event_track.mt_track_ready')
        return super()._track_log_get_default_subtype(track_init_values)

    # ------------------------------------------------------------
    # ACTION
    # ------------------------------------------------------------

    def open_track_speakers_list(self):
        return {
            'name': _('Speakers'),
            'domain': [('id', 'in', self.speaker_ids.partner_id.ids)],
            'view_mode': 'kanban,form',
            'res_model': 'res.partner',
            'view_id': False,
            'type': 'ir.actions.act_window',
        }

    def action_view_conflicting_tracks(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Conflicts for %s', self.name),
            'res_model': 'event.track',
            'view_mode': 'list,calendar,form',
            'domain': [('id', 'in', (self._origin | self.conflicting_track_ids).ids)],
            'context': {
                'initial_date': fields.Datetime.to_string(self.date) if self.date else False,
                'create': False,
            },
        }

    def get_backend_menu_id(self):
        return self.env.ref('event.event_main_menu').id

    # ------------------------------------------------------------
    # TOOLS
    # ------------------------------------------------------------

    def _get_event_track_visitors(self, force_create=False):
        self.ensure_one()

        force_visitor_create = self.env.user._is_public()
        visitor_sudo = self.env['ir.http']._get_visitor_from_request(force_create=force_visitor_create)
        if visitor_sudo:
            visitor_sudo._update_visitor_last_visit()

        if self.env.user._is_public():
            domain = [('visitor_id', '=', visitor_sudo.id)]
        elif visitor_sudo:
            domain = [
                '|',
                ('partner_id', '=', self.env.user.partner_id.id),
                ('visitor_id', '=', visitor_sudo.id)
            ]
        else:
            domain = [('partner_id', '=', self.env.user.partner_id.id)]

        track_visitors = self.env['event.track.visitor'].sudo().search(
            Domain.AND([domain, [('track_id', 'in', self.ids)]])
        )
        missing = self - track_visitors.track_id
        if missing and force_create:
            track_visitors += self.env['event.track.visitor'].sudo().create([{
                'visitor_id': visitor_sudo.id,
                'partner_id': self.env.user.partner_id.id if not self.env.user._is_public() else False,
                'track_id': track.id,
            } for track in missing])

        return track_visitors

    def _get_ics_file(self):
        """ Return iCalendar file for the event track.
            :return: a dict of .ics file content for each event track """
        result = dict.fromkeys(self.ids, False)
        if not vobject:
            return result

        for track in self:
            cal = vobject.iCalendar()
            cal_track = cal.add('vevent')

            date_tz = track.event_id.date_tz
            reminder_dates = track._get_track_calendar_reminder_dates()
            cal_track.add('created').value = fields.Datetime.now().replace(tzinfo=ZoneInfo('UTC'))
            cal_track.add('dtstart').value = reminder_dates['date_begin'].astimezone(ZoneInfo(date_tz))
            cal_track.add('dtend').value = reminder_dates['date_end'].astimezone(ZoneInfo(date_tz))
            cal_track.add('summary').value = track.name
            cal_track.add('description').value = track._get_track_calendar_description()
            if track.event_id.contact_address_inline or track.location_id:
                cal_track.add('location').value = ', '.join([track.event_id.contact_address_inline or '', track.location_id.sudo().name or ''])

            result[track.id] = cal.serialize().encode('utf-8')
        return result

    def _get_track_suggestions(self, restrict_domain=None, limit=None):
        """ Returns the next tracks suggested after going to the current one
        given by self. Tracks always belong to the same event.

        Heuristic is

          * live first;
          * then ordered by start date, finished being sent to the end;
          * wishlisted (manually or by default);
          * tag matching with current track;
          * location matching with current track;
          * finally a random to have an "equivalent wave" randomly given;

        :param restrict_domain: an additional domain to restrict candidates;
        :param limit: number of tracks to return;
        """
        self.ensure_one()

        base_domain = [
            '&',
            ('event_id', '=', self.event_id.id),
            ('id', '!=', self.id),
        ]
        if restrict_domain:
            base_domain = Domain.AND([
                base_domain,
                restrict_domain
            ])

        track_candidates = self.search(base_domain, limit=None, order='date asc')
        if not track_candidates:
            return track_candidates

        track_candidates = track_candidates.sorted(
            lambda track:
                (track.is_published,
                 track.track_start_remaining == 0  # First get the tracks that started less than 10 minutes ago ...
                 and track.track_start_relative < (10 * 60)
                 and not track.is_track_done,  # ... AND not finished
                 track.track_start_remaining > 0,  # Then the one that will begin later (the sooner come first)
                 -1 * track.track_start_remaining,
                 track.is_reminder_on,
                 not track.wishlisted_by_default,
                 len(track.tag_ids & self.tag_ids),
                 track.location_id == self.location_id,
                 randint(0, 20),
                ), reverse=True
        )

        return track_candidates[:limit]

    def _get_track_calendar_description(self):
        self.ensure_one()
        return Markup("<a href='%(event_track_url)s'>%(name)s</a>\n%(short_description)s\n\n%(reminder_times_warning)s") % {
            'event_track_url': tools.urls.urljoin(self.get_base_url(), self.website_url),
            'name': self.name,
            'short_description': shorten(html_to_inner_content(self.description), 1900),
            'reminder_times_warning': self._get_track_calendar_reminder_times_warning(),
        }

    def _get_track_calendar_reminder_dates(self):
        """ Get dates of the event if the track does not have any. A warning is
        added in elements that display times of the event instead of those of
        the track. This way, visitors can add a reminder and check later if the
        track has been updated since the sending of the mail. """
        return {
            'date_begin': self.date or self.event_id.date_begin,
            'date_end': self.date_end or self.event_id.date_end,
        }

    def _get_track_calendar_reminder_times_warning(self):
        """ Generate a warning indicating that the times displayed correspond to those of
        the event because the track does not have any, to avoid misunderstanding from visitors. """
        return Markup('<strong><u>%(warning_title)s</u></strong>: %(warning_content)s') % {
            'warning_title': _('Note'),
            'warning_content': _(
                'The start and end times of the talk were not specified when you asked to add them to your calendar, '
                'therefore the times indicated in this reminder correspond to those of the event.'
            )
        } if not self.date else ''

    def _get_track_calendar_urls(self):
        date_tz = self.event_id.date_tz
        reminder_dates = self._get_track_calendar_reminder_dates()
        url_date_begin = reminder_dates['date_begin'].astimezone(ZoneInfo(date_tz)).strftime('%Y%m%dT%H%M%S')
        url_date_end = reminder_dates['date_end'].astimezone(ZoneInfo(date_tz)).strftime('%Y%m%dT%H%M%S')

        if self.event_id.contact_address_inline or self.location_id:
            location = ', '.join([self.event_id.sudo().contact_address_inline or '', self.location_id.sudo().name or ''])
        else:
            location = ''

        google_params = {
            'action': 'TEMPLATE',
            'text': f'{self.event_id.name}: {self.name}',
            'dates': f'{url_date_begin}/{url_date_end}',
            'ctz': self.event_id.date_tz,
            'details': self._get_track_calendar_description(),
            'location': location,
        }

        return {
            'google_url': GOOGLE_CALENDAR_URL + werkzeug.urls.url_encode(google_params),
            'iCal_url': f'{self.get_base_url()}/event/{self.event_id.id}/track/{self.id}/ics',
        }

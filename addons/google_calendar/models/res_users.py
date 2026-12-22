# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging


from odoo import _, api, fields, models
from odoo.exceptions import AccessError
from odoo.addons.google_calendar.utils.google_calendar_service import GoogleCalendarService, InvalidSyncToken
from odoo.addons.google_calendar.models.google_sync import google_calendar_token
from odoo.addons.google_account.models import google_service
from odoo.addons.google_calendar.utils.google_event import GoogleEvent
from odoo.exceptions import LockError
from odoo.loglevels import exception_to_unicode

_logger = logging.getLogger(__name__)


class ResUsers(models.Model):
    _inherit = 'res.users'

    google_account_email = fields.Char(related='res_users_settings_id.google_account_email', readonly=False, groups="base.group_system")
    google_calendar_rtoken = fields.Char(related='res_users_settings_id.google_calendar_rtoken', groups="base.group_system")
    google_calendar_token = fields.Char(related='res_users_settings_id.google_calendar_token', groups="base.group_system")
    google_calendar_token_validity = fields.Datetime(related='res_users_settings_id.google_calendar_token_validity', groups="base.group_system")
    google_calendar_sync_token = fields.Char(related='res_users_settings_id.google_calendar_sync_token', groups="base.group_system")
    google_synchronization_stopped = fields.Boolean(related='res_users_settings_id.google_synchronization_stopped', readonly=False, groups="base.group_system")

    def _compute_calendar_ids(self):
        super()._compute_calendar_ids()
        for user in self:
            user.writable_calendar_ids = user.writable_calendar_ids.filtered(lambda c: not c.is_import_pending)

    def _get_google_calendar_token(self):
        self.ensure_one()
        if self.res_users_settings_id.sudo().google_calendar_rtoken and not self.res_users_settings_id._is_google_calendar_valid():
            self.sudo().res_users_settings_id._refresh_google_calendar_token()
        return self.res_users_settings_id.sudo().google_calendar_token

    def _get_google_sync_status(self):
        """ Returns the calendar synchronization status (active, paused or stopped). """
        status = "sync_active"
        if self.env['ir.config_parameter'].sudo().get_bool("google_calendar_sync_paused"):
            status = "sync_paused"
        elif self.sudo().google_calendar_rtoken and not self.sudo().google_synchronization_stopped:
            status = "sync_active"
        elif self.sudo().google_synchronization_stopped:
            status = "sync_stopped"
        return status

    def _check_pending_odoo_records(self):
        """ Returns True if sync is active and there are records to be synchronized to Google. """
        if self._get_google_sync_status() != "sync_active":
            return False
        pending_events = self.env['calendar.event']._check_any_records_to_sync()
        pending_recurrences = self.env['calendar.recurrence']._check_any_records_to_sync()
        return pending_events or pending_recurrences

    def _sync_calendars_request(self, calendar_service: GoogleCalendarService):
        self.ensure_one()
        if self._get_google_sync_status() != "sync_active":
            return False
        # don't attempt to sync when another sync is already in progress, as we wouldn't be
        # able to commit the transaction anyway (row is locked)
        try:
            self.lock_for_update(allow_referencing=True)
        except LockError:
            _logger.info("skipping calendar sync, locked user %s", self.login)
            return False

        with google_calendar_token(self) as token:
            # Google -> Odoo
            # Utilize incremental sync to only fetch the changes since the last sync.
            # https://developers.google.com/workspace/calendar/api/guides/sync
            try:
                calendars, data = calendar_service.get_calendars(sync_token=self.res_users_settings_id.sudo().google_calendar_sync_token, token=token)
            except InvalidSyncToken:
                calendars, data = calendar_service.get_calendars(token=token)

            if next_sync_token := data.get('nextSyncToken', False):
                self.res_users_settings_id.sudo().google_calendar_sync_token = next_sync_token

            return calendars

    def _sync_google_calendars(self, calendar_service: GoogleCalendarService):
        # Google -> Odoo
        new_calendars = False
        if google_calendar_values := self._sync_calendars_request(calendar_service):
            new_calendars = self.env['calendar.calendar']._sync_calendars_google2odoo(google_calendar_values)

        # Odoo -> Google
        # Local calendars, which have not yet been synchronized with Google or need to be updated
        calendars_to_sync = self.calendar_ids.filtered(lambda c: c.google_sync_enabled and (c.need_sync or not c.google_id))
        calendars_to_sync._sync_calendars_odoo2google(calendar_service)
        return new_calendars

    @api.model
    def _sync_light_google_calendar(self):
        users_to_sync = self.sudo().search([('google_calendar_rtoken', '!=', False)])
        for user in users_to_sync:
            if user._get_google_sync_status() == "sync_active":
                user.with_user(user)._sync_light_google_events()

    def _sync_google_events(self, calendar_service: GoogleCalendarService):
        self.ensure_one()
        need_refresh = False
        synced_recurrences = self.env['calendar.recurrence']
        synced_events = self.env['calendar.event']

        events_by_calendar = {}
        full_sync_by_calendar = {}

        # Google -> Odoo
        # Fetch events for all calendars before processing them.
        for calendar in self.env.user.calendar_ids:
            if not calendar.google_sync_enabled:
                continue

            events, default_reminders, full_sync = self._sync_request(calendar_service, calendar)
            full_sync_by_calendar[calendar] = full_sync
            events = self._sync_google_calendar_filter_remote_events(events)
            if not events:
                continue

            events.clear_type_ambiguity(self.env)
            recurrences = events.filter(lambda e: e.is_recurrence())
            normal_events = events - recurrences

            events_by_calendar[calendar] = {
                'events': normal_events,
                'recurrences': recurrences,
                'default_reminders': default_reminders,
            }

        # When moving an event from one calendar to another, Google will send a cancellation event for the
        # original calendar, and an update event for the new one. We need to make sure that we don't cancel the
        # event in Odoo if it only moved. To do this, we keep track of all active events and ignore any
        # cancellation for those which are still active in some calendar.
        persisted_events = set()
        persisted_recurrences = set()
        for calendar_data in events_by_calendar.values():
            for event in calendar_data.get('events', []):
                if not event.cancelled():
                    persisted_events.add(event.id)
            for recurrence in calendar_data.get('recurrences', []):
                if not recurrence.cancelled():
                    persisted_recurrences.add(recurrence.id)

        for calendar, calendar_data in events_by_calendar.items():
            events = calendar_data.get('events', [])
            recurrences = calendar_data.get('recurrences', [])
            default_reminders = calendar_data.get('default_reminders', [])

            # We need to filter out fake cancelled events that are still active in another calendar.
            fake_cancelled_events = events.filter(lambda e: e.cancelled() and e.id in persisted_events)
            events_to_sync = events - recurrences - fake_cancelled_events
            fake_cancelled_recurrences = recurrences.filter(lambda e: e.cancelled() and e.id in persisted_recurrences)
            recurrences_to_sync = recurrences - fake_cancelled_recurrences

            # We apply Google updates only if their write date is later than the write date in Odoo.
            # It's possible that multiple updates affect the same record, maybe not directly.
            # To handle this, we preserve the write dates in Odoo before applying any updates,
            # and use these dates instead of the current live dates.
            odoo_events = self.env['calendar.event'].browse(events_to_sync.odoo_ids(self.env))
            odoo_recurrences = self.env['calendar.recurrence'].browse(recurrences_to_sync.odoo_ids(self.env))
            recurrences_write_dates = {r.id: r.write_date for r in odoo_recurrences}
            events_write_dates = {e.id: e.write_date for e in odoo_events}

            synced_recurrences |= self.env['calendar.recurrence']._sync_google2odoo(recurrences_to_sync, calendar, recurrences_write_dates)
            synced_events |= self.env['calendar.event']._sync_google2odoo(events_to_sync, calendar, events_write_dates, default_reminders=default_reminders)

        need_refresh = bool(synced_recurrences or synced_events)
        if not self._check_pending_odoo_records():
            return need_refresh

        # Odoo -> Google
        for calendar in self.env.user.calendar_ids:
            if calendar.user_access_role not in ['owner', 'writer'] or not calendar.google_sync_enabled:
                continue
            full_sync = full_sync_by_calendar.get(calendar, False)
            send_updates = not full_sync
            recurrences = self.env['calendar.recurrence']._get_records_to_sync(calendar, full_sync=full_sync)
            recurrences -= synced_recurrences
            recurrences.with_context(send_updates=send_updates)._sync_odoo2google(calendar_service)
            synced_events |= recurrences.calendar_event_ids - recurrences._get_outliers()
            synced_events |= synced_recurrences.calendar_event_ids - synced_recurrences._get_outliers()
            events = self.env['calendar.event']._get_records_to_sync(calendar, full_sync=full_sync)
            (events - synced_events).with_context(send_updates=send_updates)._sync_odoo2google(calendar_service)

        return need_refresh

    def _sync_light_google_events(self):
        self.ensure_one()
        domain = [
            ('recurrency', '=', False),
            ('need_sync', '=', True),
            '|',
            ('user_id', '=', self.id),
            ('partner_ids', 'in', self.partner_id.id),
        ]
        events_to_sync = self.env['calendar.event'].search(domain)
        if events_to_sync:
            google_service = GoogleCalendarService(self.env['google.service'])
            events_to_sync.with_context(google_sync_light=True)._sync_odoo2google(google_service)

    def _sync_google_calendar_filter_remote_events(self, google_events):
        """Filter out events coming from google which should not be synced into odoo."""
        # Birthday events appear in a separate virtual calendar in the UI of google calendar which can be confusing.
        # They require special handling and are not very useful in business flows so they are ignored for now.
        return google_events.filter(lambda google_event: google_event.eventType != 'birthday')

    def _sync_request(self, calendar_service, calendar, event_id=None):
        self.ensure_one()
        if self._get_google_sync_status() != "sync_active":
            return GoogleEvent([]), [], False
        # don't attempt to sync when another sync is already in progress, as we wouldn't be
        # able to commit the transaction anyway (row is locked)
        try:
            self.lock_for_update(allow_referencing=True)
        except LockError:
            _logger.info("skipping calendar sync, locked user %s", self.login)
            return GoogleEvent([]), [], False

        full_sync = not bool(calendar.google_sync_token)
        with google_calendar_token(self) as token:
            try:
                if not event_id:
                    events, next_sync_token, default_reminders = calendar_service.get_events(calendar.google_sync_token, token=token, calendar=calendar)
                else:
                    events, next_sync_token, default_reminders = calendar_service.get_events(sync_token=token, token=token, event_id=event_id, calendar=calendar)
            except InvalidSyncToken:
                events, next_sync_token, default_reminders = calendar_service.get_events(token=token, calendar=calendar)
                full_sync = True
        if (calendar_user := calendar.calendar_user_id) and next_sync_token:
            calendar_user.sudo().google_sync_token = next_sync_token
        return events, default_reminders, full_sync

    @api.model
    def _sync_all_google_calendar(self):
        """ Cron job """
        domain = [('google_calendar_rtoken', '!=', False), ('google_synchronization_stopped', '=', False)]
        # google_calendar_token_validity is not stored on res.users
        if not self:
            users = self.env['res.users'].sudo().search(domain).sorted('google_calendar_token_validity')
        else:
            users = self.filtered_domain(domain).sorted('google_calendar_token_validity')
        google = GoogleCalendarService(self.env['google.service'])
        for user in users:
            _logger.info("Calendar Synchro - Starting synchronization for %s", user)
            try:
                user.with_user(user).sudo()._sync_google_events(google)
                self.env.cr.commit()
            except Exception as e:
                _logger.exception("[%s] Calendar Synchro - Exception : %s!", user, exception_to_unicode(e))
                self.env.cr.rollback()

    def is_google_calendar_synced(self):
        """ True if Google Calendar settings are filled (Client ID / Secret) and user calendar is synced
        meaning we can make API calls, false otherwise."""
        self.ensure_one()
        return self.sudo().google_calendar_token and self._get_google_sync_status() == 'sync_active'

    @api.model
    def stop_google_synchronization(self):
        self.env.user.google_synchronization_stopped = True
        self.env.user.res_users_settings_id._set_google_auth_tokens(False, False, 0)
        self.env.user.res_users_settings_id.write({
            'google_calendar_sync_token': False,
        })
        # sudo needed to allow writing fields outside `_get_writeable_fields` even for the owner
        self.env.user.calendar_user_ids.sudo().write({
            'google_sync_token': False,
        })
        # Unlink all calendars that have not been imported and don't belong to any other user.
        # The user may not be the owner of the pending calendars - we need sudo to remove them.
        self.env.user.calendar_ids.filtered(lambda c: c.is_import_pending and len(c.calendar_user_ids) <= 1).sudo().unlink()

    @api.model
    def restart_google_synchronization(self):
        self.env.user.google_synchronization_stopped = False
        self.env['calendar.calendar']._restart_google_sync()
        self.env['calendar.recurrence']._restart_google_sync()
        self.env['calendar.event']._restart_google_sync()

    def unpause_google_synchronization(self):
        # Database-wide setting
        if not (self.env.su or self.env.user._is_system()):
            raise AccessError(_("Only administrators can pause or resume the synchronization."))
        self.env['ir.config_parameter'].sudo().set_bool("google_calendar_sync_paused", False)

    def pause_google_synchronization(self):
        # Database-wide setting
        if not (self.env.su or self.env.user._is_system()):
            raise AccessError(_("Only administrators can pause or resume the synchronization."))
        self.env['ir.config_parameter'].sudo().set_bool("google_calendar_sync_paused", True)

    @api.model
    def _has_setup_credentials(self):
        """ Checks if both Client ID and Client Secret are defined in the database. """
        ICP_sudo = self.env['ir.config_parameter'].sudo()
        client_id = self.env['google.service']._get_client_id('calendar')
        client_secret = google_service._get_client_secret(ICP_sudo, 'calendar')
        return bool(client_id and client_secret)

    @api.model
    def check_calendar_credentials(self):
        res = super().check_calendar_credentials()
        res['google_calendar'] = self._has_setup_credentials()
        return res

    @api.model
    def get_calendar_sync_email(self):
        return self.env.user.google_account_email or super().get_calendar_sync_email()

    def check_synchronization_status(self):
        res = super().check_synchronization_status()
        credentials_status = self.check_calendar_credentials()
        sync_status = 'missing_credentials'
        if credentials_status.get('google_calendar'):
            sync_status = self._get_google_sync_status()
            if sync_status == 'sync_active' and not self.sudo().google_calendar_rtoken:
                sync_status = 'sync_stopped'
        res['google_calendar'] = sync_status
        return res

    def _has_any_active_synchronization(self):
        """
        Check if synchronization is active for Google Calendar.
        This function retrieves the synchronization status from the user's environment
        and checks if the Google Calendar synchronization is active.

        :return: Action to delete the event
        """
        sync_status = self.check_synchronization_status()
        res = super()._has_any_active_synchronization()
        if sync_status.get('google_calendar') == 'sync_active':
            return True
        return res

import datetime
import json
import logging
from collections import defaultdict

from dateutil.parser import parse
from markupsafe import Markup
from requests import HTTPError, Response

from odoo.addons.google_account.models.google_service import TIMEOUT
from odoo.addons.google_calendar.models.google_sync import after_commit, google_calendar_token
from odoo.addons.google_calendar.utils.google_event import GoogleEvent
from odoo.addons.google_calendar.utils.google_calendar_service import GoogleCalendarService

from odoo import _, api, fields, models
from odoo.fields import Domain
from odoo.tools import email_normalize


_logger = logging.getLogger(__name__)


class GoogleEventSync(models.AbstractModel):
    _name = 'google.event.sync'
    _inherit = ['google.sync']
    _description = 'Google Event Sync'

    # This field is used to store the path to the calendar where we last saw the event on Google.
    # If it is falsy, or equal to the current calendar, it means that the event is in the correct place/has not been moved.
    # If it contains a calendar path that's different from the current calendar path, it means that the event
    # has been moved, and we should move it in Google.
    last_google_calendar_sync_path = fields.Char(copy=False)
    # Active management is required for synced records (both events and recurrences) - see unlink() for more info.
    active = fields.Boolean(default=True)

    def write(self, vals):
        google_service = GoogleCalendarService(self.env['google.service'])
        synced_fields = self._get_google_synced_fields()
        if 'need_sync' not in vals and vals.keys() & synced_fields and not self.env.user.google_synchronization_stopped:
            vals['need_sync'] = True

        if 'calendar_id' in vals or 'user_id' in vals:
            for record in self:
                if 'calendar_id' in vals:
                    record._handle_calendar_change(google_service, vals['calendar_id'])
                elif 'user_id' in vals and vals.get('user_id') != record.user_id.id:
                    record._handle_calendar_change(
                        google_service,
                        vals['user_id'] and self.env['res.users'].browse(vals['user_id'])._find_or_create_primary_calendar().id
                    )

        result = super().write(vals)
        if self.env.user._get_google_sync_status() != "sync_paused":
            for record in self:
                if record.google_id and record._should_be_synced():
                    if 'calendar_id' in vals and record.last_google_calendar_sync_path:
                        record.with_user(record._get_event_user())._google_move(
                            google_service,
                            record.last_google_calendar_sync_path,
                            record._get_google_calendar_path()
                        )
                    record.with_user(record._get_event_user())._google_patch(
                        google_service,
                        record._get_google_calendar_path(),
                        record.google_id,
                        record._google_values(),
                        timeout=3
                    )
                elif vals.get('is_draft') is False and record._should_be_synced():
                    record.with_user(record._get_event_owner())._google_insert(
                        google_service,
                        record._get_google_calendar_path(),
                        record._google_values(),
                        timeout=3,
                    )

        return result

    def unlink(self):
        """We can't delete a record that is also in Google Calendar. Otherwise, we would
        have no clue that the record must be deleted from Google Calendar at the next sync.
        """
        synced = self.filtered('google_id')
        # LUL TODO find a way to get rid of this context key
        if self.env.context.get('archive_on_error') and self._active_name:
            synced.write({self._active_name: False})
            to_unlink = self - synced
            return super(__class__, to_unlink).unlink()
        elif synced:
            # Since we cannot delete such record (see method comment), we archive it.
            # Notice that archiving the record will delete the associated record on Google.
            # (archive calls write() which sets need sync to true when the active field changes)
            # Then, since it has been deleted on Google, the record is also deleted on Odoo DB (_sync_google2odoo).
            self.action_archive()
            return True
        return super().unlink()

    def _handle_calendar_change(self, google_service, new_calendar_id):
        self.ensure_one()
        if not self.calendar_id or not self.google_id or not self._get_event_owner():
            return
        if new_calendar_id in self._get_event_owner().calendar_ids.filtered(lambda c: c.google_sync_enabled).ids:
            # Event was moved to another calendar of the same user - we need to keep a record of the previous
            # calendar id to be able to move it in Google later.
            # Do not update the last synced calendar if already set - It should only be cleared once we move it in Google
            if not self.last_google_calendar_sync_path:
                self.last_google_calendar_sync_path = self.calendar_id.get_google_path()
        else:
            # If the event is moved to another user's calendar or an unsynced one, we should delete the event from
            # the original owner's Google calendar and let the new owner synchronize it to ensure the owner is correct on Google.
            # This also prevents potential access right issues if we tried to simply move the event to someone else's calendar.
            if self.env.user._get_google_sync_status() == "sync_active":
                self.with_user(self._get_event_user())._google_delete(google_service, self.calendar_id.get_google_path(), self.google_id)
                self.write({'google_id': False, 'last_google_calendar_sync_path': False, 'need_sync': True})

    @api.model_create_multi
    def create(self, vals_list):
        user_ids = {v['user_id'] for v in vals_list if v.get('user_id')}
        users_with_sync = self.env['res.users'].browse(user_ids).filtered(lambda u: not u.sudo().google_synchronization_stopped)
        users_with_sync_set = set(users_with_sync.ids)

        for vals in vals_list:
            if vals.get('user_id', False) and vals['user_id'] not in users_with_sync_set:
                vals.update({'need_sync': False})
        records = super().create(vals_list)
        self._handle_allday_recurrences_edge_case(records, vals_list)

        google_service = GoogleCalendarService(self.env['google.service'])
        for record in records:
            if record._get_event_owner():
                owner_sync_active = record._get_event_owner()._get_google_sync_status() == "sync_active"
            else:
                # If the event is created without an organizer or calendar, it can be synced by the current user
                owner_sync_active = self.env.user._get_google_sync_status() == "sync_active"
            if record.active and owner_sync_active and record._should_be_synced():
                record.with_user(record._get_event_user())._google_insert(
                    google_service,
                    record._get_google_calendar_path(),
                    record._google_values(),
                    timeout=3
                )
        return records

    def _handle_allday_recurrences_edge_case(self, records, vals_list):
        """
        When creating 'All Day' recurrent event, the first event is wrongly synchronized as
        a single event and then its recurrence creates a duplicated event. We must manually
        set the 'need_sync' attribute as False in order to avoid this unwanted behavior.
        """
        if vals_list and self._name == 'calendar.event':
            forbid_sync = all(not vals.get('need_sync', True) for vals in vals_list)
            records_to_skip = records.filtered(lambda r: r.need_sync and r.allday and r.recurrency and not r.recurrence_id)
            if forbid_sync and records_to_skip:
                records_to_skip.with_context(send_updates=False).need_sync = False

    def _get_post_sync_values(self, request_values, google_values):
        """ Return the values to be written in the event right after its insertion in Google side. """
        writeable_values = {
            'google_id': request_values['id'],
            'need_sync': False,
        }
        return writeable_values

    def _sync_odoo2google(self, google_service: GoogleCalendarService):
        if not self:
            return
        if self._active_name:
            records_to_sync = self.filtered(self._active_name)
        else:
            records_to_sync = self
        cancelled_records = self - records_to_sync

        updated_records, new_records = records_to_sync.partitioned('google_id')

        # Google does not guarantee the execution order of calls within a batch request,
        # so moves are sent first, in their own batches, before the patches of the same events.
        moves = []
        operations = []
        is_recurrence = self.env.context.get('is_recurrence', False)
        send_updates_ctx = self.env.context.get('send_updates', True)
        for record in cancelled_records:
            if record.google_id and record.need_sync:
                operations.append(record._google_operation(
                    'delete', record._get_event_user(), record._get_google_calendar_path(),
                    google_id=record.google_id, single_events=is_recurrence,
                ))
        for record in new_records.filtered(lambda record: not record._is_draft()):
            owner = record._get_event_owner()
            if owner and owner.sudo()._get_google_sync_status() == "sync_active":
                operations.append(record._google_operation(
                    'insert', owner, record._get_google_calendar_path(),
                    values=record._google_values(),
                    send_updates=send_updates_ctx and not record._is_event_over(),
                    need_video_call=record._need_video_call(),
                ))
        for record in updated_records:
            calendar_path = record._get_google_calendar_path()
            # If we moved the event to a different calendar since the last sync, move it in Google
            source_path = record.last_google_calendar_sync_path
            if record._get_event_owner() == self.env.user and source_path and source_path != calendar_path:
                if calendar_path:
                    moves.append(record._google_operation(
                        'move', record._get_event_owner(), source_path,
                        google_id=record.google_id, destination=calendar_path,
                        # Same value as the one sent by _google_move
                        send_updates=record._is_event_over(),
                    ))
                else:
                    # No destination in Google: simply remove the event from the source calendar
                    moves.append(record._google_operation(
                        'delete', record._get_event_owner(), source_path, google_id=record.google_id,
                    ))
            operations.append(record._google_operation(
                'patch', record._get_event_user(), calendar_path,
                google_id=record.google_id, values=record._google_values(),
                send_updates=not record._is_event_over(),
            ))
        if moves or operations:
            self._google_batch_sync(google_service, moves, operations)

    def _google_operation(self, op_type, user, calendar, **kwargs):
        self.ensure_one()
        return {'type': op_type, 'res_id': self.id, 'user_id': user.id, 'calendar': calendar, **kwargs}

    @after_commit
    def _google_batch_sync(self, google_service: GoogleCalendarService, moves, operations):
        "Send requests stored in moves and operations to Google using a batch request"
        failed_moves = set()
        for op, status, data in self._google_batch_execute(google_service, moves):
            record = self.browse(op['res_id']).with_user(op['user_id']).exists()
            if not record:
                continue
            if op['type'] == 'delete':
                record._google_batch_handle_delete(status, data)
            elif status == 404:
                _logger.info(
                    "Google Calendar: Could not move event %s to calendar %s. "
                    "Target calendar does not exist on google. The event will be deleted from google.",
                    record.id, op['destination'])
                record.last_google_calendar_sync_path = op['destination']
                failed_moves.add(record.id)
                operations.append(record._google_operation(
                    'delete', record.env.user, op['calendar'], google_id=op['google_id'],
                ))
            elif status and 200 <= status < 300:
                record.last_google_calendar_sync_path = op['destination']
            elif status in (400, 403):
                record._google_error_handling(self._google_batch_http_error(status, data))
            else:
                _logger.warning("Could not move record %s in Google (status %s): %s", record, status, data)

        # Events whose move failed are deleted from Google, there is nothing left to patch.
        operations = [op for op in operations if not (op['type'] == 'patch' and op['res_id'] in failed_moves)]
        for op, status, data in self._google_batch_execute(google_service, operations):
            record = self.browse(op['res_id']).with_user(op['user_id']).exists()
            if not record:
                continue
            if op['type'] == 'insert':
                record._google_batch_handle_insert(op['values'], status, data)
            elif op['type'] == 'patch':
                record._google_batch_handle_patch(op['values'], status, data)
            elif op['type'] == 'delete':
                record._google_batch_handle_delete(status, data)

    def _google_batch_execute(self, google_service: GoogleCalendarService, operations):
        """Send the given operations, grouped in one batch request per user.

        :return: list of (operation, status, data) for each operation actually sent to Google.
        """
        operations_by_user = defaultdict(list)
        for op in operations:
            if op['calendar']:
                operations_by_user[op['user_id']].append(op)

        results = []
        for user_id, user_operations in operations_by_user.items():
            user = self.env['res.users'].browse(user_id)
            if user._get_google_sync_status() != "sync_active":
                continue
            with google_calendar_token(user.sudo()) as token:
                if not token:
                    continue
                requests = [self._google_batch_request(google_service, op) for op in user_operations]
                try:
                    responses = google_service.batch(requests, token=token)
                except Exception:
                    # Records keep need_sync=True and will be synced again at the next synchronization
                    _logger.exception("Google Calendar batch request failed for user %s", user)
                    continue
            results += [(op, status, data) for op, (status, data) in zip(user_operations, responses)]
        return results

    @api.model
    def _google_batch_request(self, google_service: GoogleCalendarService, op):
        match op['type']:
            case 'insert':
                return google_service._insert_request(op['values'], op['calendar'], op['send_updates'], op['need_video_call'])
            case 'patch':
                return google_service._patch_request(op['google_id'], op['values'], op['calendar'], op['send_updates'])
            case 'move':
                return google_service._move_request(op['google_id'], op['calendar'], op['destination'], op['send_updates'])
            case 'delete':
                return google_service._delete_request(op['google_id'], op['calendar'], op.get('single_events', False))
            case _:
                raise ValueError("Unknown Google operation type: %s" % op['type'])

    @api.model
    def _google_batch_http_error(self, status, data):
        """Wrap the result of a batch call in an HTTPError, as expected by _google_error_handling."""
        if not isinstance(data, dict):
            data = {'error': {'message': str(data or '')}}
        response = Response()
        response.status_code = status
        response._content = json.dumps(data).encode()
        return HTTPError(response=response)

    def _google_batch_handle_insert(self, values, status, data):
        if status and 200 <= status < 300:
            self.with_context(dont_notify=True).write(self._get_post_sync_values(values, data))
        elif status in (400, 403):
            self._google_error_handling(self._google_batch_http_error(status, data))
            self.with_context(dont_notify=True).need_sync = False
        else:
            _logger.warning("Could not insert record %s in Google (status %s): %s", self, status, data)

    def _google_batch_handle_patch(self, values, status, data):
        if status in (400, 403):
            self._google_error_handling(self._google_batch_http_error(status, data))
        elif not status or not (200 <= status < 300 or status == 404):
            _logger.warning("Could not patch record %s in Google (status %s): %s", self, status, data)
            return
        if values:
            self.with_context(dont_notify=True).need_sync = False

    def _google_batch_handle_delete(self, status, data):
        # 410/403: already deleted, 404: not raised by google.service._do_request (see delete())
        if status and (200 <= status < 300 or status in (403, 404, 410)):
            self.with_context(dont_notify=True).write({
                'google_id': False,
                'last_google_calendar_sync_path': False,
                'need_sync': False,
            })
        else:
            _logger.warning("Could not delete record %s from Google (status %s): %s", self, status, data)

    def _cancel(self):
        self.with_context(dont_notify=True).write({'google_id': False})
        self.unlink()

    @api.model
    def _sync_google2odoo(self, google_events: GoogleEvent, calendar, write_dates=None, default_reminders=()):
        """Synchronize Google recurrences in Odoo. Creates new recurrences, updates
        existing ones.

        :param google_events: Google recurrences to synchronize in Odoo
        :param write_dates: A dictionary mapping Odoo record IDs to their write dates.
        :param default_reminders:
        :return: synchronized odoo recurrences
        """
        write_dates = dict(write_dates or {})
        existing = google_events.exists(self.env)

        # Pre-process new google events (e.g., sync working locations).
        self._pre_process_google_events(google_events)
        new = google_events - existing - google_events.cancelled() - self._get_skipped_google_events(google_events)

        odoo_values = [
            dict(self._odoo_values(e, calendar, default_reminders), need_sync=False)
            for e in new
        ]
        new_odoo = self.with_context(dont_notify=True, skip_contact_description=True, no_mail_to_attendees=True)._create_from_google(new, calendar,
                                                                                                          odoo_values)
        cancelled = existing.cancelled()
        cancelled_odoo = self.browse(cancelled.odoo_ids(self.env))

        # Check if it is a recurring event that has been rescheduled.
        # We have to check if an event already exists in Odoo.
        # Explanation:
        # A recurrent event with `google_id` is equal to ID_RANGE_TIMESTAMP can be rescheduled.
        # The new `google_id` will be equal to ID_TIMESTAMP.
        # We have to delete the event created under the old `google_id`.
        rescheduled_events = new.filter(lambda gevent: not gevent.is_recurrence_follower())
        if rescheduled_events:
            google_ids_to_remove = [event.full_recurring_event_id() for event in rescheduled_events]
            cancelled_odoo += self.env['calendar.event'].search([('google_id', 'in', google_ids_to_remove)])

        cancelled_odoo.exists()._cancel()
        synced_records = new_odoo + cancelled_odoo
        pending = existing - cancelled - self._get_skipped_google_events(existing)
        pending_odoo = self.browse(pending.odoo_ids(self.env)).exists()
        for gevent in pending:
            odoo_record = self.browse(gevent.odoo_id(self.env))
            if odoo_record not in pending_odoo:
                # The record must have been deleted in the mean time; nothing left to sync
                continue
            # Last updated wins.
            # This could be dangerous if google server time and odoo server time are different
            updated = parse(gevent.updated)
            # Use the record's write_date to apply Google updates only if they are newer than Odoo's write_date.
            odoo_record_write_date = write_dates.get(odoo_record.id, odoo_record.write_date)
            # Migration from 13.4 does not fill write_date. Therefore, we force the update from Google.
            if not odoo_record_write_date or updated >= odoo_record_write_date.replace(tzinfo=datetime.UTC):
                vals = dict(self._odoo_values(gevent, calendar, default_reminders), need_sync=False)
                odoo_record.with_context(dont_notify=True, no_mail_to_attendees=True)._write_from_google(gevent, vals, calendar)
                synced_records |= odoo_record

        return synced_records

    def _pre_process_google_events(self, events):
        """ Overridable method for pre-processing google events before sync. """
        pass

    def _get_skipped_google_events(self, events):
        """ Overridable method for filtering google events to skip. """
        return GoogleEvent([])

    def _google_error_handling(self, http_error):
        # We only handle the most problematic errors of sync events.
        if http_error.response.status_code in (403, 400):
            response = http_error.response.json()
            if not self.exists():
                reason = "Google gave the following explanation: %s" % response['error'].get('message')
                error_log = "Error while syncing record. It does not exists anymore in the database. %s" % reason
                _logger.error(error_log)
                return

            if self._name == 'calendar.event':
                start = self.start and self.start.strftime('%Y-%m-%d at %H:%M') or _("undefined time")
                event_ids = self.id
                name = self.name
                error_log = "Error while syncing event: "
                event = self
            else:
                # calendar recurrence is triggering the error
                event = self.base_event_id or self._get_first_event(include_outliers=True)
                start = event.start and event.start.strftime('%Y-%m-%d at %H:%M') or _("undefined time")
                event_ids = _("%(id)s and %(length)s following", id=event.id, length=len(self.calendar_event_ids.ids))
                name = event.name
                # prevent to sync other events
                self.calendar_event_ids.need_sync = False
                error_log = f"Error while syncing recurrence [{self.id} - {self.name} - {self.rrule}]: "

            # We don't have right access on the event or the request paramaters were bad.
            # https://developers.google.com/calendar/v3/errors#403_forbidden_for_non-organizer
            if http_error.response.status_code == 403 and "forbiddenForNonOrganizer" in http_error.response.text:
                reason = _("you don't seem to have permission to modify this event on Google Calendar")
            else:
                reason = _("Google gave the following explanation: %s", response['error'].get('message'))

            error_log += (f"The event ({event_ids} - {name} at {start}) could not be synced. It will not be synced while "
                          f"it is not updated. Reason: {reason}")
            _logger.warning(error_log)

            body = Markup("%s<br/>%s<br/>") % (
                _("The following event could not be synced with Google Calendar."),
                _("It will not be synced as long as it is not updated.")
            ) + reason

            if event:
                event.message_post(
                    body=body,
                    message_type='comment',
                    subtype_xmlid='mail.mt_note',
                )

    @after_commit
    def _google_delete(self, google_service: GoogleCalendarService, calendar, google_id, timeout=TIMEOUT):
        if self.env.user._get_google_sync_status() != "sync_active" or not calendar:
            return
        with google_calendar_token(self.env.user.sudo()) as token:
            if token:
                is_recurrence = self.env.context.get('is_recurrence', False)
                google_service.google_service = google_service.google_service.with_context(is_recurrence=is_recurrence)
                google_service.delete(google_id, calendar, token=token, timeout=timeout)
                # If we moved an event to an unsynced calendar, we need to clear old sync data
                # after deleting it in Google.
                self.exists().with_context(dont_notify=True).write({
                    'google_id': False,
                    'last_google_calendar_sync_path': False,
                    'need_sync': False,
                })

    @after_commit
    def _google_patch(self, google_service: GoogleCalendarService, calendar, google_id, values, timeout=TIMEOUT):
        if self.env.user._get_google_sync_status() != "sync_active" or not calendar:
            return
        with google_calendar_token(self.env.user.sudo()) as token:
            if token:
                try:
                    send_updates = not self._is_event_over()
                    google_service.google_service = google_service.google_service.with_context(send_updates=send_updates)
                    google_service.patch(google_id, values, calendar, token=token, timeout=timeout)
                except HTTPError as e:
                    if e.response.status_code in (400, 403):
                        self._google_error_handling(e)
                if values:
                    self.exists().with_context(dont_notify=True).need_sync = False

    @after_commit
    def _google_move(self, google_service: GoogleCalendarService, source_calendar, destination_calendar, timeout=TIMEOUT):
        """
        Move the event to a different calendar in Google.

        param GoogleCalendarService google_service: GoogleCalendarService instance
        param str source_calendar: the path of the calendar where the event is currently located ('primary' or calendar google_id)
        param str destination_calendar: the path of the calendar where the event should be moved ('primary' or calendar google_id)
        """
        if self.env.user._get_google_sync_status() != "sync_active" or not source_calendar or source_calendar == destination_calendar:
            return
        if not destination_calendar:
            # If we don't have the destination calendar path, it means it wasn't synced to Google yet,
            # or we set the calendar to False. In those cases, we simply remove the event from the source calendar.
            self._google_delete(google_service, source_calendar, self.google_id, timeout=timeout)
            return

        with google_calendar_token(self.env.user.sudo()) as token:
            if not token:
                return
            try:
                status, _, _ = google_service.move(self.google_id, source_calendar, destination_calendar, self._is_event_over(), token=token, timeout=timeout)
                self.last_google_calendar_sync_path = destination_calendar
                if status == 404:
                    _logger.info(
                        "Google Calendar: Could not move event %s to calendar %s. "
                        "Target calendar does not exist on google. The event will be deleted from google.",
                        self.id, destination_calendar)
                    self._google_delete(google_service, source_calendar, self.google_id, timeout=timeout)
            except HTTPError as e:
                if e.response.status_code in (400, 403):
                    self._google_error_handling(e)

    def _need_video_call(self):
        """ Implement this method to return True if the event needs a video call
        :return: bool
        """
        self.ensure_one()
        return True

    @after_commit
    def _google_insert(self, google_service: GoogleCalendarService, calendar, values, timeout=TIMEOUT):
        if not values or self.env.user._get_google_sync_status() != "sync_active" or not calendar:
            return
        with google_calendar_token(self.env.user.sudo()) as token:
            if token:
                try:
                    send_updates = self.env.context.get('send_updates', True) and not self._is_event_over()
                    google_service.google_service = google_service.google_service.with_context(send_updates=send_updates)
                    google_values = google_service.insert(values, calendar, token=token, timeout=timeout, need_video_call=self._need_video_call())
                    self.with_context(dont_notify=True).write(self._get_post_sync_values(values, google_values))
                except HTTPError as e:
                    if e.response.status_code in (400, 403):
                        self._google_error_handling(e)
                        self.with_context(dont_notify=True).need_sync = False

    def _get_records_to_sync(self, calendar, full_sync=False):
        """Return records that should be synced from Odoo to Google

        :param calendar: calendar to get records from
        :param full_sync: If True, all events attended by the user are returned
        :return: events
        """
        if calendar and not calendar.user_access_role in ['owner', 'writer']:
            return self.browse()

        domain = self._get_sync_domain()
        if calendar.is_primary:
            # For the primary calendar, we want to sync all events attended by the user,
            # which do not already belong to one of their secondary calendars
            domain &= Domain('calendar_id', '!=', False) & Domain(
            'calendar_id',
                'not in',
                self.env.user.calendar_user_ids.filtered(lambda l: not (l.is_primary and l.access_role == 'owner')).calendar_id.ids
            )
        else:
            domain &= Domain('calendar_id', '=', calendar.id)

        if not full_sync:
            is_active_clause = Domain(self._active_name, '=', True) if self._active_name else Domain.TRUE
            domain &= (Domain('google_id', '=', False) & is_active_clause) | Domain('need_sync', '=', True)
        # We want to limit to 200 event sync per transaction, it shouldn't be a problem for the day to day
        # but it allows to run the first synchro within an acceptable time without timeout.
        # If there is a lot of event to synchronize to google the first time,
        # they will be synchronized eventually with the cron running few times a day
        return self.with_context(active_test=False).search(domain, limit=200)

    def _check_any_records_to_sync(self):
        """ Returns True if there are pending records to be synchronized from Odoo to Google, False otherwise. """
        is_active_clause = Domain(self._active_name, '=', True) if self._active_name else Domain.TRUE
        domain = self._get_sync_domain()
        domain &= (Domain('google_id', '=', False) & is_active_clause) | Domain('need_sync', '=', True)
        return self.search_count(domain, limit=1) > 0

    def _write_from_google(self, gevent, vals, calendar):
        self.write(vals)

    @api.model
    def _create_from_google(self, gevents, calendar, vals_list):
        return self.with_context(google_calendar_from_sync=True).create(vals_list)

    @api.model
    def _get_sync_partner(self, emails):
        normalized_emails = [email_normalize(contact) for contact in emails if email_normalize(contact)]
        partners = self.env['mail.thread'].with_context(
            mail_create_log_from_calendar_sync=True,
        )._partner_find_from_emails_single(normalized_emails)
        # partners needs to be sorted according to the emails order provided by google
        k = {value: idx for idx, value in enumerate(emails)}
        return partners.sorted(key=lambda p: k.get(p.email_normalized, -1))

    @api.model
    def _odoo_values(self, google_event: GoogleEvent, calendar, default_reminders=()):
        """Implements this method to return a dict of Odoo values corresponding
        to the Google event given as parameter
        :return: dict of Odoo formatted values
        """
        raise NotImplementedError()

    def _get_event_user(self):
        """ Return the correct user to send the request to Google.
        It's possible that a user creates an event and sets another user as the organizer. Using self.env.user will
        cause some issues, and It might not be possible to use this user for sending the request, so this method gets
        the appropriate user accordingly.
        """
        raise NotImplementedError()

    def _get_event_owner(self):
        """ Gets the owner of the calendar the event belongs to. If the event is not in a calendar,
        it returns the event organizer. If neither is specified, returns False.

        This method should be used to determine the user who owns the event on Google"""
        raise NotImplementedError()

    def _should_be_synced(self):
        """Should be implemented in event and recurrence models."""
        raise NotImplementedError()

    def _get_google_calendar_path(self):
        """ Events that do not belong to any calendar are synced to the primary calendar. """
        if self.calendar_id:
            return self.calendar_id.get_google_path()
        return 'primary'

    def _is_draft(self):
        """Required to block the insertion to Google of the record if it is a draft event."""
        return False

# Part of Odoo. See LICENSE file for full copyright and licensing details.

from uuid import uuid4
import requests
import json
import logging

from odoo import fields
from odoo.addons.google_calendar.utils.google_calendar import GoogleCalendar
from odoo.addons.google_calendar.utils.google_event import GoogleEvent
from odoo.addons.google_account.models.google_service import TIMEOUT


_logger = logging.getLogger(__name__)

BATCH_URL = "/batch/calendar/v3"
# Google accepts up to 1000 calls per batch but recommends to keep batches small:
# https://developers.google.com/workspace/calendar/api/guides/batch
MAX_BATCH_SIZE = 50


def requires_auth_token(func):
    def wrapped(self, *args, **kwargs):
        if not kwargs.get('token'):
            raise AttributeError("An authentication token is required")
        return func(self, *args, **kwargs)
    return wrapped


class InvalidSyncToken(Exception):
    pass


class CalendarNotFound(Exception):
    pass


class GoogleCalendarService:

    def __init__(self, google_service):
        self.google_service = google_service

    @requires_auth_token
    def get_calendars(self, sync_token=None, token=None, timeout=TIMEOUT):
        """
        :param sync_token: Incremental sync token stored from last sync. If provided and valid, only the events that
            have changed since the last sync will be returned.
        :param token: Authentication token.
        :returns: A tuple containing two elements. [list of GoogleCalendar objects, metadata returned by Google
            - this includes the nextSyncToken.]
        :raises InvalidSyncToken: Thrown if the sync_token is invalid. In that case, it should be called again
            without the sync token to generate a new one.

        https://developers.google.com/workspace/calendar/api/v3/reference/calendarList#resource-representations
        """
        url = "/calendar/v3/users/me/calendarList"
        headers = {'Content-type': 'application/json'}
        params = {'access_token': token}
        if sync_token:
            params['syncToken'] = sync_token

        items, data, _ = self._fetch_paginated_items(url, params, headers, timeout)
        return GoogleCalendar(items), data

    @requires_auth_token
    def insert_calendar(self, values, token, timeout=TIMEOUT):
        url = "/calendar/v3/calendars"
        headers = {'Content-type': 'application/json', 'Authorization': 'Bearer %s' % token}
        _, google_values, _ = self.google_service._do_request(url, json.dumps(values), headers=headers, method='POST', timeout=timeout)
        return google_values

    @requires_auth_token
    def patch_calendar(self, calendar, values, token, timeout=TIMEOUT):
        url = "/calendar/v3/calendars/%s" % calendar
        headers = {'Content-type': 'application/json', 'Authorization': 'Bearer %s' % token}
        self.google_service._do_request(url, json.dumps(values), headers=headers, method='PATCH', timeout=timeout)

    @requires_auth_token
    def patch_calendar_list_entry(self, calendar, values, token, timeout=TIMEOUT):
        """For non-owned calendars, we want to update the per-user label - summaryOverride.
        We have to use the users/me/calendarList endpoint to access this field."""
        url = "/calendar/v3/users/me/calendarList/%s" % calendar
        headers = {'Content-type': 'application/json', 'Authorization': 'Bearer %s' % token}
        self.google_service._do_request(url, json.dumps(values), headers=headers, method='PATCH', timeout=timeout)

    @requires_auth_token
    def get_events(self, sync_token=None, token=None, event_id=None, calendar=None, search_params=None, timeout=TIMEOUT):
        """
        :param sync_token: Incremental sync token stored from last sync. If provided and valid, only the events updated
            since the last sync will be returned.
        :param token: Authentication token
        :param event_id: If provided, only the event with this id will be returned. In this case, the sync_token is ignored.
        :param calendar: Calendar to get events from. If None, the primary calendar will be used.
        :param search_params: Dictionary of optional search parameters.
            See https://developers.google.com/workspace/calendar/api/v3/reference/events/list

        :returns: A tuple containing three elements. [list of GoogleEvent objects, nextSyncToken, defaultReminders]
            If event_id is provided, only the first element is returned.
        """
        url = f"/calendar/v3/calendars/{calendar.get_google_path() if calendar else 'primary'}/events"
        headers = {'Content-type': 'application/json'}
        params = {'access_token': token}
        if search_params:
            params.update(search_params)

        if event_id:
            url += f"/{event_id}"
            _, data, _ = self._do_request_with_error_handling(url, params, headers, timeout)
            return GoogleEvent([data]), None, ()

        if sync_token:
            params['syncToken'] = sync_token
        else:
            # full sync, limit to a range of 1y in past to 1y in the future by default
            ICP = self.google_service.env['ir.config_parameter'].sudo()
            day_range = ICP.get_int('google_calendar.sync.range_days') or 365
            _logger.info("Full cal sync, restricting to %s days range", day_range)
            lower_bound = fields.Datetime.subtract(fields.Datetime.now(), days=day_range)
            upper_bound = fields.Datetime.add(fields.Datetime.now(), days=day_range)
            params['timeMin'] = lower_bound.isoformat() + 'Z'  # Z = UTC (RFC3339)
            params['timeMax'] = upper_bound.isoformat() + 'Z'  # Z = UTC (RFC3339)

        events, data, status = self._fetch_paginated_items(url, params, headers, timeout)
        if status == 404:
            # This usually means one of two things:
            # - the calendar was both deleted in Google Calendar and edited in Odoo before the last sync
            # - the user connected a different Google account in Odoo
            # It should be recreated in the Odoo->Google part of the sync.
            calendar.write({'need_sync': True})
            return GoogleEvent([]), None, ()

        return GoogleEvent(events), data.get('nextSyncToken'), data.get('defaultReminders')

    def _do_request_with_error_handling(self, url, params, headers, timeout):
        try:
            status, data, time = self.google_service._do_request(url, params, headers, method='GET', timeout=timeout)
        except requests.HTTPError as e:
            if e.response.status_code == 410 and 'fullSyncRequired' in str(e.response.content):
                raise InvalidSyncToken("Invalid sync token. Full sync required")
            raise
        return status, data, time

    def _fetch_paginated_items(self, url, params, headers, timeout):
        status, data, _ = self._do_request_with_error_handling(url, params, headers, timeout)
        if status != 200:
            return [], data, status

        items = data.get('items', [])
        next_page_token = data.get('nextPageToken')
        while next_page_token:
            page_params = {**params, 'pageToken': next_page_token}
            _, data, _ = self.google_service._do_request(url, page_params, headers, method='GET', timeout=timeout)
            next_page_token = data.get('nextPageToken')
            items += data.get('items', [])

        return items, data, status

    @staticmethod
    def _insert_request(values, calendar, send_updates=True, need_video_call=True):
        if not values.get('id'):
            values['id'] = uuid4().hex
        return {
            'method': 'POST',
            'url': "/calendar/v3/calendars/%s/events?conferenceDataVersion=%d&sendUpdates=%s" % (
                calendar, 1 if need_video_call else 0, "all" if send_updates else "none"),
            'body': values,
        }

    @staticmethod
    def _patch_request(event_id, values, calendar, send_updates=True):
        return {
            'method': 'PATCH',
            'url': "/calendar/v3/calendars/%s/events/%s?sendUpdates=%s&conferenceDataVersion=1" % (
                calendar, event_id, "all" if send_updates else "none"),
            'body': values,
        }

    @staticmethod
    def _move_request(event_id, source_calendar, destination_calendar, send_updates):
        return {
            'method': 'POST',
            'url': "/calendar/v3/calendars/%s/events/%s/move?sendUpdates=%s&destination=%s" % (
                source_calendar, event_id, "all" if send_updates else "none", destination_calendar),
            'body': None,
        }

    @staticmethod
    def _delete_request(event_id, calendar, single_events=False):
        url = "/calendar/v3/calendars/%s/events/%s?sendUpdates=all" % (calendar, event_id)
        # Delete all events from recurrence in a single request to Google and triggering a single mail.
        # The 'singleEvents' parameter is a trick that tells Google API to delete all recurrent events individually,
        # making the deletion be handled entirely on their side, and then we archive the events in Odoo.
        if single_events:
            url += "&singleEvents=true"
        return {'method': 'DELETE', 'url': url, 'body': None}

    @requires_auth_token
    def insert(self, values, calendar, token=None, timeout=TIMEOUT, need_video_call=True):
        send_updates = self.google_service.env.context.get('send_updates', True)
        request = self._insert_request(values, calendar, send_updates, need_video_call)
        headers = {'Content-type': 'application/json', 'Authorization': 'Bearer %s' % token}
        _dummy, google_values, _dummy = self.google_service._do_request(request['url'], json.dumps(request['body']), headers, method='POST', timeout=timeout)
        return google_values

    @requires_auth_token
    def patch(self, event_id, values, calendar, token=None, timeout=TIMEOUT):
        # Could be optimized for quota usage. From google docs:
        # 'Note that each patch request consumes three quota units; prefer using a get followed by an update.'
        # https://developers.google.com/workspace/calendar/api/v3/reference/events/patch
        send_updates = self.google_service.env.context.get('send_updates', True)
        request = self._patch_request(event_id, values, calendar, send_updates)
        headers = {'Content-type': 'application/json', 'Authorization': 'Bearer %s' % token}
        self.google_service._do_request(request['url'], json.dumps(request['body']), headers, method='PATCH', timeout=timeout)

    @requires_auth_token
    def move(self, event_id, source_calendar, destination_calendar, send_updates, token=None, timeout=TIMEOUT):
        request = self._move_request(event_id, source_calendar, destination_calendar, send_updates)
        headers = {'Content-type': 'application/json', 'Authorization': 'Bearer %s' % token}
        return self.google_service._do_request(request['url'], headers=headers, method='POST', timeout=timeout)

    @requires_auth_token
    def delete(self, event_id, calendar, token=None, timeout=TIMEOUT):
        is_recurrence = self.google_service.env.context.get('is_recurrence', True)
        request = self._delete_request(event_id, calendar, single_events=is_recurrence)
        headers = {'Content-type': 'application/json'}
        params = {'access_token': token}
        try:
            self.google_service._do_request(request['url'], params, headers=headers, method='DELETE', timeout=timeout)
        except requests.HTTPError as e:
            # For some unknown reason Google can also return a 403 response when the event is already cancelled.
            if e.response.status_code not in (410, 403):
                raise
            _logger.info("Google event %s was already deleted", event_id)

    @requires_auth_token
    def batch(self, calls, token=None, timeout=TIMEOUT):
        """Send several Calendar API calls in as few HTTP requests as possible.

        https://developers.google.com/workspace/calendar/api/guides/batch

        :param calls: list of dicts with the keys:
            - 'method': HTTP method of the call ('GET', 'POST', 'PATCH', 'PUT' or 'DELETE')
            - 'url': path of the call, query string included,
              e.g. "/calendar/v3/calendars/primary/events/<id>?sendUpdates=all"
            - 'body' (optional): body of the call sent as JSON
        :param token: Authentication token. It is sent on the outer request and applies to every call.
        :returns: list of (status, data) tuples, in the same order as ``calls``. ``status`` is the
            HTTP status of each individual call (None if Google did not answer for it) and ``data``
            its decoded JSON body (False if empty). Errors of individual calls are NOT raised: each
            caller must check the status of its own call.
        :raises requests.HTTPError: if a batch request as a whole fails. Calls of the previous
            chunks (see MAX_BATCH_SIZE) have already been applied by Google in that case.

        Google does not guarantee the execution order of the calls within a batch. Calls that depend
        on each other (e.g. moving then patching the same event) must be sent in separate batches.
        """
        headers = {'Authorization': 'Bearer %s' % token}
        results = []
        for i in range(0, len(calls), MAX_BATCH_SIZE):
            results += self.google_service._do_batch_request(BATCH_URL, calls[i:i + MAX_BATCH_SIZE], headers=headers, timeout=timeout)
        return results

    #################################
    ##  MANAGE CONNEXION TO GMAIL  ##
    #################################

    def is_authorized(self, user):
        return bool(user.sudo().google_calendar_rtoken) and not user.sudo().google_synchronization_stopped

    def _get_calendar_scope(self, RO=False):
        readonly = '.readonly' if RO else ''
        return 'https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/calendar%s' % (readonly)

    def _google_authentication_url(self, from_url='http://www.odoo.com'):
        state = {
            'd': self.google_service.env.cr.dbname,
            's': 'calendar',
            'f': from_url,
            'u': self.google_service.env['ir.config_parameter'].sudo().get_str('database.uuid'),
        }
        base_url = self.google_service.env.context.get('base_url') or self.google_service.get_base_url()
        return self.google_service._get_authorize_uri(
            'calendar',
            self._get_calendar_scope(),
            base_url + '/google_account/authentication',
            state=json.dumps(state),
            approval_prompt='force',
            access_type='offline'
        )

    def _can_authorize_google(self, user):
        return user.has_group('base.group_erp_manager')

# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import requests
from odoo.addons.microsoft_account.models.microsoft_service import TIMEOUT
from odoo.addons.microsoft_calendar.models.microsoft_sync import microsoft_calendar_token
from datetime import datetime, timedelta

from odoo import api, fields, models, _, Command
from odoo.exceptions import AccessError, UserError
from odoo.loglevels import exception_to_unicode
from odoo.addons.microsoft_account.models import microsoft_service
from odoo.addons.microsoft_calendar.utils.microsoft_calendar import InvalidSyncToken

_logger = logging.getLogger(__name__)


class ResUsers(models.Model):
    _inherit = 'res.users'

    microsoft_account_email = fields.Char(related='res_users_settings_id.microsoft_account_email', readonly=False, groups='base.group_system')
    microsoft_calendar_sync_token = fields.Char(related='res_users_settings_id.microsoft_calendar_sync_token', groups='base.group_system')
    microsoft_synchronization_stopped = fields.Boolean(related='res_users_settings_id.microsoft_synchronization_stopped', readonly=False, groups='base.group_system')
    microsoft_last_sync_date = fields.Datetime(related='res_users_settings_id.microsoft_last_sync_date', readonly=False, groups='base.group_system')

    def _microsoft_calendar_authenticated(self):
        return bool(self.sudo().microsoft_calendar_rtoken)

    def _get_microsoft_calendar_token(self):
        if not self:
            return None

        self.ensure_one()
        if self.sudo().microsoft_calendar_rtoken and not self._is_microsoft_calendar_valid():
            self._refresh_microsoft_calendar_token()
        return self.sudo().microsoft_calendar_token

    def _is_microsoft_calendar_valid(self):
        return self.sudo().microsoft_calendar_token_validity and self.sudo().microsoft_calendar_token_validity >= (fields.Datetime.now() + timedelta(minutes=1))

    def _refresh_microsoft_calendar_token(self, service='calendar'):
        self.ensure_one()
        try:
            access_token, ttl, new_rtoken = self.env['microsoft.service']._refresh_microsoft_token('calendar', self.sudo().microsoft_calendar_rtoken)
            vals = {
                'microsoft_calendar_token': access_token,
                'microsoft_calendar_token_validity': fields.Datetime.now() + timedelta(seconds=ttl),
            }
            if new_rtoken:
                vals['microsoft_calendar_rtoken'] = new_rtoken
            self.sudo().write(vals)
        except requests.HTTPError as error:
            if error.response.status_code in (400, 401):  # invalid grant or invalid client
                # Delete refresh token and make sure it's commited
                self.env.cr.rollback()
                self.sudo().write({
                    'microsoft_calendar_rtoken': False,
                    'microsoft_calendar_token': False,
                    'microsoft_calendar_token_validity': False,
                })
                self.res_users_settings_id.sudo().write({
                    'microsoft_calendar_sync_token': False
                })
                self.env.cr.commit()
            error_key = error.response.json().get("error", "nc")
            error_msg = _(
                "An error occurred while generating the token. Your authorization code may be invalid or has already expired [%s]. "
                "You should check your Client ID and secret on the Microsoft Azure portal or try to stop and restart your calendar synchronisation.",
                error_key)
            raise UserError(error_msg)

    def _get_microsoft_sync_status(self):
        """ Returns the calendar synchronization status (active, paused or stopped). """
        status = "sync_active"
        if self.env['ir.config_parameter'].sudo().get_bool("microsoft_calendar_sync_paused"):
            status = "sync_paused"
        elif self.sudo().microsoft_calendar_token and not self.sudo().microsoft_synchronization_stopped:
            status = "sync_active"
        elif self.sudo().microsoft_synchronization_stopped:
            status = "sync_stopped"
        return status

    def _sync_microsoft_calendar(self):
        self.ensure_one()
        if self._get_microsoft_sync_status() != "sync_active":
            return False

        # Set the first synchronization date as an ICP parameter before writing the variable
        # 'microsoft_calendar_sync_token' below, so we identify the first synchronization.
        self._set_ICP_first_synchronization_date(fields.Datetime.now())

        calendar_service = self.env["calendar.event"]._get_microsoft_service()
        full_sync = not bool(self.sudo().microsoft_calendar_sync_token)
        with microsoft_calendar_token(self) as token:
            try:
                events, next_sync_token = calendar_service.get_events(self.sudo().microsoft_calendar_sync_token, token=token)
            except InvalidSyncToken:
                events, next_sync_token = calendar_service.get_events(token=token)
                full_sync = True
        self.res_users_settings_id.sudo().microsoft_calendar_sync_token = next_sync_token

        # Microsoft -> Odoo
        synced_events, synced_recurrences = self.env['calendar.event']._sync_microsoft2odoo(events) if events else (self.env['calendar.event'], self.env['calendar.recurrence'])

        # Odoo -> Microsoft
        recurrences = self.env['calendar.recurrence']._get_microsoft_records_to_sync(full_sync=full_sync)
        recurrences -= synced_recurrences
        recurrences._sync_odoo2microsoft()
        synced_events |= recurrences.calendar_event_ids

        events = self.env['calendar.event']._get_microsoft_records_to_sync(full_sync=full_sync)
        (events - synced_events)._sync_odoo2microsoft()
        self.sudo().microsoft_last_sync_date = datetime.now()

        return bool(events | synced_events) or bool(recurrences | synced_recurrences)

    @api.model
    def _sync_all_microsoft_calendar(self):
        """ Cron job """
        users = self.env['res.users'].sudo().search([('microsoft_calendar_rtoken', '!=', False), ('microsoft_synchronization_stopped', '=', False)])
        for user in users:
            _logger.info("Calendar Synchro - Starting synchronization for %s", user)
            try:
                user.with_user(user).sudo()._sync_microsoft_calendar()
                self.env.cr.commit()
            except Exception as e:
                _logger.exception("[%s] Calendar Synchro - Exception : %s!", user, exception_to_unicode(e))
                self.env.cr.rollback()

    @api.model
    def _sync_light_microsoft_calendar(self):
        """ Cron job per la sincronizzazione veloce (Light Sync) """
        users_to_sync = self.sudo().search([('microsoft_calendar_rtoken', '!=', False)])
        for user in users_to_sync:
            if user._get_microsoft_sync_status() == "sync_active":
                user.with_user(user)._sync_light_microsoft_events()

    def _sync_light_microsoft_events(self):
        self.ensure_one()
        domain = [
            ('recurrency', '=', False),
            ('need_sync_m', '=', True),
            '|',
            ('user_id', '=', self.id),
            ('partner_ids', 'in', self.partner_id.id),
        ]
        events_to_sync = self.env['calendar.event'].search(domain)
        if events_to_sync:
            events_to_sync.with_context(microsoft_sync_light=True)._sync_odoo2microsoft()

    @api.model
    def stop_microsoft_synchronization(self):
        self.env.user.microsoft_synchronization_stopped = True
        self.env.user.microsoft_last_sync_date = None
        self.env.user._set_microsoft_auth_tokens(False, False, 0)
        self.env.user.sudo().write({
            'microsoft_calendar_sync_token': False,
            'microsoft_last_sync_date': False
        })

    @api.model
    def restart_microsoft_synchronization(self):
        self.env.user.microsoft_last_sync_date = datetime.now()
        self.env.user.microsoft_synchronization_stopped = False
        self.env['calendar.recurrence']._restart_microsoft_sync()
        self.env['calendar.event']._restart_microsoft_sync()

    def unpause_microsoft_synchronization(self):
        # Database-wide setting
        if not (self.env.su or self.env.user._is_system()):
            raise AccessError(_("Only administrators can pause or resume the synchronization."))
        self.env['ir.config_parameter'].sudo().set_bool("microsoft_calendar_sync_paused", False)

    def pause_microsoft_synchronization(self):
        # Database-wide setting
        if not (self.env.su or self.env.user._is_system()):
            raise AccessError(_("Only administrators can pause or resume the synchronization."))
        self.env['ir.config_parameter'].sudo().set_bool("microsoft_calendar_sync_paused", True)

    @api.model
    def _has_setup_microsoft_credentials(self):
        """ Checks if both Client ID and Client Secret are defined in the database. """
        ICP_sudo = self.env['ir.config_parameter'].sudo()
        client_id = self.env['microsoft.service']._get_microsoft_client_id('calendar')
        client_secret = microsoft_service._get_microsoft_client_secret(ICP_sudo, 'calendar')
        return bool(client_id and client_secret)

    @api.model
    def get_calendar_sync_email(self):
        return self.env.user.microsoft_account_email or super().get_calendar_sync_email()

    @api.model
    def check_calendar_credentials(self):
        res = super().check_calendar_credentials()
        res['microsoft_calendar'] = self._has_setup_microsoft_credentials()
        return res

    def check_synchronization_status(self):
        res = super().check_synchronization_status()
        credentials_status = self.check_calendar_credentials()
        sync_status = 'missing_credentials'
        if credentials_status.get('microsoft_calendar'):
            sync_status = self._get_microsoft_sync_status()
            if sync_status == 'sync_active' and not self.sudo().microsoft_calendar_token:
                sync_status = 'sync_stopped'
        res['microsoft_calendar'] = sync_status
        return res

    def _has_any_active_synchronization(self):
        """
        Check if synchronization is active for Microsoft Calendar.
        This function retrieves the synchronization status from the user's environment
        and checks if the Microsoft Calendar synchronization is active.

        :return: Action to delete the event
        """
        sync_status = self.check_synchronization_status()
        res = super()._has_any_active_synchronization()
        if sync_status.get('microsoft_calendar') == 'sync_active':
            return True
        return res

    def _set_ICP_first_synchronization_date(self, now):
        """
        Set the first synchronization date as an ICP parameter when applicable (param not defined yet
        and calendar never synchronized before). This parameter is used for not synchronizing previously
        created Odoo events and thus avoid spamming invitations for those events.
        """
        ICP = self.env['ir.config_parameter'].sudo()
        first_synchronization_date = ICP.get_str('microsoft_calendar.sync.first_synchronization_date')

        if not first_synchronization_date:
            # Check if any calendar has synchronized before by checking the user's tokens.
            any_calendar_synchronized = self.env['res.users'].sudo().search_count(
                domain=[('microsoft_calendar_sync_token', '!=', False)],
                limit=1
            )

            # Check if any user synchronized its calendar before by saving the date token.
            # Add one minute of time diff for avoiding write time delay conflicts with the next sync methods.
            if not any_calendar_synchronized:
                ICP.set_str('microsoft_calendar.sync.first_synchronization_date', now - timedelta(minutes=1))

    def _set_microsoft_auth_tokens(self, access_token, refresh_token, ttl):
        super()._set_microsoft_auth_tokens(access_token, refresh_token, ttl)
        self.microsoft_account_email = self._get_email_from_outlook(access_token) if access_token else False

    def _get_email_from_outlook(self, token, timeout=TIMEOUT):
        url = '/v1.0/me'
        headers = {'Content-type': 'application/json', 'Authorization': 'Bearer %s' % token}
        try:
            status, user_info, _ = self.env["microsoft.service"]._do_request(url, {}, headers, method='GET', timeout=timeout)
        except requests.exceptions.HTTPError as e:
            _logger.error('Error getting outlook email: %s', e)
        else:
            return user_info.get('mail') or user_info.get('userPrincipalName') if status == 200 else False
        return False

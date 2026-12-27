# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging

from collections import defaultdict
from datetime import datetime
from dateutil.relativedelta import relativedelta
from uuid import uuid4

from odoo import api, fields, models, tools, _
from odoo.addons.sms.tools.sms_api import SmsApi
from odoo.fields import Domain
from odoo.tools.urls import urljoin as url_join

_logger = logging.getLogger(__name__)


class SmsSms(models.Model):
    _name = 'sms.sms'
    _description = 'Outgoing SMS'
    _rec_name = 'number'
    _order = 'id DESC'

    @property
    def IAP_TO_SMS_STATE_SUCCESS(self):
        return {
            'processing': 'process',
            'success': 'pending',
            # These below are not returned in responses from IAP API in _send but are received via webhook events.
            'sent': 'pending',
            'delivered': 'sent',
        }

    @property
    def BOUNCE_DELIVERY_ERRORS(self):
        return {'sms_invalid_destination', 'sms_not_allowed', 'sms_rejected'}

    @property
    def DELIVERY_ERRORS(self):
        return {'sms_expired', 'sms_not_delivered', *self.BOUNCE_DELIVERY_ERRORS}

    uuid = fields.Char('UUID', copy=False, readonly=True, default=lambda self: uuid4().hex,
                       help='Alternate way to identify a SMS record, used for delivery reports')
    number = fields.Char('Number')
    body = fields.Text()
    partner_id = fields.Many2one('res.partner', 'Customer')
    mail_message_id = fields.Many2one('mail.message', index=True)
    record_company_id = fields.Many2one('res.company', 'Company', ondelete='set null')
    state = fields.Selection([
        ('outgoing', 'In Queue'),
        ('process', 'Processing'),
        ('pending', 'Sent'),
        ('sent', 'Delivered'),  # As for notifications and traces
        ('error', 'Error'),
        ('canceled', 'Cancelled')
    ], 'SMS Status', readonly=True, copy=False, default='outgoing', required=True)
    failure_type = fields.Selection([
        ("unknown", "Unknown error"),
        ('sms_number_missing', 'Missing Number'),
        ('sms_number_format', 'Wrong Number Format'),
        ('sms_country_not_supported', 'Country Not Supported'),
        ('sms_registration_needed', 'Country-specific Registration Required'),
        ('sms_credit', 'Insufficient Credit'),
        ('sms_database_non_active', 'Database non active'),
        ('sms_server', 'Server Error'),
        ('sms_acc', 'Unregistered Account'),
        # mass mode specific codes, generated internally, not returned by IAP.
        ('sms_blacklist', 'Blacklisted'),
        ('sms_duplicate', 'Duplicate'),
        ('sms_optout', 'Opted Out'),
    ], copy=False)
    sms_tracker_id = fields.Many2one('sms.tracker', string='SMS trackers', compute='_compute_sms_tracker_id')
    to_delete = fields.Boolean(
        'Marked for deletion', default=False,
        help='Will automatically be deleted, while notifications will not be deleted in any case.'
    )
    sms_type = fields.Selection([
        ('marketing', 'Marketing'),
        ('alert', 'Alert'),
    ])

    _uuid_unique = models.Constraint(
        'unique(uuid)',
        'UUID must be unique',
    )

    @api.model_create_multi
    def create(self, vals_list):
        self.env.ref('sms.ir_cron_sms_scheduler_action')._trigger()
        for vals in vals_list:
            vals['record_company_id'] = vals.get('record_company_id') or self.env.company.id
        return super().create(vals_list)

    @api.depends('uuid')
    def _compute_sms_tracker_id(self):
        self.sms_tracker_id = False
        existing_trackers = self.env['sms.tracker'].search([('sms_uuid', 'in', self.filtered('uuid').mapped('uuid'))])
        tracker_ids_by_sms_uuid = {tracker.sms_uuid: tracker.id for tracker in existing_trackers}
        for sms in self.filtered(lambda s: s.uuid in tracker_ids_by_sms_uuid):
            sms.sms_tracker_id = tracker_ids_by_sms_uuid[sms.uuid]

    def action_set_canceled(self):
        self._update_sms_state_and_trackers('canceled')

    def action_set_error(self, failure_type):
        self._update_sms_state_and_trackers('error', failure_type=failure_type)

    def action_set_outgoing(self):
        self._update_sms_state_and_trackers('outgoing', failure_type=False)

    def send(self, unlink_sent=True, raise_exception=False):
        """ Main API method to send SMS.

        This contacts an external server. If the transaction fails, it may be
        retried which can result in sending multiple SMS messages!

          :param unlink_sent: unlink sent SMS after IAP feedback;
          :param raise_exception: raise if there is an issue contacting IAP;
        """
        domain = [('state', '=', 'outgoing'), ('to_delete', '!=', True)]
        to_send = self.try_lock_for_update().filtered_domain(domain)

        for sms_api, sms in to_send._split_by_api():
            for batch_ids in sms._split_batch():
                self.browse(batch_ids).with_context(sms_api=sms_api)._send(
                    unlink_sent=unlink_sent,
                    raise_exception=raise_exception,
                )

    def _split_by_api(self):
        """ Split SMS by API to use, as the provider is company dependent. Accounts of
        external providers may differ between companies, hence one API object per
        company. IAP has a single account, all its SMS are sent together. """
        sms_by_company = defaultdict(self.browse)
        for sms in self:
            sms_by_company[sms._get_sms_company()] += sms
        iap_sms = self.browse()
        for company, company_sms in sms_by_company.items():
            sms_api_class = company._get_sms_api_class()
            if sms_api_class is SmsApi:
                iap_sms += company_sms
                continue
            sms_api = sms_api_class(self.env)
            sms_api._set_company(company)
            yield sms_api, company_sms
        if iap_sms:
            yield SmsApi(self.env), iap_sms

    def resend_failed(self):
        sms_to_send = self.filtered(lambda sms: sms.state == 'error' and not sms.to_delete)
        sms_to_send.state = 'outgoing'
        notification_title = _('Warning')
        notification_type = 'danger'

        if sms_to_send:
            sms_to_send.send()
            success_sms = len(sms_to_send) - len(sms_to_send.exists())
            if success_sms > 0:
                notification_title = _('Success')
                notification_type = 'success'
                notification_message = _('%(count)s out of the %(total)s selected SMS Text Messages have successfully been resent.', count=success_sms, total=len(self))
            else:
                notification_message = _('The SMS Text Messages could not be resent.')
        else:
            notification_message = _('There are no SMS Text Messages to resend.')
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': notification_title,
                'message': notification_message,
                'type': notification_type,
            }
        }

    @api.model
    def _process_queue(self):
        """ CRON job to send queued SMS messages. """
        domain = [('state', '=', 'outgoing'), ('to_delete', '!=', True)]

        batch_size = self._get_send_batch_size()
        records = self.search(domain, limit=batch_size, order='id').try_lock_for_update()
        if not records:
            return
        for sms_api, sms in records._split_by_api():
            sms.with_context(sms_api=sms_api)._send(unlink_sent=True, raise_exception=False)
        self.env['ir.cron']._commit_progress(len(records), remaining=self.search_count(domain) if len(records) == batch_size else 0)

    def _get_send_batch_size(self):
        return self.env['ir.config_parameter'].sudo().get_int('sms.session.batch.size') or 500

    def _get_sms_company(self):
        return self.mail_message_id.record_company_id or self.record_company_id or self.env.company

    def _split_batch(self):
        batch_size = self._get_send_batch_size()
        yield from tools.split_every(batch_size, self.ids)

    def _send(self, unlink_sent=True, raise_exception=False):
        """Send SMS after checking the number (presence and formatting)."""
        sms_api = self.env.context.get('sms_api')
        if not sms_api:
            company = self._get_sms_company()
            company.ensure_one()  # should always be the case since the grouping is done in `send` or `_process_queue`
            sms_api = company._get_sms_api_class()(self.env)

        return self._send_with_api(
            sms_api,
            unlink_sent=unlink_sent,
            raise_exception=raise_exception,
        )

    def _send_with_api(self, sms_api, unlink_sent=True, raise_exception=False):
        """Send SMS after checking the number (presence and formatting)."""
        messages = [{
            'content': body,
            'numbers': [{'number': sms.number, 'uuid': sms.uuid} for sms in body_sms_records],
            'sms_type': 'marketing' if 'marketing' in body_sms_records.mapped('sms_type') else 'alert',
        } for body, body_sms_records in self.grouped('body').items()]

        delivery_reports_url = url_join(self[0].get_base_url(), '/sms/status')
        try:
            results = sms_api._send_sms_batch(messages, delivery_reports_url=delivery_reports_url)
        except Exception as e:
            _logger.info('Sent batch %s SMS: %s: failed with exception %s', len(self.ids), self.ids, e)
            if raise_exception:
                raise
            results = [{'uuid': sms.uuid, 'state': 'server_error'} for sms in self]
        else:
            _logger.info('Send batch %s SMS: %s: gave %s', len(self.ids), self.ids, results)

        results_uuids = [result['uuid'] for result in results]
        all_sms_sudo = self.env['sms.sms'].sudo().search([('uuid', 'in', results_uuids)]).with_context(sms_skip_msg_notification=True)

        to_delete = {'to_delete': True} if unlink_sent else {}
        for (iap_state, failure_reason), results_group in tools.groupby(results, key=lambda result: (result['state'], result.get('failure_reason'))):
            sms_sudo = all_sms_sudo.filtered(lambda s: s.uuid in {result['uuid'] for result in results_group})
            if success_state := self.IAP_TO_SMS_STATE_SUCCESS.get(iap_state):
                sms_sudo.sms_tracker_id._action_update_from_sms_state(success_state)
                sms_sudo.write({'state': success_state, 'failure_type': False, **to_delete})
            else:
                failure_type = sms_api.PROVIDER_TO_SMS_FAILURE_TYPE.get(iap_state, 'unknown')
                if failure_type != 'unknown':
                    sms_sudo.sms_tracker_id._action_update_from_sms_state('error', failure_type=failure_type, failure_reason=failure_reason)
                else:
                    sms_sudo.sms_tracker_id._action_update_from_provider_error(iap_state, failure_reason=failure_reason)
                sms_sudo.write({'state': 'error', 'failure_type': failure_type, **to_delete})

        all_sms_sudo._handle_call_result_hook(results)
        all_sms_sudo.mail_message_id._notify_message_notification_update()

    def _update_sms_state_and_trackers(self, new_state, failure_type=None):
        """Update sms state update and related tracking records (notifications, traces)."""
        self.write({'state': new_state, 'failure_type': failure_type})
        # Use sudo on mail.notification to allow writing other users' notifications; rights are already checked by sms write
        self.sms_tracker_id.sudo()._action_update_from_sms_state(new_state, failure_type=failure_type)

    def _handle_call_result_hook(self, results):
        """Further process SMS sending API results."""
        for result in results:
            if result["state"] == "insufficient_credit":
                self.env["iap.account"]._send_no_credit_notification(
                    service_name="sms",
                    title=_("Not enough credits to send SMS"),
                )
        pass

    @api.autovacuum
    def _gc_old_sms(self):
        """ Garbage collect sent and to_delete SMS. Also remove SMS in other
        state that are more than 'months_limit' month old, based on config
        parameter. Note that setting this parameter to a value <= 0 forces to
        keep all "not sent" history, e.g. for error tracking purpose. """
        # the 10000 limit is arbitrary, chosen a limit big enough to cleanup and
        # that should not take too much time
        unlink_limit = 10000
        months_limit = self.env['ir.config_parameter'].sudo().get_int("mass_mailing.cancelled_mails_months_limit", 6)
        conditions = Domain('state', 'in', 'sent')  # remove sent SMS directly
        if months_limit > 0:
            history_deadline = datetime.utcnow() - relativedelta(months=months_limit)
            conditions |= (Domain('state', '!=', 'outgoing') & Domain('write_date', '<=', history_deadline))
        to_remove = self.with_context(active_test=False).search(
            Domain('to_delete', '=', True) & conditions,
            order="id asc", limit=unlink_limit,
        )
        to_remove.with_context(prefetch_fields=False).unlink()
        _logger.info("GC'd %d sms marked for deletion", len(to_remove))

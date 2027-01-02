from datetime import timedelta

from odoo import api, fields, models

# When to request the delivery report of an SMS, after it was sent
DELIVERY_CHECK_DELAYS = (
    timedelta(minutes=15),
    timedelta(hours=1),
    timedelta(hours=6),
    timedelta(hours=24),
    timedelta(hours=48),
)
# Give up afterwards, leaving time to a late job to run the last check
DELIVERY_CHECK_LIMIT = timedelta(hours=49)


class SmsTracker(models.Model):
    _inherit = 'sms.tracker'

    sms_textsms_message_id = fields.Char(string='TextSMS Message ID', readonly=True)
    sms_textsms_company_id = fields.Many2one('res.company', string='TextSMS Company', readonly=True, ondelete='set null')
    sms_textsms_sent_date = fields.Datetime(string='Sent to TextSMS on', readonly=True)
    sms_textsms_next_check = fields.Datetime(
        string='Next TextSMS Delivery Check', readonly=True, index='btree_not_null',
        help='Empty when there is no delivery report to request anymore.')

    def _set_textsms_message(self, message_id, company):
        now = fields.Datetime.now()
        self.write({
            'sms_textsms_company_id': company.id,
            'sms_textsms_message_id': message_id,
            'sms_textsms_next_check': now + DELIVERY_CHECK_DELAYS[0],
            'sms_textsms_sent_date': now,
        })

    def _get_textsms_next_check(self):
        """ Next check in the future: those missed by a late job are skipped. """
        self.ensure_one()
        now = fields.Datetime.now()
        for delay in DELIVERY_CHECK_DELAYS:
            if self.sms_textsms_sent_date + delay > now:
                return self.sms_textsms_sent_date + delay
        return False

    def _update_from_textsms_report(self, status, description):
        self.ensure_one()
        if status == 'delivered':
            self._action_update_from_sms_state('sent')
        elif status == 'failed':
            self._action_update_from_provider_error('not_delivered', failure_reason=description)
        self.sms_textsms_next_check = self._get_textsms_next_check() if status == 'waiting' else False

    @api.model
    def _cron_fetch_textsms_reports(self):
        """ CRON job requesting the due delivery reports, one request by SMS.

        When TextSMS is unavailable for a company, its other SMS are left untouched until
        the next run, in order not to wait for a timeout for each of them. """
        now = fields.Datetime.now()
        self.search([
            ('sms_textsms_next_check', '!=', False),
            ('sms_textsms_sent_date', '<', now - DELIVERY_CHECK_LIMIT),
        ]).sms_textsms_next_check = False

        ids_by_company = {}
        for company, trackers in self._read_group(
            [('sms_textsms_next_check', '<=', now), ('sms_textsms_company_id', '!=', False)],
            ['sms_textsms_company_id'],
            ['id:recordset'],
        ):
            sms_api = company._get_textsms_api()
            if sms_api._has_credentials():
                ids_by_company[sms_api] = trackers.ids

        remaining = sum(len(ids) for ids in ids_by_company.values())
        IrCron = self.env['ir.cron']
        if not IrCron._commit_progress(remaining=remaining):
            return
        for sms_api, tracker_ids in ids_by_company.items():
            for index, tracker_id in enumerate(tracker_ids):
                tracker = self.browse(tracker_id).try_lock_for_update()
                if tracker:
                    status, description = sms_api._get_delivery_report(tracker.sms_textsms_message_id)
                    if status == 'unavailable':
                        # not remaining: the job would otherwise be run again immediately
                        remaining -= len(tracker_ids) - index
                        if not IrCron._commit_progress(remaining=remaining):
                            return
                        break
                    tracker._update_from_textsms_report(status, description)
                remaining -= 1
                if not IrCron._commit_progress(1, remaining=remaining):
                    return

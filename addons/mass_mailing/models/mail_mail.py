# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re
import werkzeug.urls

from datetime import datetime
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, tools


class MailMail(models.Model):
    """Add the mass mailing campaign data to mail"""
    _inherit = 'mail.mail'

    mailing_id = fields.Many2one('mailing.mailing', string='Mass Mailing')
    mailing_trace_ids = fields.One2many('mailing.trace', 'mail_mail_id', string='Statistics')

    def _get_tracking_url(self):
        token = self._generate_mail_recipient_token(self.id)
        # Build the tracking URL on the recipient's website, like the rendered body (multi-website setups).
        # Recipient is used only for its base URL: sending does not depend on access to it.
        record = self.env[self.model].browse(self.res_id) if (self.mailing_id and self.model and self.res_id) else self
        return tools.urls.urljoin(
            record.sudo().get_base_url(),
            f'mail/track/{self.id}/{token}/blank.gif'
        )

    @api.model
    def _generate_mail_recipient_token(self, mail_id):
        return tools.hmac(self.env(su=True), 'mass_mailing-mail_mail-open', mail_id)

    def _filter_mail_mail_servers(self, mail_servers):
        mail_servers = super()._filter_mail_mail_servers(mail_servers)
        if self.mailing_id:
            mail_servers = mail_servers.filtered(lambda s: not s.owner_user_id)
        return mail_servers

    def _prepare_outgoing_body(self):
        """ Override to add the tracking URL to the body and to add trace ID in
        shortened urls """
        self.ensure_one()
        # super() already cleans pseudo-void content from editor
        body = super()._prepare_outgoing_body()

        # traces track sending, as notifications: sending does not depend on mass mailing rights
        if body and self.mailing_id and (traces_sudo := self.sudo().mailing_trace_ids):
            Wrapper = body.__class__
            for match in set(re.findall(tools.mail.URL_REGEX, body)):
                href = match[0]
                url = match[1]

                parsed = werkzeug.urls.url_parse(url, scheme='http')

                if parsed.scheme.startswith('http') and parsed.path.startswith('/r/'):
                    new_href = href.replace(url, f"{url}/m/{traces_sudo[0].id}")
                    body = body.replace(Wrapper(href), Wrapper(new_href))

            # generate tracking URL
            tracking_url = self._get_tracking_url()
            body = tools.mail.append_content_to_html(
                body,
                f'<img src="{tracking_url}"/>',
                plaintext=False,
            )
        return body

    def _prepare_outgoing_list(self, mail_server=False, doc_to_followers=None):
        """ Update mailing specific links to replace generic unsubscribe and
        view links by email-specific links. Also add headers to allow
        unsubscribe from email managers. """
        email_list = super()._prepare_outgoing_list(mail_server=mail_server, doc_to_followers=doc_to_followers)
        if not self.res_id or not self.mailing_id:
            return email_list

        # The body was rendered with the recipient's base URL (per-website in multi-website
        # setups), so build the links on that same base URL for the substitutions below to match.
        # Recipient is used only for its base URL: sending does not depend on access to it.
        # sudo: linked document: avoid ACL issue, used only to generate links before sending
        recipient_su = (self.env[self.model].browse(self.res_id) if self.model else self.mailing_id).sudo()
        base_url = recipient_su.get_base_url()
        mailing = self.mailing_id.with_context(mailing_recipient_record=recipient_su)
        for email_values in email_list:
            if not email_values['email_to']:
                continue

            # prepare links with normalize email
            email_normalized = tools.email_normalize(email_values['email_to'][0], strict=False)
            email_to = email_normalized or email_values['email_to'][0]

            unsubscribe_url = mailing._get_unsubscribe_url(email_to, self.res_id)
            unsubscribe_oneclick_url = mailing._get_unsubscribe_oneclick_url(email_to, self.res_id)
            view_url = mailing._get_view_url(email_to, self.res_id)

            # replace links in body
            if not tools.is_html_empty(email_values['body']):
                # replace generic link by recipient-specific one, except if we know
                # by advance it won't work (i.e. testing mailing scenario)
                if f'{base_url}/unsubscribe_from_list' in email_values['body'] and not self.env.context.get('mailing_test_mail'):
                    email_values['body'] = email_values['body'].replace(
                        f'{base_url}/unsubscribe_from_list',
                        unsubscribe_url,
                    )
                if f'{base_url}/view' in email_values['body']:
                    email_values['body'] = email_values['body'].replace(
                        f'{base_url}/view',
                        view_url,
                    )

            # add headers
            email_values['headers'].update({
                'List-Unsubscribe': f'<{unsubscribe_oneclick_url}>',
                'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
                'Precedence': 'list',
                'X-Auto-Response-Suppress': 'OOF',  # avoid out-of-office replies from MS Exchange
            })
        return email_list

    def _postprocess_sent_message(self, success_pids, success_emails, failure_reason=False, failure_type=None):
        # traces track sending, as notifications: sending does not depend on mass mailing rights
        traces_sudo = self.filtered('mailing_id').sudo().mailing_trace_ids
        if failure_type:  # we consider that a recipient error is a failure with mass mailing and show them as failed
            traces_sudo.set_failed(failure_type=failure_type)
        else:
            traces_sudo.set_sent()
        return super()._postprocess_sent_message(success_pids, success_emails, failure_reason=failure_reason, failure_type=failure_type)

    @api.autovacuum
    def _gc_canceled_mail_mail(self):
        """Garbage collects old canceled mail.mail records as we consider
        nobody is going to look at them anymore, becoming noise."""
        # The 10000 limit is arbitrary, chosen a big limit so that the cleaning can be shorter and not too big so that we don't block the server
        months_limit = self.env['ir.config_parameter'].sudo().get_int("mass_mailing.cancelled_mails_months_limit", 6)
        if months_limit <= 0:
            return
        history_deadline = datetime.utcnow() - relativedelta(months=months_limit)  # 6 months history will be kept
        canceled_mails = self.with_context(active_test=False).search([('state', '=', 'cancel'), ('write_date', '<=', history_deadline)], order="id asc", limit=10000)
        # about linked mail_message: 'is_notification' is in charge of choosing to
        # delete the mail.message or not, see MailMail.unlink()
        canceled_mails.with_context(prefetch_fields=False).unlink()

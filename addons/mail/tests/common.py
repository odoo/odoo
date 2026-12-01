import email
import email.policy
from itertools import chain, repeat
import json
import re
import logging
import time
import werkzeug

from ast import literal_eval
from contextlib import contextmanager
from datetime import datetime, timedelta
from functools import partial
from lxml import html
from markupsafe import Markup
from random import randint
from unittest.mock import patch
from urllib.parse import urlparse, urlencode, parse_qsl

from odoo import tools
from odoo.addons.base.models.ir_mail_server import IrMail_Server
from odoo.addons.base.models.ir_mail_server import MailDeliveryException
from odoo.addons.base.tests.common import MockSmtplibCase
from odoo.addons.bus.models.bus import BusBus
from odoo.addons.bus.tests.common import BusCase, BusResult, pop_store_version
from odoo.addons.mail.models import mail_push_device
from odoo.addons.mail.models.mail_mail import MailMail
from odoo.addons.mail.models.mail_message import MailMessage
from odoo.addons.mail.models.mail_notification import MailNotification
from odoo.addons.mail.models.res_users import ResUsers
from odoo.addons.mail.tools.discuss import Store
from odoo.tests import common, RecordCapturer, new_test_user, tagged
from odoo.tools import LazyTranslate, mute_logger, mail as mail_lib
from odoo.tools.mail import email_normalize, email_split_and_format_normalize, formataddr
from odoo.tools.misc import formatLang, format_amount
from odoo.tools.translate import code_translations

_logger = logging.getLogger(__name__)
_test_lt = LazyTranslate(__name__)

mail_new_test_user = partial(new_test_user, context={'mail_create_nolog': True,
                                                     'mail_create_nosubscribe': True,
                                                     'mail_notrack': True,
                                                     'no_reset_password': True})


class MockEmail(common.BaseCase, MockSmtplibCase):
    """ Tools, helpers and asserts for mailgateway-related tests

    Useful reminders
        Mail state: ('outgoing', 'Outgoing'), ('sent', 'Sent'),
                    ('received', 'Received'), ('exception', 'Delivery Failed'),
                    ('cancel', 'Cancelled')
    """

    @classmethod
    def setUpClass(cls):
        super(MockEmail, cls).setUpClass()
        cls._mc_enabled = False

    def setUp(self):
        super().setUp()
        self.is_mail_track_installed = 'mail_tracking' in self.env['ir.module.module']._installed()

    # ------------------------------------------------------------
    # GATEWAY MOCK
    # ------------------------------------------------------------

    @contextmanager
    def mock_push_to_end_point(self, max_direct_push=5):
        with patch.object(mail_push_device, 'push_to_end_point') as patched_push, \
             patch('odoo.addons.mail.models.mail_push_device.MAX_DIRECT_PUSH', max_direct_push):
            self.push_to_end_point_mocked = patched_push
            yield

    @contextmanager
    def _mock_push_to_end_point(self, max_direct_push=5):
        mock = self.mock_push_to_end_point(max_direct_push=max_direct_push)
        mock.__enter__()  # noqa: PLC2801
        self.addCleanup(lambda: mock.__exit__(None, None, None))

    @contextmanager
    def mock_mail_gateway(self, mail_unlink_sent=False):
        build_email_origin = IrMail_Server._build_email__
        send_email_origin = IrMail_Server.send_email
        mail_create_origin = MailMail.create
        mail_private_send_origin = MailMail._send
        mail_unlink_origin = MailMail.unlink
        self.mail_unlink_sent = mail_unlink_sent
        self._init_mail_mock()

        def _ir_mail_server_build_email(model, email_from, email_to, subject, body, **kwargs):
            data = {
                'email_from': email_from,
                'email_to': email_to,
                'subject': subject,
                'body': body,
                **kwargs,
            }
            res = build_email_origin(model, email_from, email_to, subject, body, **kwargs)
            data['EmailMessage'] = res
            if attachments := data.get('attachments'):
                data['attachments'] = [(name, data.content, mime) for name, data, mime in attachments]
            self._mails.append(data)
            return res

        def _mail_mail_create(model, *args, **kwargs):
            res = mail_create_origin(model, *args, **kwargs)
            self._new_mails += res.sudo()
            return res

        def _mail_mail_unlink(model, *args, **kwargs):
            if self.mail_unlink_sent:
                return mail_unlink_origin(model, *args, **kwargs)
            return True

        with self.mock_smtplib_connection(), \
             patch.object(IrMail_Server, '_build_email__', autospec=True, wraps=IrMail_Server, side_effect=_ir_mail_server_build_email) as build_email_mocked, \
             patch.object(IrMail_Server, 'send_email', autospec=True, wraps=IrMail_Server, side_effect=send_email_origin) as send_email_mocked, \
             patch.object(MailMail, 'create', autospec=True, wraps=MailMail, side_effect=_mail_mail_create) as mail_mail_create_mocked, \
             patch.object(MailMail, '_send', autospec=True, wraps=MailMail, side_effect=mail_private_send_origin) as mail_mail_private_send_mocked, \
             patch.object(MailMail, 'unlink', autospec=True, wraps=MailMail, side_effect=_mail_mail_unlink), \
             patch.object(mail_push_device, 'push_to_end_point') as patched_push:
            self.build_email_mocked = build_email_mocked
            self.send_email_mocked = send_email_mocked
            self.mail_mail_create_mocked = mail_mail_create_mocked
            self.mail_mail_private_send_mocked = mail_mail_private_send_mocked
            self.push_to_end_point_mocked = patched_push
            yield

    @contextmanager
    def mock_send_email_delivery_exception(self, fail_emails, error="OutboundSpamException"):
        """ Small tooling to simulate a crash at sending (smtp management level)
        for some specific emails. """
        send_current = self.send_email_mocked.side_effect
        self.addCleanup(setattr, self.send_email_mocked, 'side_effect', send_current)

        def _send_email(model, message, **kwargs):
            if message['To'] in fail_emails:
                raise MailDeliveryException(error)
            return send_current(model, message, **kwargs)

        self.send_email_mocked.side_effect = _send_email
        yield

    def _init_mail_mock(self):
        self._mails = []
        self._new_mails = self.env['mail.mail'].sudo()

    @classmethod
    def _init_mail_gateway(cls):
        super()._init_mail_gateway()
        # main company alias parameters
        cls.alias_domain = 'test.mycompany.com'
        cls.alias_catchall = 'catchall.test'
        cls.alias_bounce = 'bounce.test'
        cls.default_from = 'notifications.test'
        cls.default_from_filter = False
        cls.env['ir.config_parameter'].set_str('mail.default.from_filter', cls.default_from_filter)

        # ensure global alias domain for tests: to ease tests, search or create
        # the default test domains
        cls.env['mail.alias.domain'].search([]).write({'sequence': 9999})
        cls.mail_alias_domain = cls._init_alias_domain(cls.alias_domain, {
            'bounce_alias': cls.alias_bounce,
            'catchall_alias': cls.alias_catchall,
            'company_ids': [(4, cls.env.ref('base.user_admin').company_id.id)],
            'default_from': cls.default_from,
            'name': cls.alias_domain,
            'sequence': 1,
        })
        if cls._mc_enabled:
            # alias domain specific to new company
            cls.alias_bounce_c2 = 'bounce.c2'
            cls.alias_catchall_c2 = 'catchall.c2'
            cls.alias_default_from_c2 = 'notifications.c2'
            cls.alias_domain_c2_name = 'test.mycompany2.com'
            cls.mail_alias_domain_c2 = cls._init_alias_domain(cls.alias_domain_c2_name, {
                'bounce_alias': cls.alias_bounce_c2,
                'catchall_alias': cls.alias_catchall_c2,
                'company_ids': [(4, cls.company_2.id)],
                'default_from': cls.alias_default_from_c2,
                'name': cls.alias_domain_c2_name,
                'sequence': 2,
            })

            # alias domain specific to third company
            cls.alias_bounce_c3 = 'bounce.c3'
            cls.alias_catchall_c3 = 'catchall.c3'
            cls.alias_default_from_c3 = 'notifications.c3'
            cls.alias_domain_c3_name = 'test.mycompany3.com'
            cls.mail_alias_domain_c3 = cls._init_alias_domain(cls.alias_domain_c3_name, {
                'bounce_alias': cls.alias_bounce_c3,
                'catchall_alias': cls.alias_catchall_c3,
                'company_ids': [(4, cls.company_3.id)],
                'default_from': cls.alias_default_from_c3,
                'name': cls.alias_domain_c3_name,
                'sequence': 3,
            })

        # mailer daemon email preformatting
        cls.mailer_daemon_email = formataddr(('MAILER-DAEMON', f'{cls.alias_bounce}@{cls.alias_domain}'))

    @classmethod
    def _init_alias_domain(cls, name, values):
        alias_domain = cls.env['mail.alias.domain'].search([('name', '=', name)])
        if alias_domain:
            alias_domain.write(values)
        else:
            alias_domain = cls.env['mail.alias.domain'].create(values)
        return alias_domain

    # ------------------------------------------------------------
    # GATEWAY TOOLS
    # ------------------------------------------------------------

    def format(self, template, to='groups@example.com, other@gmail.com', subject='Frogs',
               email_from='Sylvie Lelitre <test.sylvie.lelitre@agrolait.com>', return_path='', cc='',
               extra='', msg_id='<1198923581.41972151344608186760.JavaMail@agrolait.com>',
               references='', date='Fri, 10 Aug 2012 14:16:26 +0000', **kwargs):
        if not return_path:
            return_path = '<whatever-2a840@postmaster.twitter.com>'
        return template.format(
            subject=subject, to=to, cc=cc,
            email_from=email_from, return_path=return_path,
            extra=extra, msg_id=msg_id, references=references, date=date,
            **kwargs)

    def format_and_process(self, template, email_from, to, subject='Frogs', cc='',
                           return_path='', extra='',  msg_id=False,
                           model=None, target_model='mail.test.gateway', target_field='name',
                           with_user=None, **kwargs):
        self.assertFalse(self.env[target_model].search([(target_field, '=', subject)]))
        if not msg_id:
            msg_id = "<%.7f-%05d-test@iron.sky>" % (time.time(), randint(0, 99998))

        if kwargs.pop('debug_log', False):
            _logger.info(
                '-- Simulate routing --\n-From: %s (Return-Path %s)\n-To: %s / CC: %s\n-Message-Id: %s / Extra: %s',
                email_from, return_path, to, cc, msg_id, extra,
            )
        mail = self.format(template, to=to, subject=subject, cc=cc,
                           return_path=return_path, extra=extra,
                           email_from=email_from, msg_id=msg_id,
                           **kwargs)
        save_original = kwargs.pop('save_original', False)
        # In real use case, fetched mail processing is executed with administrative right.
        self.env['mail.thread'].with_user(with_user or self.env.user).sudo().message_process(model, mail, save_original=save_original)
        return self.env[target_model].search([(target_field, '=', subject)])

    def _gateway_mail_reply(self, template, mail=None, email=None,
                            force_email_from=False, force_email_to=False,
                            force_return_path=False, cc=False,
                            extra=False, use_references=True, extra_references=False, use_in_reply_to=False,
                            target_model='mail.test.gateway', target_field='name',
                            debug_log=False):
        """ Low-level helper tool to simulate a reply through mailgateway.

        :param mail.mail mail: mail.mail to which we are replying
        :param email.Message email: email to which we are replying
        """
        if not mail and not email:
            raise ValueError('Wrong usage of _gateway_mail_reply')
        message_id = (mail and mail.message_id) or email['message_id']
        original_reply_to = (mail and mail.reply_to) or (email and email['reply_to'])
        original_to = (mail and mail.email_to) or (email and email['email_to'][0])
        original_subject = (mail and mail.subject) or (email and email['subject'])

        extra = f'{extra}\n' if extra else ''
        # compute reply headers
        if use_in_reply_to:
            extra = f'{extra}In-Reply-To:\r\n\t{message_id}\n'
        if use_references:
            extra = f'{extra}References:\r\n\t{message_id}\n'
            if extra_references:
                extra = f'{extra}\r{extra_references}\n'

        return self.format_and_process(
            template,
            force_email_from or original_to,
            force_email_to or original_reply_to,
            cc=cc,
            extra=extra,
            return_path=force_return_path or original_to,
            subject=f'Re: {original_subject}',
            target_field=target_field,
            target_model=target_model,
            debug_log=debug_log,
        )

    def gateway_mail_reply_from_smtp_email(self, template, source_smtp_to_list,
                                           reply_all=False, add_to_lst=False, cc=False,
                                           force_email_from=False, force_return_path=False,
                                           extra=False, use_references=True, extra_references=False, use_in_reply_to=False,
                                           debug_log=False,
                                           target_model='mail.test.gateway'):
        """ Tool to simulate a reply, based on outgoing SMTP emails.

        :param list source_smtp_to_list: find outgoing SMTP email based on their
          SMTP To header (should be a singleton list actually);
        """
        # find SMTP email based on recipients
        smtp_email = next(
            (m for m in self.emails if m['smtp_to_list'] == source_smtp_to_list),
            False
        )
        if not smtp_email:
            raise AssertionError(f'Not found SMTP email for {source_smtp_to_list}')
        # find matching mail.mail
        email = next(
            (m for m in self._mails if sorted(email_normalize(addr) for addr in m['email_to']) == sorted(source_smtp_to_list)),
            False
        )
        if not email:
            raise AssertionError(f'Not found matching mail.mail for {source_smtp_to_list}')

        # compute reply "To": either "reply-to" of email, either all recipients + reply_to - replier itself
        if not reply_all:
            replying_to = email['reply_to']
            replying_cc = []
        else:
            replying_to = ','.join([email['reply_to']] + [
                email for email in email_split_and_format_normalize(smtp_email['msg_to'])
                if email_normalize(email) not in source_smtp_to_list]
            )
            replying_cc = ','.join(([cc] if cc else []) + [
                email for email in email_split_and_format_normalize(smtp_email['msg_cc'])
                if email_normalize(email) not in source_smtp_to_list]
            )
        if add_to_lst:
            replying_to = f'{replying_to},{",".join(add_to_lst)}'
        with RecordCapturer(self.env['mail.message']) as capture_messages, \
             self.mock_mail_gateway():
            self._gateway_mail_reply(
                template, email=email,
                force_email_from=force_email_from, force_email_to=replying_to,
                force_return_path=force_return_path, cc=replying_cc,
                extra=extra, use_references=use_references, extra_references=extra_references, use_in_reply_to=use_in_reply_to,
                debug_log=debug_log,
                target_model=target_model,
            )
        return capture_messages.records

    def gateway_mail_reply_last_email(self, template, force_email_to=False, debug_log=False):
        """ Tool to automatically reply to last outgoing mail. """
        self.assertEqual(len(self._mails), 1)
        email = self._mails[0]  # keep out of mock, otherwise _mails is rewritten
        with RecordCapturer(self.env['mail.message']) as capture_messages, \
             self.mock_mail_gateway():
            self._gateway_mail_reply(
                template, email=email,
                force_email_to=force_email_to,
                debug_log=debug_log,
            )
        return capture_messages

    def gateway_mail_reply_wmail(self, template, record, mail_mail, debug_log=False):
        """ Simulate a reply through the mail gateway. Usage: giving an existing
        mail_mail sent to record, use its message-ID to simulate a reply. """
        return self._gateway_mail_reply(
            template, mail=mail_mail,
            target_field=record._rec_name,
            target_model=record._name,
            debug_log=debug_log,
        )

    def gateway_mail_reply_wrecord(self, template, record, use_in_reply_to=True, debug_log=False):
        """ Simulate a reply through the mail gateway. Usage: giving a record,
        find an email sent to them and use its message-ID to simulate a reply.

        Some noise is added in References just to test some robustness. """
        mail_mail = self._find_mail_mail_wrecord(record)

        if use_in_reply_to:
            disturbing_other_msg_id = False
            use_references = False
        else:
            disturbing_other_msg_id = '<123456.654321@another.host.com>'
            use_references = True
        return self._gateway_mail_reply(
            template, mail=mail_mail,
            use_references=use_references, extra_references=disturbing_other_msg_id,
            use_in_reply_to=use_in_reply_to,
            target_field=record._rec_name,
            target_model=record._name,
            debug_log=debug_log,
        )

    def gateway_mail_reply_wemail(self, template, email_to,
                                  target_model=None, target_field='name',
                                  debug_log=False):
        """ Simulate a reply through the mail gateway. Usage: giving a record,
        find an email sent to them and use its message-ID to simulate a reply.

        Some noise is added in References just to test some robustness. """
        email = self._find_sent_email_wemail(email_to)
        return self._gateway_mail_reply(
            template, email=email,
            use_in_reply_to=True,
            target_field=target_field,
            target_model=target_model,
            debug_log=debug_log,
        )

    def from_string(self, text):
        return email.message_from_string(text, policy=email.policy.SMTP)

    def assertHtmlEqual(self, value, expected, message=None):
        tree = html.fragment_fromstring(value, parser=html.HTMLParser(encoding='utf-8'), create_parent='body')

        # mass mailing: add base tag we have to remove
        for base_node in tree.xpath('//base'):
            base_node.getparent().remove(base_node)

        # chatter: read more / read less TODO

        # mass mailing: add base tag we have to remove
        expected_node = html.fragment_fromstring(expected, create_parent='body')

        if message:
            self.assertEqual(tree, expected_node, message)
        else:
            self.assertEqual(tree, expected_node)

    # ------------------------------------------------------------
    # GATEWAY GETTERS
    # ------------------------------------------------------------

    def _find_sent_email(self, email_from, emails_to, subject=None, body=None, attachment_names=None):
        """ Find an outgoing email based on from / to and optional subject, body
        and attachment names when having conflicts.

        :return sent_email: an outgoing email generated during the mock;
        """
        sent_emails = [
            mail for mail in self._mails
            if set(mail['email_to']) == set(emails_to) and mail['email_from'] == email_from
        ]
        if len(sent_emails) > 1:
            # try to better filter
            sent_email = next((mail for mail in sent_emails
                               if (subject is None or mail['subject'] == subject)
                               and (body is None or mail['body'] == body)
                               and (attachment_names is None
                                    or set(attachment_names) == set(attachment[0] for attachment in mail['attachments']))
                               ), False)
        else:
            sent_email = sent_emails[0] if sent_emails else False

        if not sent_email:
            debug_info = '\n'.join(
                f"From: {mail['email_from']} - To {mail['email_to']}"
                for mail in self._mails
            )
            raise AssertionError(
                f'sent mail not found for email_to {emails_to} from {email_from}'
                f'(optional: subject {subject})'
                f'\n--MOCK DATA\n{debug_info}'
            )

        return sent_email

    def _find_linked_trace_id_in_email(self, email):
        """Search for a link in the given email and identify the linked trace id from that link

        :param email: the email in which to look for the link and the corresponding trace id

        :return the trace id.
        """
        res = re.findall(mail_lib.HTML_TAG_URL_REGEX, email['body'])
        if (res):
            _, link_url, _, _ = res[0]
            if '/r/' in link_url:  # shortened link, like 'http://localhost:8069/r/LBG/m/53'
                parsed_url = werkzeug.urls.url_parse(link_url)
                path_items = parsed_url.path.split('/')
                _, trace_id = path_items[2], int(path_items[4])
                return trace_id

    def _find_sent_email_wemail(self, email_to, trace_id=None):
        """ Find a sent email with a given list of recipients. Email should match
        exactly the recipients.

        :param email-to: a list of emails that will be compared to email_to
          of sent emails (also a list of emails);
        :param trace_id: (optional) filter emails in which the links are linked
          to that trace;

        :return email: an email which is a dictionary mapping values given to
          ``build_email``;
        """
        for sent_email in self._mails:
            if set(sent_email['email_to']) == {email_to} and \
                 (trace_id is None or self._find_linked_trace_id_in_email(sent_email) == trace_id):
                break
        else:
            debug_info = '\n'.join(
                f"From: {mail['email_from']} - To {mail['email_to']}"
                for mail in self._mails
            )
            raise AssertionError(f'sent mail not found for email_to {email_to}\n{debug_info}')
        return sent_email

    def _filter_mail(self, status=None, mail_message=None, author=None, content=None, email_from=None):
        """ Filter mail generated during mock, based on common parameters

        :param status: state of mail.mail. If not void use it to filter mail.mail
          record;
        :param mail_message: optional check/filter on mail_message_id field aka
          a ``mail.message`` record;
        :param author: optional check/filter on author_id field aka a ``res.partner``
          record;
        :param content: optional check/filter on content, aka body_html (using an
          assertIn, not a pure equality check);
        :param email_from: optional check/filter on email_from field (may differ from
          author, used notably in case of concurrent mailings to distinguish emails);
        """
        filtered = self._new_mails.env['mail.mail']
        for mail in self._new_mails:
            if status is not None and mail.state != status:
                continue
            if mail_message is not None and mail.mail_message_id != mail_message:
                continue
            if author is not None and mail.author_id != author:
                continue
            if content is not None and content not in mail.body_html:
                continue
            if email_from is not None and mail.email_from != email_from:
                continue
            filtered += mail
        return filtered

    def _find_mail_mail_wid(self, mail_id, status=None, mail_message=None, author=None, content=None, email_from=None):
        """ Find a ``mail.mail`` record based on a given ID (used notably when having
        mail ID in mailing traces).

        :return mail: a ``mail.mail`` record generated during the mock and matching
          given ID;
        """
        filtered = self._filter_mail(status=status, mail_message=mail_message, author=author, content=content, email_from=email_from)
        for mail in filtered:
            if mail.id == mail_id:
                break
        else:
            debug_info = '\n'.join(
                f'From: {mail.author_id} ({mail.email_from}) - ID {mail.id} (State: {mail.state})'
                for mail in self._new_mails
            )
            raise AssertionError(
                f'mail.mail not found for ID {mail_id} / message {mail_message} / status {status} / '
                f'author {author} ({email_from})\n{debug_info}'
            )
        return mail

    def _find_mail_mail_wpartners(self, recipients, status, recipients_cc=None, mail_message=None, author=None, content=None, email_from=None):
        """ Find a mail.mail record based on various parameters, notably a list
        of recipients (partners).

        :param recipients: a ``res.partner`` recordset Check all of them are in mail
          recipients to find the right mail.mail record;

        :return mail: a ``mail.mail`` record generated during the mock and matching
          given parameters and filters;
        """
        filtered = self._filter_mail(status=status, mail_message=mail_message, author=author, content=content, email_from=email_from)
        for mail in filtered:
            if all(p in mail.recipient_ids for p in recipients) and all(p in mail.recipient_cc_ids for p in recipients_cc or []):
                break
        else:
            debug_info = '\n'.join(
                f'From: {mail.author_id} ({mail.email_from}) - To: {sorted(mail.recipient_ids.ids)} (State: {mail.state})'
                for mail in self._new_mails
            )
            author_info = f'{author.name} ({author.id})' if isinstance(author, self.env['res.partner'].__class__) else author
            recipients_info = f'Missing: {[f"{r.name} ({r.id})" for r in recipients if r.id not in filtered.recipient_ids.ids]}'
            raise AssertionError(
                f'mail.mail not found for message {mail_message} / status {status} / recipients {sorted(recipients.ids)} / '
                f'author {author_info}, email_from ({email_from})\n{recipients_info}\n{debug_info}'
            )
        return mail

    def _find_mail_mail_wemail(self, email_to, status, mail_message=None, author=None, content=None, email_from=None):
        """ Find a mail.mail record based on various parameters, notably a list
        of email to (string emails).

        :param email_to: either matching mail.email_to value, either a mail sent
          to a single recipient whose email is email_to;

        :return mail: a ``mail.mail`` record generated during the mock and matching
          given parameters and filters;
        """
        filtered = self._filter_mail(status=status, mail_message=mail_message, author=author, content=content, email_from=email_from)
        for mail in filtered:
            if (mail.email_to == email_to and not mail.recipient_ids) or (not mail.email_to and mail.recipient_ids.email == email_to):
                break
        else:
            debug_info = '\n'.join(
                f'From: {mail.author_id} ({mail.email_from}) - To: {mail.email_to} / {sorted(mail.recipient_ids.mapped("email"))} (State: {mail.state})'
                for mail in self._new_mails
            )
            raise AssertionError(
                f'mail.mail not found for message {mail_message} / status {status} / email_to {email_to} / '
                f'author {author} ({email_from})\n-- MOCK DATA\n{debug_info}'
            )
        return mail

    def _find_mail_mail_wrecord(self, record, status=None, mail_message=None, author=None, content=None, email_from=None):
        """ Find a mail.mail record based on model / res_id of a record.

        :return mail: a ``mail.mail`` record generated during the mock;
        """
        filtered = self._filter_mail(status=status, mail_message=mail_message, author=author, content=content, email_from=email_from)
        for mail in filtered:
            if mail.model == record._name and mail.res_id == record.id:
                break
        else:
            debug_info = '\n'.join(
                f'From: {mail.author_id} ({mail.email_from}) - Model {mail.model} / ResId {mail.res_id} (State: {mail.state})'
                for mail in self._new_mails
            )
            raise AssertionError(
                f'mail.mail not found for message {mail_message} / status {status} / record {record._name}, {record.id} / author {author} ({email_from})\n{debug_info}'
            )
        return mail

    # ------------------------------------------------------------
    # GATEWAY ASSERTS
    # ------------------------------------------------------------

    def _assertMailMail(self, mail, recipients_list, status,
                        recipients_cc_list=None,
                        email_to_all=None, email_to_recipients=None, email_cc_recipients=None,
                        author=None, content=None,
                        fields_values=None, email_values=None):
        """ Assert mail.mail record values and maybe related emails. Allow
        asserting their content. Records to check are the one generated when
        using mock (mail.mail and outgoing emails).

        :param mail: a ``mail.mail`` record;
        :param recipients_list: an ``res.partner`` recordset or a list of
            emails (both are supported, see ``_find_mail_mail_wpartners`` and
            ``_find_mail_mail_wemail``);
        :param status: mail.mail state used to filter mails. If ``sent`` this method
          also check that emails have been sent trough gateway;
        :param recipients_cc_list: an ``res.partner`` recordset or a list of
            emails;
        :param email_to_all: list of email addresses used in email_to, checking
          all of them are in the same email. This is in addition to checking recipients
          individually.;
        :param email_to_recipients: used for assertSentEmail to find email based
          on 'email_to' when doing the match directly based on recipients_list
          being partners it nos easy (e.g. multi emails, ...);
        :param email_cc_recipients: used for assertSentEmail to find email based
          on 'email_to' when doing the match directly based on recipients_cc_list
          being partners it nos easy (e.g. multi emails, ...);
        :param author: see ``_find_mail_mail_wpartners``;
        :param content: if given, check it is contained within mail html body;
        :param fields_values: if given, should be a dictionary of field names /
          values allowing to check ``mail.mail`` additional values (subject,
          reply_to, ...);
        :param email_values: if given, should be a dictionary of keys / values
          allowing to check sent email additional values (if any).
          See ``assertSentEmail``;
        """
        self.assertTrue(bool(mail))
        if content:
            self.assertIn(content, mail.body_html)

        # specific check for message_id being in references: we don't care about
        # actual value, just that they are set and message_id present in references
        references_message_id_check = (email_values or {}).pop('references_message_id_check', False)
        if references_message_id_check:
            message_id = mail['message_id']
            self.assertTrue(message_id, 'Mail: expected value set for message_id')
            self.assertIn(message_id, mail.references, 'Mail: expected message_id to be part of references')
            email_values = dict({'message_id': message_id, 'references': mail.references}, **(email_values or {}))

        for fname, expected_fvalue in (fields_values or {}).items():
            with self.subTest(fname=fname, expected_fvalue=expected_fvalue):
                if fname == 'headers':
                    fvalue = literal_eval(mail[fname])
                    # specific use case for X-Msg-To-Add: it is a comma-separated list of
                    # email addresses, order is not important
                    if 'X-Msg-To-Add' in fvalue and 'X-Msg-To-Add' in expected_fvalue:
                        msg_to_add = fvalue['X-Msg-To-Add']
                        exp_msg_to_add = expected_fvalue['X-Msg-To-Add']
                        self.assertEqual(
                            sorted(email_split_and_format_normalize(msg_to_add)),
                            sorted(email_split_and_format_normalize(exp_msg_to_add))
                        )
                        fvalue = dict(fvalue)
                        fvalue.pop('X-Msg-To-Add')
                        expected_fvalue = dict(expected_fvalue)
                        expected_fvalue.pop('X-Msg-To-Add')
                        self.assertDictEqual(fvalue, expected_fvalue)
                    else:
                        self.assertDictEqual(fvalue, expected_fvalue)
                elif fname == 'attachments_info':
                    for attachment_info in expected_fvalue:
                        attachment = next((attach for attach in mail.attachment_ids if attach.name == attachment_info['name']), False)
                        self.assertTrue(
                            bool(attachment),
                            f'Attachment {attachment_info["name"]} not found in attachments',
                        )
                        if attachment_info.get('raw'):
                            self.assertEqual(attachment[1].raw.content, attachment_info['raw'])
                        if attachment_info.get('type'):
                            self.assertEqual(attachment[2], attachment_info['type'])
                    self.assertEqual(len(expected_fvalue), len(mail.attachment_ids))
                else:
                    self.assertEqual(
                        mail[fname], expected_fvalue,
                        'Mail: expected %s for %s, got %s' % (expected_fvalue, fname, mail[fname])
                    )
        if status == 'sent':
            if email_to_recipients:
                recipients = email_to_recipients  # already formatted
            else:
                recipients = [[r] for r in recipients_list]  # one partner -> list of a single email
            if email_cc_recipients:
                recipients_cc = email_cc_recipients
            else:
                recipients_cc = [[r] for r in recipients_cc_list or []]

            for recipient, is_cc in chain(zip(recipients, repeat(False)), zip(recipients_cc, repeat(True))):
                with self.subTest(recipient=recipient):
                    self.assertSentEmail(
                        email_values['email_from'] if email_values and email_values.get('email_from') else author,
                        recipient if not is_cc else [],
                        recipients_cc=recipient if is_cc else [],
                        **(email_values or {})
                    )
            if email_to_all:
                self.assertSentEmail(
                    email_values['email_from'] if email_values and email_values.get('email_from') else author,
                    email_to_all,
                    **(email_values or {}))

    def assertMailMail(self, recipients, status,
                       recipients_cc=None,
                       email_to_recipients=None, email_cc_recipients=None, email_to_all=None,
                       mail_message=None, author=None,
                       content=None, fields_values=None, email_values=None):
        """ Assert mail.mail records are created and maybe sent as emails. This
        method takes partners as source to find mails and check their content.
        See '_assertMailMail' for more details.

        :param recipients: a ``res.partner`` recordset. See
          ``_find_mail_mail_wpartners``;
        :param email_to_all: list of email addresses. See ``_find_mail_mail_wemail``;
        :param mail_message: used to find the related email;

        See '_assertMailMail' for more details about other parameters.
        """
        email_from = (fields_values or {}).get('email_from')
        if recipients or recipients_cc:
            found_mail = self._find_mail_mail_wpartners(recipients, status, recipients_cc=recipients_cc, mail_message=mail_message, author=author, content=content, email_from=email_from)
        else:
            mail_email_to = ','.join(email_to_all)
            found_mail = self._find_mail_mail_wemail(mail_email_to, status, mail_message=mail_message, author=author, content=content, email_from=email_from)

        self.assertTrue(bool(found_mail))
        self._assertMailMail(
            found_mail, recipients, status,
            recipients_cc_list=recipients_cc,
            email_to_recipients=email_to_recipients,
            email_cc_recipients=email_cc_recipients,
            author=author, content=content,
            email_to_all=email_to_all, fields_values=fields_values, email_values=email_values,
        )
        return found_mail

    def assertMailMailWEmails(self, emails, status,
                              email_to_recipients=None,
                              mail_message=None, author=None,
                              content=None, fields_values=None, email_values=None):
        """ Assert mail.mail records are created and maybe sent as emails. This
        method takes emails as source to find mails and check their content.
        See '_assertMailMail' for more details.

        :param emails: a list of emails. See ``_find_mail_mail_wemail``;
        :param mail_message: used to find the related email;

        See '_assertMailMail' for more details about other parameters.
        """
        found_mail = False
        for email_to in emails:
            found_mail = self._find_mail_mail_wemail(
                email_to, status, mail_message=mail_message,
                author=author,
                content=content,
                email_from=(fields_values or {}).get('email_from'),
            )
            self.assertTrue(bool(found_mail))
            self._assertMailMail(
                found_mail, [email_to], status,
                email_to_recipients=email_to_recipients,
                author=author, content=content,
                fields_values=fields_values, email_values=email_values,
            )
        return found_mail

    def assertMailMailWRecord(self, record, recipients, status,
                              email_to_recipients=None,
                              mail_message=None, author=None,
                              content=None, fields_values=None, email_values=None):
        """ Assert mail.mail records are created and maybe sent as emails.  This
        method takes a record as source to find mails and check their content
        using model / res_id. See '_assertMailMail' for more details.

        :param record: a record used to find emails sent related on it.
          See ``_find_mail_mail_wrecord``;
        :param mail_message: used to find the related email;

        See '_assertMailMail' for more details about other parameters.
        """
        found_mail = self._find_mail_mail_wrecord(
            record, status, mail_message=mail_message,
            author=author,
            content=content,
            email_from=(fields_values or {}).get('email_from')
        )
        self.assertTrue(bool(found_mail))
        self._assertMailMail(
            found_mail, recipients, status,
            email_to_recipients=email_to_recipients,
            author=author, content=content,
            fields_values=fields_values, email_values=email_values,
        )
        return found_mail

    def assertMailMailWId(self, mail_id, status,
                          email_to_recipients=None,
                          author=None,
                          content=None, fields_values=None, email_values=None):
        """ Assert mail.mail records are created and maybe sent as emails. Allow
        asserting their content. Records to check are the one generated when
        using mock (mail.mail and outgoing emails). This method takes partners
        as source of record fetch and assert.

        :param mail_id: a ``mail.mail`` DB ID. See ``_find_mail_mail_wid``;

        For other parameters, see ``_assertMailMail``.
        """
        found_mail = self._find_mail_mail_wid(mail_id)
        self.assertTrue(bool(found_mail))
        self._assertMailMail(
            found_mail, [],  # generally used when recipients are Falsy
            status,
            email_to_recipients=email_to_recipients,
            author=author, content=content,
            fields_values=fields_values, email_values=email_values,
        )
        return found_mail

    def assertMessageFields(self, message, fields_values):
        """ Just a quick helper to check a mail.message content by giving directly
        a dict for fields. Allows to hide a lot of assertEqual under a simple
        call with a dictionary of expected values. """
        for fname, fvalue in fields_values.items():
            with self.subTest(fname=fname, fvalue=str(fvalue)):
                # email_{cc, to} are lists, hence order is not important
                if fname in {'incoming_email_cc', 'incoming_email_to'}:
                    self.assertEqual(
                        sorted(tools.mail.email_split_and_format_normalize(message[fname])),
                        sorted(tools.mail.email_split_and_format_normalize(fvalue)),
                        f'Message: expected {fvalue} for {fname}, got {message[fname]}',
                    )
                # tracking values themselves, a shortcut
                elif fname == 'tracking_values':
                    self.assertTracking(message, fvalue, strict=True)
                # beware when checking body + tracking -> body appended to posted body
                elif fname == 'body' and 'tracking_values' in fields_values:
                    # TDE check: probably try to concatenate both ?
                    self.assertIn(fvalue, message.body)
                # body content: not strict equal, just check given content is inside it
                elif fname == 'body_content':
                    self.assertIn(fvalue, message['body'])
                else:
                    self.assertEqual(
                        message[fname], fvalue,
                        f'Message: expected {fvalue} for {fname}, got {message[fname]}',
                    )

    def assertNoMail(self, recipients, email_to=None, mail_message=None, author=None):
        """ Check no mail.mail and email was generated during gateway mock. """
        try:
            if recipients:
                self._find_mail_mail_wpartners(recipients, None, mail_message=mail_message, author=author)
            elif email_to is not None:
                self._find_mail_mail_wemail(email_to, None, mail_message=mail_message, author=author)
        except AssertionError:
            pass
        else:
            raise AssertionError('mail.mail exists for message %s / recipients %s / emails %s but should not exist' % (mail_message, recipients.ids, email_to or '/'))
        finally:
            self.assertNotSentEmail(recipients=list(recipients) + email_split_and_format_normalize(email_to or ''), message_id=mail_message and mail_message.message_id)

    def assertNotSentEmail(self, recipients=None, message_id=None):
        """Check no email was generated during gateway mock.

        :param recipients:
            List of partner for which we will check that no email have been sent
            Or list of email address
            If empty, we will check that no email at all have been sent
        :param message_id:
            message-id associated with the email. Allows to identify emails originating
            from the a specific message in odoo.
        """
        mails = self._mails
        if message_id:
            mails = [mail for mail in self._mails if mail['message_id'] == message_id]
        if recipients:
            all_emails = [
                email_to.email_formatted if isinstance(email_to, self.env['res.partner'].__class__)
                else email_to
                for email_to in recipients
            ]

            mails = [
                mail
                for mail in mails
                if any(email in all_emails for email in mail['email_to'])
            ]

        self.assertEqual(len(mails), 0)

    def assertSentEmail(self, author, recipients, recipients_cc=None, **values):
        """ Tool method to ease the check of sent emails (going through the
        outgoing mail gateway, not actual <mail.mail> records).

        :param author: email author, either a string (email), either a partner
          record;
        :param recipients: list of recipients, each being either a string (email),
          either a partner record;
        :param values: dictionary of additional values to check email content;
        """
        direct_check = ['body_alternative', 'email_from', 'message_id', 'references', 'reply_to', 'subject']
        content_check = ['body_alternative_content', 'body_content', 'references_content']
        email_list_check = ['email_bcc', 'email_cc', 'email_to']
        other_check = ['attachments', 'attachments_info', 'body', 'headers']

        expected = {}
        for fname in direct_check + content_check + email_list_check + other_check:
            if fname in values:
                expected[fname] = values[fname]
        unknown = set(values.keys()) - set(direct_check + content_check + email_list_check + other_check)
        if unknown:
            raise NotImplementedError('Unsupported %s' % ', '.join(unknown))

        if isinstance(author, self.env['res.partner'].__class__):
            expected['email_from'] = formataddr((author.name, email_normalize(author.email, strict=False) or author.email))
        else:
            expected['email_from'] = author

        if 'email_to' in values:
            email_to_list = values['email_to']
        else:
            email_to_list = []
            for email_to in recipients:
                if isinstance(email_to, self.env['res.partner'].__class__):
                    email_to_list.append(formataddr((email_to.name, email_normalize(email_to.email, strict=False) or email_to.email)))
                else:
                    email_to_list.append(email_to)
        expected['email_to'] = email_to_list

        # fetch mail
        attachments = [attachment['name']
                       for attachment in values.get('attachments_info', [])
                       if 'name' in attachment]

        sent_mail = self._find_sent_email(
            expected['email_from'],
            expected['email_to'],
            subject=values.get('subject'),
            body=values.get('body'),
            attachment_names=attachments or None
        )
        debug_info = ''
        if not sent_mail:
            debug_info = '\n-'.join('From: %s-To: %s' % (mail['email_from'], mail['email_to']) for mail in self._mails)
        self.assertTrue(
            bool(sent_mail),
            'Expected mail from %s to %s not found in %s\n' % (expected['email_from'], expected['email_to'], debug_info)
        )

        # assert values
        for val in direct_check:
            if val in expected:
                self.assertEqual(expected[val], sent_mail[val], 'Value for %s: expected %s, received %s' % (val, expected[val], sent_mail[val]))
        if 'attachments' in expected:
            self.assertEqual(
                sorted(expected['attachments']), sorted(sent_mail['attachments']),
                'Value for %s: expected %s, received %s' % ('attachments', expected['attachments'], sent_mail['attachments'])
            )
        if 'attachments_info' in expected:
            attachments = sent_mail['attachments']
            for attachment_info in expected['attachments_info']:
                attachment = next((attach for attach in attachments if attach[0] == attachment_info['name']), False)
                self.assertTrue(
                    bool(attachment),
                    f'Attachment {attachment_info["name"]} not found in attachments',
                )
                if attachment_info.get('raw'):
                    self.assertEqual(attachment[1], attachment_info['raw'])
                if attachment_info.get('type'):
                    self.assertEqual(attachment[2], attachment_info['type'])
            self.assertEqual(len(expected['attachments_info']), len(attachments))
        if 'body' in expected:
            self.assertHtmlEqual(expected['body'], sent_mail['body'], 'Value for %s: expected %s, received %s' % ('body', expected['body'], sent_mail['body']))

        # beware to avoid list ordering differences (but Falsy values -> compare directly)
        for val in email_list_check:
            if expected.get(val):
                self.assertEqual(sorted(expected[val]), sorted(sent_mail[val]),
                                 'Value for %s: expected %s, received %s' % (val, expected[val], sent_mail[val]))
            elif val in expected:
                self.assertEqual(expected[val], sent_mail[val],
                                 'Value for %s: expected %s, received %s' % (val, expected[val], sent_mail[val]))

        # (partial) content check
        for val in content_check:
            if val == 'references_content' and val in expected:
                if not expected['references_content']:
                    self.assertFalse(sent_mail['references'])
                else:
                    for reference in expected['references_content']:
                        self.assertIn(reference, sent_mail['references'])
            else:
                if val in expected:
                    self.assertIn(
                        expected[val], sent_mail[val[:-8]],
                        'Value for %s: %s does not contain %s' % (val, sent_mail[val[:-8]], expected[val])
                    )

        if 'headers' in expected:
            # specific use case for X-Msg-To-Add: it is a comma-separated list of
            # email addresses, order is not important
            if 'X-Msg-To-Add' in sent_mail['headers'] and 'X-Msg-To-Add' in expected['headers']:
                msg_to_add = sent_mail['headers']['X-Msg-To-Add']
                exp_msg_to_add = expected['headers']['X-Msg-To-Add']
                self.assertEqual(
                    sorted(email_split_and_format_normalize(msg_to_add)),
                    sorted(email_split_and_format_normalize(exp_msg_to_add))
                )
            for key, value in expected['headers'].items():
                if key == 'X-Msg-To-Add':
                    continue
                self.assertTrue(key in sent_mail['headers'], f'Missing key {key}')
                found = sent_mail['headers'][key]
                self.assertEqual(found, value,
                                 f'Header value for {key} invalid, found {found} instead of {value}')
        return sent_mail

    # ------------------------------------------------------------
    # PUSH ASSERTS
    # ------------------------------------------------------------

    def assertNoPushNotification(self):
        """ Asserts no push notification """
        self.push_to_end_point_mocked.assert_not_called()
        self.assertEqual(self.env['mail.push'].search_count([]), 0)

    def assertPushNotification(self, mail_push_count=0,
                               endpoint=None, keys=None,
                               title=None, title_content=None, body=None, body_content=None,
                               options=None):
        """ Asserts a single push notification (not really batch enabled currently) """
        self.push_to_end_point_mocked.assert_called_once()
        self.assertEqual(self.env['mail.push'].search_count([]), mail_push_count)
        if endpoint:
            self.assertEqual(self.push_to_end_point_mocked.call_args.kwargs['device']['endpoint'], endpoint)
        if keys:
            private, public = keys
            self.assertIn(private, self.push_to_end_point_mocked.call_args.kwargs)
            self.assertIn(public, self.push_to_end_point_mocked.call_args.kwargs)
        payload_value = json.loads(self.push_to_end_point_mocked.call_args.kwargs['payload'])
        if title_content:
            self.assertIn(title_content, payload_value['title'])
        elif title:
            self.assertEqual(title, payload_value['title'])
        if body_content:
            self.assertIn(body_content, payload_value['options']['body'])
        elif body:
            self.assertEqual(body, payload_value['options']['body'])
        if options:
            payload_options = payload_value['options']
            for key, val in options.items():
                with self.subTest(key=key):
                    self.assertEqual(payload_options[key], val)

    # ------------------------------------------------------------
    # OTHER ASSERTS
    # ------------------------------------------------------------

    def assertTracking(self, message, data, strict=False):
        """ Check generated tracking linked to a given message.

        :param data: list of tracking values, a tuple containing
            field_name: technical name of field (str). If properties: tuple().
            field_type: type of field (boolean, many2one, ...)
            old_value: value before change
            new_value: value after change. If monetary: tuple (new_value, currency);
        """
        # retrieve information from body, standard html-based tracking
        body_html = message.sudo().body
        tracking_values_html = []
        # previous without div / beginning string
        # track_re = re.compile(r'(?:^|<br>)(?P<pre>.*?)<b>(?P<post>.*?)</b><i>(?P<key>.*?)</i>')
        track_re = re.compile(
            r'(?:<em>(?P<company>[^>]+)</em>)?(?P<pre>[^<>]+?) → '
            r'<b>(?P<post>.*?)</b> <i>\((?P<key>.*?)\)</i>'
        )
        for match in track_re.finditer(body_html):
            _company, pre, post, key = match.group('company'), match.group('pre'), match.group('post'), match.group('key')
            tracking_values_html.append((key, pre, post))
        tracking_info_html = '\n'.join(
            f'{t[0]}: {t[1]} -> {t[2]}'
            for t in tracking_values_html
        )
        if strict:
            self.assertEqual(len(tracking_values_html), len(data),
                             f'Tracking: invalid number of tracking\n{tracking_info_html}')

        # retrieve information from mail.tracking.value model, if module is installed
        if self.is_mail_track_installed:
            tracking_values_records = message.sudo().tracking_value_ids
            tracking_info = '\n'.join(
                f'{t.field_id.name} ({t.field_id.ttype}: char: {t.old_value_char} -> {t.new_value_char} / '
                f'int: {t.old_value_integer}->{t.new_value_integer} '
                f'dt: {t.old_value_datetime}->{t.new_value_datetime} '
                f'fl: {t.old_value_float}->{t.new_value_float} '
                f'({t.field_info})'
                for t in tracking_values_records
            )
            if strict:
                exp_fnames = sorted([i[0] or '' for i in data])
                fnames = sorted([t.field_id.name or '' for t in tracking_values_records])
                info = f'Field names: expected {exp_fnames}, received {fnames}'
                self.assertEqual(len(tracking_values_records), len(data),
                                 f'Tracking: invalid number of tracking: {info}\n{tracking_info}')
        else:
            tracking_values_records = []

        for tracking_values_info in data:
            if len(tracking_values_info) == 5:
                field_name, value_type, old_value, new_value, additional_info = tracking_values_info
            else:
                field_name, value_type, old_value, new_value = tracking_values_info
                additional_info = {}
            # retrieve optional field info, used notably for dummy tracking or properties
            field_info = additional_info.setdefault('field_info', {})
            if additional_info.get('company') and not field_info.get('company_id'):
                field_info['company_id'] = additional_info['company'].id
            if additional_info.get('currency') and not field_info.get('currency_id'):
                field_info['currency_id'] = additional_info['currency'].id
            # for property fields, value_type is a tuple for the embed property value
            field_string = additional_info.get('html_string')
            if value_type == 'properties':
                prop_field_string = additional_info['prop_field_string']
                prop_type = additional_info['prop_type']
                if field_string is None:
                    field_string = prop_field_string
            else:
                prop_field_string, prop_type = False, False
                if field_string is None:
                    field_string = field_info['desc'] if 'desc' in field_info else self.env[message.model].fields_get([field_name], attributes={'string'})[field_name]['string']

            tracking = next(
                (t for t in tracking_values_html if t[0] == field_string),
                [],
            )
            self.assertTrue(tracking, f'Tracking: not found for field {field_name} (string: {field_string})\n{tracking_info_html}')
            self.assertTrackingValueInBody(
                tracking, prop_type or value_type,
                old_value, new_value,
                additional_info=additional_info,
                message_context=message.env.context,
            )

            if not self.is_mail_track_installed:
                continue
            # for property fields, value_type is a tuple for the embed property value
            if value_type == 'properties':
                tracking = tracking_values_records.filtered(lambda track: track.field_id.name == field_name and prop_field_string == (track.field_info or {}).get('desc'))
                self.assertEqual(
                    len(tracking), 1,
                    f'Tracking: not found for {field_name}: sub-field {prop_field_string}\n{tracking_info}')
            else:
                if field_name:
                    tracking = tracking_values_records.filtered(lambda track: track.field_id.name == field_name)
                else:
                    if field_info:
                        tracking = tracking_values_records.filtered(lambda track: not track.field_id and track.field_info and track.field_info['name'] == field_info['name'])
                    else:
                        tracking = tracking_values_records.filtered(lambda track: not track.field_id and not track.field_info)
                self.assertEqual(len(tracking), 1, f'Tracking: not found for {field_name}({field_info or {}})\n{tracking_info}')
                if tracking.field_id and value_type != tracking.field_id.ttype:
                    _logger.warning(
                        'Invalid type given when checking on tracking for \'%s\', received %s, expected %s',
                        tracking.field_id.name, value_type, tracking.field_id.ttype,
                    )
                if tracking.field_info:
                    missing_keys = tracking.field_info.keys() - (field_info or {}).keys()
                    if missing_keys:
                        _logger.warning(
                            'Missing "field_info" check on tracking for \'%s\', now mandatory: add %s',
                            tracking.field_id.name or tracking.field_info.get('name', 'Unnamed'), missing_keys,
                        )

            self.assertTrackingValue(
                tracking, prop_field_string or field_name, prop_type or value_type,
                old_value, new_value,
                additional_info=additional_info,
            )

    def assertTrackingValue(self, tracking, field_name, value_type, old_value, new_value, additional_info=None):
        suffix_mapping = {
            'boolean': 'integer',
            'char': 'char',
            'date': 'datetime',
            'datetime': 'datetime',
            'integer': 'integer',
            'float': 'float',
            'many2many': 'char',
            'one2many': 'char',
            'selection': 'char',
            'tags': 'char',
            'text': 'text',
        }
        msg_base = f'Tracking: {field_name} ({(additional_info or {}).get('field_info', {})})({value_type}): '
        if value_type in suffix_mapping:
            old_value_fname = f'old_value_{suffix_mapping[value_type]}'
            new_value_fname = f'new_value_{suffix_mapping[value_type]}'
            self.assertEqual(tracking[old_value_fname], old_value,
                             msg_base + f'expected `{old_value}`, received `{tracking[old_value_fname]}`)')
            self.assertEqual(tracking[new_value_fname], new_value,
                             msg_base + f'expected `{new_value}`, received `{tracking[new_value_fname]}`)')
        elif value_type == 'many2one':
            self.assertEqual(tracking.old_value_integer, (old_value and old_value.id) or False)
            self.assertEqual(tracking.new_value_integer, (new_value and new_value.id) or False)
            self.assertEqual(tracking.old_value_char, (old_value and old_value.display_name) or '')
            self.assertEqual(tracking.new_value_char, (new_value and new_value.display_name) or '')
        elif value_type == 'monetary':
            currency = (additional_info or {}).get('currency')
            self.assertEqual(tracking.field_info['currency_id'], currency.id if currency else False)
            self.assertEqual(tracking.old_value_float, old_value)
            self.assertEqual(tracking.new_value_float, new_value)
        else:
            self.assertEqual(1, 0, f'Tracking: unsupported tracking test on {value_type}')

        if (additional_info or {}).get('field_info'):
            tracking_field_info = tracking.field_info or {}
            for key, val in additional_info['field_info'].items():
                self.assertIn(key, tracking_field_info, f'Expected {key} not found in {tracking_field_info} of {tracking}')
                self.assertEqual(tracking_field_info[key], val)

    def assertTrackingValueInBody(self, tracking, value_type, old_value, new_value, additional_info=None, message_context=None):
        self.assertIsNotNone(
            self.env.lang,
            "Can't check tracking value without a lang configured in the context"
            "\n\nSeveral field types are localised for tracking, tracking"
            " assertions need to know the original locale to format correctly"
            " before checking",
        )
        input_old_value, input_new_value = tracking[1], tracking[2]
        msg_base = f'Tracking: {tracking[0]} ({value_type})'
        TrackingMixin = self.env['mail.track.mixin']
        # useful when message is sent in a different language
        if message_context:
            TrackingMixin = TrackingMixin.with_context(message_context)
        if value_type == 'many2one':
            old_value = (old_value and old_value.display_name) or 'None'
            new_value = (new_value and new_value.display_name) or 'None'
        elif value_type == 'boolean':
            old_value = 'Yes' if old_value else 'No'
            new_value = 'Yes' if new_value else 'No'
        elif value_type == 'char':  # hackish because stored value != html value, to fix if necessary
            old_value = (old_value or 'None').replace("<", "&lt;").replace(">", "&gt;")
            new_value = (new_value or 'None').replace("<", "&lt;").replace(">", "&gt;")
        elif value_type in ('many2many', 'one2many', 'selection', 'tags', 'text'):  # tags is for properties
            old_value = old_value or 'None'
            new_value = new_value or 'None'
        elif value_type == 'date':
            # dates are tracked as datetimes at midnight: format their date, not their local time
            old_value, new_value = (value.date() if isinstance(value, datetime) else value for value in (old_value, new_value))
            old_value = TrackingMixin._format_tracking_date(old_value) if old_value else 'None'
            new_value = TrackingMixin._format_tracking_date(new_value) if new_value is not False else 'None'
        elif value_type == 'datetime':
            old_value = TrackingMixin._format_tracking_datetime(old_value) if old_value else 'None'
            new_value = TrackingMixin._format_tracking_datetime(new_value) if new_value is not False else 'None'
        elif value_type == 'float':
            old_value = formatLang(TrackingMixin.env, old_value or 0)
            new_value = formatLang(TrackingMixin.env, new_value or 0)
        elif value_type == 'integer':
            old_value = formatLang(TrackingMixin.env, old_value, rounding_unit='units') if old_value is not False else '0'
            new_value = formatLang(TrackingMixin.env, new_value, rounding_unit='units') if new_value is not False else '0'
        elif value_type == 'monetary':
            currency = (additional_info or {}).get('currency')
            if not currency:
                old_value = formatLang(TrackingMixin.env, old_value or 0)
                new_value = formatLang(TrackingMixin.env, new_value or 0)
            else:
                old_value = format_amount(TrackingMixin.env, float(old_value or 0.0), currency, trailing_zeroes=True)
                new_value = format_amount(TrackingMixin.env, float(new_value or 0.0), currency, trailing_zeroes=True)
            # TDE to check: &nbsp; versus \xa0
            old_value = old_value.replace('\xa0', ' ')
            new_value = new_value.replace('\xa0', ' ')
            input_old_value = input_old_value.replace('&nbsp;', ' ')
            input_new_value = input_new_value.replace('&nbsp;', ' ')
        self.assertEqual(input_old_value, old_value, f'{msg_base}: wrong old, expected {old_value}, received {tracking[1]}')
        self.assertEqual(input_new_value, new_value, f'{msg_base}: wrong new, expected {new_value}, received {tracking[2]}')


class MailCase(common.TransactionCase, MockEmail, BusCase):
    """Tools, helpers and asserts for mail-related tests, including mail
    gateway mock and helpers (see ``MockEmail``).

    Useful reminders:

        - Notif type:  ('inbox', 'Inbox'), ('email', 'Email')
        - Notif status: ('ready', 'Ready to Send'), ('sent', 'Sent'),
                      ('bounce', 'Bounced'), ('exception', 'Exception'),
                      ('canceled', 'Canceled')
        - Notif failure type: ("SMTP", "Connection failed (outgoing mail server problem)"),
                            ("RECIPIENT", "Invalid email address"),
                            ("BOUNCE", "Email address rejected by destination"),
                            ("UNKNOWN", "Unknown error")
    """
    _test_context = {
        'mail_create_nolog': True,
        'mail_create_nosubscribe': True,
        'mail_notrack': True,
        'no_reset_password': True,
    }

    def setUp(self):
        super().setUp()
        # purpose is to avoid nondeterministic tests, notably because tracking is
        # accumulated and sent at flush -> we want to test only the result of a
        # given test, not setup + test
        self.flush_tracking()

    def _mock_smtplib_connection(self):
        """ Just trying to go through mail stack without using mail gateway mock """
        smtp = self.mock_smtplib_connection()
        smtp.__enter__()
        self.addCleanup(lambda: smtp.__exit__(None, None, None))

    @classmethod
    def _reset_mail_context(cls, record):
        return record.with_context(
            mail_create_nolog=False,
            mail_create_nosubscribe=False,
            mail_notrack=False,
        )

    def flush_tracking(self):
        """ Force the creation of tracking values. """
        self.env.flush_all()
        self.cr.flush()

    # ------------------------------------------------------------
    # MAIL MOCKS
    # ------------------------------------------------------------

    @contextmanager
    def mock_bus(self):
        bus_bus_create_origin = BusBus.create
        self._init_mock_bus()

        def _bus_bus_create(model, *args, **kwargs):
            res = bus_bus_create_origin(model, *args, **kwargs)
            self._new_bus_notifs += res.sudo()
            return res

        with patch.object(BusBus, 'create', autospec=True, wraps=BusBus, side_effect=_bus_bus_create) as _bus_bus_create_mock:
            yield
            self.env.cr.precommit.run()  # trigger the creation of bus.bus records

    def _init_mock_bus(self):
        self._new_bus_notifs = self.env['bus.bus'].sudo()

    @contextmanager
    def mock_mail_app(self):
        message_create_origin = MailMessage.create
        notification_create_origin = MailNotification.create
        self._init_mock_mail()

        def _mail_message_create(model, *args, **kwargs):
            res = message_create_origin(model, *args, **kwargs)
            self._new_msgs += res.sudo()
            return res

        def _mail_notification_create(model, *args, **kwargs):
            res = notification_create_origin(model, *args, **kwargs)
            self._new_notifs += res.sudo()
            return res

        with patch.object(MailMessage, 'create', autospec=True, wraps=MailMessage, side_effect=_mail_message_create) as mail_message_create_mock, \
                patch.object(MailNotification, 'create', autospec=True, wraps=MailNotification, side_effect=_mail_notification_create) as _mail_notification_create_mock:
            self._mock_mail_message_create = mail_message_create_mock
            yield

    def _init_mock_mail(self):
        self._new_msgs = self.env['mail.message'].sudo()
        self._new_notifs = self.env['mail.notification'].sudo()

    # ------------------------------------------------------------
    # MAIL TOOLS
    # ------------------------------------------------------------

    @classmethod
    def _add_messages(cls, record, body_content, count=1, author=None, **kwargs):
        """ Helper: add #count messages in record history """
        author = author if author else cls.env.user.partner_id
        if 'email_from' not in kwargs:
            kwargs['email_from'] = author.email_formatted
        subtype_id = kwargs.get('subtype_id', cls.env.ref('mail.mt_comment').id)

        values = {
            'model': record._name,
            'res_id': record.id,
            'author_id': author.id,
            'subtype_id': subtype_id,
        }
        values.update(kwargs)

        create_vals = [dict(
            values, body='%s/%02d' % (body_content, counter))
            for counter in range(count)]

        return cls.env['mail.message'].sudo().create(create_vals)

    @classmethod
    def _create_portal_user(cls):
        cls.user_portal = mail_new_test_user(
            cls.env, login='portal_test', groups='base.group_portal',
            name='Chell Gladys', notification_type='email')
        cls.partner_portal = cls.user_portal.partner_id
        return cls.user_portal

    @classmethod
    def _create_records_for_batch(cls, model, count, additional_values=None, prefix=''):
        additional_values = additional_values or {}
        records = cls.env[model]
        partners = cls.env['res.partner']
        country_id = cls.env.ref('base.be').id

        base_values = [
            {'name': f'{prefix}Test_{idx}',
             **additional_values,
            } for idx in range(count)
        ]

        partner_fnames = cls.env[model]._mail_get_partner_fields(introspect_fields=True)
        if partner_fname := partner_fnames[0] if partner_fnames else False:
            partners = cls.env['res.partner'].with_context(**cls._test_context).create([{
                'name': f'Partner_{idx}',
                'email': f'{prefix}test_partner_{idx}@example.com',
                'country_id': country_id,
                'phone': '047500%02d%02d' % (idx, idx)
            } for idx in range(count)])
            for values, partner in zip(base_values, partners):
                values[partner_fname] = partner.id

        records = cls.env[model].with_context(**cls._test_context).create(base_values)

        cls.records = cls._reset_mail_context(records)
        cls.partners = partners
        return cls.records, cls.partners

    @classmethod
    def _create_template(cls, model, template_values=None):
        create_values = {
            'name': 'TestTemplate',
            'subject': 'About {{ object.name }}',
            'body_html': '<p>Hello <t t-out="object.name"/></p>',
            'model_id': cls.env['ir.model']._get(model).id,
        }
        if template_values:
            create_values.update(template_values)
        cls.email_template = cls.env['mail.template'].create(create_values)
        return cls.email_template

    @staticmethod
    def _generate_attachments_data(count, res_model, res_id, attach_values=None, prefix=None):
        # attachment visibility depends on what they are attached to
        attach_values = attach_values or {}
        prefix = prefix or ''
        return [{
            'raw': b'AttContent_%02d' % x,
            'name': f'{prefix}AttFileName_{x:02d}.txt',
            'mimetype': 'text/plain',
            'res_model': res_model,
            'res_id': res_id,
            **attach_values,
        } for x in range(count)]

    def _generate_notify_recipients(self, partners, record=None):
        """ Tool method to generate recipients data according to structure used
        in notification methods. Purpose is to allow testing of internals of
        some notification methods, notably testing links or group-based notification
        details.

        See notably ``MailThread._notify_get_recipients()``.
        """
        return [
            {'id': partner.id,
             'active': partner.active,
             'email_normalized': partner.email_normalized,
             'is_cc': False,
             'is_follower': partner in record.message_partner_ids if record else False,
             'groups': partner.user_ids.group_ids.ids,
             'lang': partner.lang,
             'name': partner.name,
             'notif': partner.user_ids.notification_type or 'email',
             'share': partner.partner_share,
             'type': 'user' if partner.main_user_id and partner.main_user_id._is_internal() else 'customer',
             'uid': partner.main_user_id.id,
             'uids': partner.user_ids.sorted(lambda user: (user.share, user.id)).ids,
             'ushare': all(user.share for user in partner.user_ids) if partner.user_ids else False,
            } for partner in partners
        ]

    def _get_mail_composer_web_context(self, records, add_web=True, **values):
        """ Helper to generate composer context. Will make tests a bit less
        verbose.

        :param bool add_web: add web context, generally making noise especially in
          mass mail mode (active_id/ids both present in context)
        """
        base_context = {
            'default_model': records._name,
            'default_res_ids': records.ids,
        }
        if len(records) == 1:
            base_context['default_composition_mode'] = 'comment'
        else:
            base_context['default_composition_mode'] = 'mass_mail'
        if add_web:
            base_context['active_model'] = records._name
            base_context['active_id'] = records[0].id
            base_context['active_ids'] = records.ids
        if values:
            base_context.update(**values)
        return base_context

    def _message_post_and_get_unfollow_urls(self, record, partner_ids):
        """ Post a message on the record for the partners and extract the unfollow URLs. """
        with self.mock_mail_gateway():
            user_admin = self.env.ref('base.user_admin')
            _message = record.with_user(user_admin).with_context(
                email_notification_force_header=True,
                email_notification_force_footer=True
            ).message_post(
                body='test message',
                partner_ids=partner_ids.ids,
                subtype_id=self.env.ref('mail.mt_comment').id,
            )
        self.assertEqual(len(self._mails), len(partner_ids))
        mail_by_email = {
            email_normalize(email_to, strict=False): mail
            for mail in self._mails for email_to in mail['email_to']
        }

        # Extract unfollow URL for each partner from the body of the emails
        results = []
        for partner in partner_ids:
            mail_body = mail_by_email[partner.email_normalized]['body']
            unfollow_urls = [
                link_url
                for _, link_url, _, _ in re.findall(tools.mail.HTML_TAG_URL_REGEX, mail_body)
                if '/mail/unfollow' in link_url
            ]
            self.assertLessEqual(len(unfollow_urls), 1)
            results.append(unfollow_urls[0] if unfollow_urls else False)
        self.assertEqual(len(results), len(partner_ids))
        return results

    def _setup_out_of_office(self, users, ooo_from=None, ooo_to=None):
        now = self.env.cr.now()
        users.sudo().write({
            'out_of_office_message': Markup("<p>Le numéro que vous avez composé n'est plus attribué.</p>"),
            'out_of_office_from': ooo_from or now - timedelta(days=1),
            'out_of_office_to': ooo_to or now + timedelta(days=10),
        })

    def _url_update_query_parameters(self, url, **kwargs):
        parsed_url = urlparse(url)
        return parsed_url._replace(query=urlencode(dict(parse_qsl(parsed_url.query), **kwargs))).geturl()

    # ------------------------------------------------------------
    # MAIL ASSERTS WRAPPERS
    # ------------------------------------------------------------

    @contextmanager
    def assertSinglePostNotifications(self, recipients_info, message_info=None, mail_unlink_sent=False):
        """ Shortcut to assertMsgNotifications when having a single message to check. """
        r_info = dict(message_info if message_info else {})
        r_info.setdefault('content', '')
        r_info['notif'] = recipients_info
        with self.assertPostNotifications([r_info], mail_unlink_sent=mail_unlink_sent):
            yield

    @contextmanager
    def assertPostNotifications(self, recipients_info, mail_unlink_sent=False):
        """ Check content of notifications. """
        try:
            with self.mock_mail_gateway(mail_unlink_sent=mail_unlink_sent), self.mock_bus(), self.mock_mail_app():
                yield
        finally:
            done_msgs, done_notifs = self.assertMailNotifications(self._new_msgs, recipients_info)
            self.assertEqual(self._new_msgs, done_msgs, 'Mail: invalid message creation (%s) / expected (%s)' % (len(self._new_msgs), len(done_msgs)))
            self.assertEqual(self._new_notifs, done_notifs, 'Mail: invalid notification creation (%s) / expected (%s)' % (len(self._new_notifs), len(done_notifs)))

    @contextmanager
    def assertMsgWithoutNotifications(self, mail_unlink_sent=False):
        try:
            with self.mock_mail_gateway(mail_unlink_sent=mail_unlink_sent), self.mock_bus(), self.mock_mail_app():
                yield
        finally:
            self.assertTrue(self._new_msgs)
            self.assertFalse(bool(self._new_notifs))
            self.assertFalse(bool(self._new_mails))
            self.assertFalse(bool(self._mails))

    @contextmanager
    def assertNoNotifications(self):
        try:
            with self.mock_mail_gateway(mail_unlink_sent=False), self.mock_bus(), self.mock_mail_app():
                yield
        finally:
            self.assertFalse(bool(self._new_msgs))
            self.assertFalse(bool(self._new_notifs))

    # ------------------------------------------------------------
    # MAIL MODELS ASSERTS
    # ------------------------------------------------------------

    def assertMailNotifications(self, messages, recipients_info, bus_notif_count=1):
        """Check bus notifications content.

        Mandatory and basic check is about channels being notified. Content check is optional.

        **GENERATED INPUT**

        :param <mail.message> messages: generated messages to check, coming notably from the
            ``self._new_msgs`` filled during the mock.

        **EXPECTED**

        :param recipients_info: list of data dicts. Each dict describes a message and its expected
            notifications, with the following keys:

            Message values:

            * ``content`` -- message content that should be present in the message's ``body`` field
            * ``message_type`` -- ``message_type`` value (default: ``'comment'``)
            * ``subtype`` -- XML id of the message subtype (default: ``'mail.mt_comment'``)

            Notifications values:

            * ``email_values`` -- values to check in outgoing emails, check ``assertMailMail`` and
                ``assertSentEmail``
            * ``mail_mail_values`` -- values to check in the generated ``mail.mail``, check
                ``assertMailMail``
            * ``message_values`` -- values to check in the found ``mail.message``, check
                ``assertMessageFields``
            * ``notif`` -- list of notified recipients. Each entry is a dict with:

              * ``check_send`` -- whether outgoing stuff has to be checked
              * ``email_to`` -- email if sent without partner
              * ``email_to_recipients`` -- propagated to ``assertMailMail``
              * ``failure_type`` -- ``failure_type`` on ``mail.notification``
              * ``is_read`` -- whether ``read_date`` is set on ``mail.notification``
              * ``partner`` -- ``res.partner`` record (may be empty)
              * ``status`` -- ``notification_status`` on ``mail.notification``
              * ``type`` -- ``notification_type`` on ``mail.notification``

        **PARAMETERS**

        :param mail_unlink_sent: mock parameter, tells if mails are unlinked and therefore whether
            we are able to check outgoing emails.
        """
        partners = self.env['res.partner'].sudo().concat(p['partner'] for i in recipients_info for p in i['notif'] if p.get('partner'))
        email_addrs = [email for i in recipients_info for p in i['notif'] for email in p.get('email_to', []) if not p.get('partner')]
        base_domain = ['|', ('res_partner_id', 'in', partners.ids), ('mail_email_address', 'in', email_addrs)]
        if messages is not None:
            base_domain += [('mail_message_id', 'in', messages.ids)]
        notifications = self.env['mail.notification'].sudo().search(base_domain)
        debug_info = '\n-'.join(
            f'Notif: partner {notif.res_partner_id.id} ({notif.res_partner_id.name}) / type {notif.notification_type}'
            for notif in notifications
        )

        done_msgs = self.env['mail.message'].sudo()
        done_notifs = self.env['mail.notification'].sudo()

        for message_info in recipients_info:
            # sanity check
            extra_keys = set(message_info.keys()) - {
                'content',
                'email_to_recipients',
                'email_values',
                'mail_mail_values',
                'message_type',
                'message_values',
                'notif',
                'subtype',
            }
            if extra_keys:
                raise ValueError(f'Unsupported values: {extra_keys}')

            mbody, mtype = message_info.get('content', ''), message_info.get('message_type', 'comment')
            message_values = message_info.get('message_values', {})
            msubtype = message_info.get('message_values', {}).get('subtype_id', self.env.ref(message_info.get('subtype', 'mail.mt_comment')))

            # find message
            if messages:
                message = messages.filtered(lambda message: (
                    mbody in message.body and message.message_type == mtype and
                    msubtype == message.subtype_id
                ))
                debug_info = '\n'.join(
                    f'Msg: message_type {message.message_type}, subtype {message.subtype_id.name}, content {message.body}'
                    for message in messages
                )
            else:
                message = self.env['mail.message'].sudo().search([
                    ('body', 'ilike', mbody),
                    ('message_type', '=', mtype),
                    ('subtype_id', '=', msubtype.id)
                ], limit=1, order='id DESC')
                debug_info = ''
            self.assertTrue(message, 'Mail: not found message (content: %s, message_type: %s, subtype: %s\n%s)' % (mbody, mtype, msubtype and msubtype.name, debug_info))

            # check message values
            if message_values:
                self.assertMessageFields(message, message_values)

            # check notifications and prepare assert data
            email_groups = {}
            status_groups = {
                'exception': {'email_lst': [], 'partners': []},
                'outgoing': {'email_lst': [], 'partners': []},
            }
            self.assertEqual(len(message.notification_ids), len(message_info['notif']))
            for recipient in message_info['notif']:
                # sanity check
                extra_keys = set(recipient.keys()) - {
                    'check_send',
                    'email_to',
                    'email_to_recipients',
                    'is_read',
                    'failure_reason',
                    'failure_type',
                    'group',
                    'partner',
                    'status',
                    'type',
                }
                if extra_keys:
                    raise ValueError(f'Unsupported recipient values: {extra_keys}')

                partner = recipient.get('partner', self.env['res.partner'])
                email_to_lst, email_cc_lst = recipient.get('email_to', []), recipient.get('email_cc', [])
                ntype, ngroup, nstatus = recipient['type'], recipient.get('group'), recipient.get('status', 'sent')
                nis_read = recipient.get('is_read', recipient['type'] != 'inbox')
                ncheck_send = recipient.get('check_send', True)

                if not ngroup:
                    ngroup = 'user'
                    if (partner and not partner.user_ids) or (not partner and email_to_lst):
                        ngroup = 'customer'
                    elif partner and partner.partner_share:
                        ngroup = 'portal'
                if ngroup not in email_groups:
                    email_groups[ngroup] = {
                        'email_cc_lst': [],
                        'email_to_lst': [],
                        'email_to_recipients': [],
                        'partners': self.env['res.partner'].sudo(),
                    }

                # find notification
                notif = notifications.filtered(
                    lambda n: n.mail_message_id == message
                    and ((partner and n.res_partner_id == partner) or (not n.res_partner_id and n.mail_email_address in email_to_lst))
                    and n.notification_type == ntype
                )
                self.assertEqual(len(notif), 1,
                                 f'Mail: not found notification for {partner or email_to_lst} (type: {ntype}, message: {message.id})\n{debug_info}')
                self.assertEqual(notif.author_id, notif.mail_message_id.author_id)
                self.assertEqual(bool(notif.read_date), nis_read)
                if 'failure_reason' in recipient:
                    self.assertEqual(notif.failure_reason, recipient['failure_reason'])
                if 'failure_type' in recipient:
                    self.assertEqual(notif.failure_type, recipient['failure_type'])
                self.assertEqual(notif.notification_status, nstatus)

                # prepare further asserts
                if ntype == 'email':
                    if nstatus in ('sent', 'ready', 'exception') and ncheck_send:
                        email_groups[ngroup]['partners'] += partner
                        if 'email_to_recipients' in recipient:
                            email_groups[ngroup]['email_to_recipients'] += recipient['email_to_recipients']
                        if email_cc_lst:
                            email_groups[ngroup]['email_cc_lst'] += email_cc_lst
                        if email_to_lst:
                            email_groups[ngroup]['email_to_lst'] += email_to_lst
                    # when force_send is False notably, notifications are ready and emails outgoing
                    if nstatus in ('ready', 'exception'):
                        state = 'outgoing' if nstatus == 'ready' else 'exception'
                        if partner:
                            status_groups[state]['partners'].append(partner)
                        if email_cc_lst:
                            status_groups[state]['email_lst'] += email_cc_lst
                        if email_to_lst:
                            status_groups[state]['email_lst'] += email_to_lst
                    # canceled: currently nothing checked - sent: already managed
                    elif nstatus in ('sent', 'canceled'):
                        pass
                    else:
                        raise NotImplementedError()

                done_notifs |= notif
            done_msgs |= message

            # check bus notifications that should be sent (hint: message author, multiple notifications)
            bus_notifications = message.notification_ids._filtered_for_web_client().filtered(lambda n: n.notification_status == 'exception')
            if bus_notifications:
                expected = [
                    BusResult(
                        message.author_id.user_ids,
                        "mail.record/insert",
                        Store().add(message, "_store_notification_fields"),
                    ),
                ] * bus_notif_count
                self._assertBusNotifications(expected)

            # check emails that should be sent (hint: mail.mail per group, email par recipient)
            email_values = {
                'body_content': mbody,
                'email_from': message.email_from,
                'references_content': [message.message_id],
            }
            if message_info.get('email_values'):
                email_values.update(message_info['email_values'])
            for group in email_groups.values():
                partners = group['partners']
                email_cc_lst = group['email_cc_lst']
                email_to_lst = group['email_to_lst']

                # compute expected mail status
                mail_status = 'sent'
                if partners and all(p in status_groups['exception']['partners'] for p in partners):
                    mail_status = 'exception'
                if email_to_lst and all(p in status_groups['exception']['email_lst'] for p in email_to_lst):
                    mail_status = 'exception'
                if partners and all(p in status_groups['outgoing']['partners'] for p in partners):
                    mail_status = 'outgoing'
                if email_to_lst and all(p in status_groups['outgoing']['email_lst'] for p in email_to_lst):
                    mail_status = 'outgoing'
                if not self.mail_unlink_sent and (partners or email_to_lst):
                    self.assertMailMail(
                        # We rely on message to determine whether recipients are in Cc or not
                        # as notifications doesn't have that information.
                        partners.filtered(lambda p: p not in message.partner_cc_ids),
                        mail_status,
                        recipients_cc=partners.filtered(lambda p: p in message.partner_cc_ids),
                        author=message_info.get('mail_mail_values', {}).get('author_id', message.author_id),
                        content=mbody,
                        email_to_all=email_to_lst,
                        email_to_recipients=group['email_to_recipients'] or None,
                        email_values=email_values,
                        fields_values=message_info.get('mail_mail_values'),
                        mail_message=message,
                    )
                else:
                    for partner in partners:
                        self.assertSentEmail(
                            message.author_id if message.author_id else message.email_from,
                            partner,
                            **email_values
                        )
                    if email_to_lst:
                        self.assertSentEmail(
                            message.author_id if message.author_id else message.email_from,
                            email_to_lst,
                            **email_values,
                        )

            if not any(p for recipients in email_groups.values() for p in recipients):
                self.assertNoMail(self.env['res.partner'], email_to=email_addrs, mail_message=message, author=message.author_id)

        return done_msgs, done_notifs

    def assertNotified(self, message, recipients_info, is_complete=False):
        """Lightweight check for notifications (``mail.notification``).

        All recipient info should define either a partner or an email.

        :param recipients_info: list of notified recipients. Each entry is a dict with the
            following keys:

            * ``partner`` -- ``res.partner`` record (may be empty or unset)
            * ``email`` -- single normalized email address as a string (may be empty or unset)
            * ``type`` -- ``notification_type`` to check
            * ``is_read`` -- whether ``read_date`` is set
        """
        notifications = self._new_notifs.filtered(lambda notif: notif in message.notification_ids)
        if is_complete:
            self.assertEqual(len(notifications), len(recipients_info))
        for rinfo in recipients_info:
            recipient_notif = next(
                (notif
                 for notif in notifications
                 if (
                     ('partner' not in rinfo or notif.res_partner_id == rinfo['partner'])
                     and ('email' not in rinfo or notif.mail_email_address == rinfo['email'])
                 )
                ), self.env['mail.notification']
            )
            # ensure we can only ever match a notification once
            # in case multiple would match the same recipient
            notifications -= recipient_notif
            self.assertTrue(recipient_notif)
            self.assertEqual(bool(recipient_notif.read_date), rinfo['is_read'])
            self.assertEqual(recipient_notif.notification_type, rinfo['type'])


@tagged('MailCommon')
class MailCommon(MailCase):
    """ Almost-void class definition setting the savepoint case + mock of mail.
    Used mainly for class inheritance in other applications and test modules. """

    @classmethod
    def setUpClass(cls):
        super(MailCommon, cls).setUpClass()
        # ensure admin configuration
        cls.user_admin = cls.env.ref('base.user_admin')
        cls.partner_admin = cls.env.ref('base.partner_admin')
        cls.company_admin = cls.user_admin.company_id
        cls.company_admin.write({
            'country_id': cls.env.ref("base.be").id,
            'email': 'your.company@example.com',  # ensure email for various fallbacks
            'name': 'YourTestCompany',  # force for reply_to computation
            'state_id': False,  # demo data sets a US state, inconsistent with country
        })
        with patch.object(ResUsers, '_notify_security_setting_update', side_effect=lambda *args, **kwargs: None):
            cls.user_admin.write({
                'country_id': cls.env.ref('base.be').id,
                'email': 'test.admin@test.example.com',
                "name": "Mitchell Admin",
                'notification_type': 'inbox',
                'phone': '0455135790',
            })
        # have root available at hand, just in case
        cls.user_root = cls.env.ref('base.user_root')
        cls.partner_root = cls.user_root.partner_id
        # have public available at hand just in case
        cls.user_public = cls.env.ref("base.public_user")

        # setup MC environment
        cls._activate_multi_company()

        # give default values for all email aliases and domain
        cls._init_mail_gateway()
        cls._init_mail_servers()

        # by default avoid rendering restriction complexity
        cls.env['ir.config_parameter'].set_bool('mail.restrict.template.rendering', False)

        # test standard employee
        cls.user_employee = mail_new_test_user(
            cls.env,
            company_id=cls.company_admin.id,
            country_id=cls.env.ref('base.be').id,
            groups='base.group_user,base.group_partner_manager',
            login='employee',
            name='Ernest Employee',
            notification_type='inbox',
            signature='--\nErnest'
        )
        cls.partner_employee = cls.user_employee.partner_id
        cls.guest = cls.env['mail.guest'].create({'name': 'Guest Mario'})
        cls.subtitles = []
        cls.default_arch_db_layout = """
<body>
    <t t-set="show_header" t-value="email_notification_force_header or (
        email_notification_allow_header and has_button_access)"/>
    <t t-set="show_footer" t-value="email_notification_force_footer or (
        email_notification_allow_footer and show_header and author_user and author_user._is_internal())"/>
    <p>English Layout for <t t-out="model_description"/></p>
    <img t-att-src="'/logo.png?company=%s' % (company.id or 0)" t-att-alt="'%s' % company.name"/>
    <div t-if="show_header">HEADER
        <a t-if="has_button_access" t-att-href="button_access['url']">
            <t t-out="button_access['title']"/>
        </a>
        <t t-if="actions" t-foreach="actions" t-as="action">
            <a t-att-href="action['url']">
                <t t-out="action['title']"/>
            </a>
        </t>
        <t t-if="subtitles">
            <t t-foreach="subtitles" t-as="subtitle">
                <b t-if="subtitles_highlight_index == subtitle_index" t-out="subtitle"/>
                <span t-else="" t-out="subtitle"/>
            </t>
        </t>
    </div>
    <t t-out="message.body"/>
    <ul t-if="tracking_values">
        <li t-foreach="tracking_values" t-as="tracking">
            <t t-out="tracking[0]"/>: <t t-out="tracking[1]"/> -&gt; <t t-out="tracking[2]"/>
        </li>
    </ul>
    <div t-if="signature" t-out="signature"/>
    <div t-if="show_footer">
        <p>Sent by <t t-out="company.name"/></p>
        <span t-if="show_unfollow" id="mail_unfollow">
            | <a href="/mail/unfollow" style="text-decoration:none; color:#555555;">Unfollow</a>
        </span>
    </div>
</body>"""

    @classmethod
    def _activate_multi_company(cls):
        """ Create another company, add it to admin and create an user that
        belongs to that new company. It allows to test flows with users from
        different companies. """
        cls._mc_enabled = True

        # new companies
        cls.company_2 = cls.env.ref('base.test_company_template')
        # TODO add check for potential double use of test_company_template
        cls.env.user.company_ids |= cls.company_2

        cls.company_2.write({
            'country_id': cls.env.ref('base.ca').id,
            'currency_id': cls.env.ref('base.CAD').id,
            'email': 'company_2@test.example.com',
            'name': 'Company 2',
        })
        cls.company_3 = cls.env.ref('base.test_company')

        cls.company_3.write({
            'country_id': cls.env.ref('base.be').id,
            'email': 'company_3@test.example.com',
            'name': 'Company 3',
        })
        cls.user_admin.write({
            'company_ids': [
                (4, cls.company_2.id),
                (4, cls.company_3.id),
            ],
        })

        # employee specific to second company
        cls.user_employee_c2 = mail_new_test_user(
            cls.env, login='employee_c2',
            groups='base.group_user,base.group_partner_manager',
            company_id=cls.company_2.id,
            company_ids=[(4, cls.company_2.id)],
            email='enguerrand@example.com',
            name='Enguerrand Employee C2',
            notification_type='inbox',
            signature='--\nEnguerrand'
        )
        cls.user_employee_c3 = mail_new_test_user(
            cls.env, login='employee_c3',
            company_id=cls.company_3.id,
            company_ids=[(4, cls.company_3.id)],
            email='freudenbergerg@example.com',
            groups='base.group_user,base.group_partner_manager',
            name='Freudenbergerg Employee C3',
            notification_type='inbox'
        )
        cls.partner_employee_c2 = cls.user_employee_c2.partner_id
        cls.partner_employee_c3 = cls.user_employee_c3.partner_id

        # test erp manager employee
        cls.user_erp_manager = mail_new_test_user(
            cls.env,
            company_id=cls.company_2.id,
            company_ids=[(6, 0, (cls.company_admin + cls.company_2).ids)],
            email='etchenne@example.com',
            groups='base.group_user,base.group_erp_manager,mail.group_mail_template_editor,base.group_partner_manager',
            login='erp_manager',
            name='Etchenne Tchagada',
            notification_type='inbox',
            signature='--\nEtchenne',
        )

    @classmethod
    def _activate_multi_lang(cls, lang_code='es_ES', layout_arch_db=None, test_record=False, test_template=False):
        """Summary of ``es_ES`` matching done here (a bit hardcoded to ease tests).

        * layout

          * ``'English Layout for'`` -> ``Spanish Layout para``

        * model

          * ``description``:

            * English: ``Lang Chatter Model`` (depends on ``test_record._name``)
            * translated: ``Spanish Model Description``

        * module

          * ``_('View %s')`` -> ``SpanishView %s``

        * template

          * ``body``:

            * English: ``<p>EnglishBody for <t t-out="object.name"/></p>``
              (depends on ``test_template.body``)
            * translated: ``<p>SpanishBody for <t t-out="object.name" /></p>``

          * ``subject``:

            * English: ``EnglishSubject for {{ object.name }}``
              (depends on ``test_template.subject``)
            * translated: ``SpanishSubject for {{ object.name }}``
        """
        # activate translations
        cls.env['res.lang']._activate_lang(lang_code)
        with mute_logger("odoo.addons.base.models.ir_module", "odoo.tools.translate"):
            cls.env.ref('base.module_base')._update_translations([lang_code])
            cls.env.ref('base.module_mail')._update_translations([lang_code])
            cls.env.ref('base.module_test_mail')._update_translations([lang_code])
            code_translations.get_python_translations('mail', lang_code)
            code_translations.get_python_translations('test_mail', lang_code)

        # Make sure Spanish translations have not been altered
        if test_record:
            cls.env['ir.model']._get(test_record._name).with_context(lang=lang_code).name = 'Spanish Model Description'

        # Translate some code strings used in mailing
        code_translations.python_translations[('mail', 'es_ES')] = {
            **code_translations.python_translations[('mail', 'es_ES')],
            'View %s': 'SpanishView %s',
            'Subtitle %(model)s': 'Subtitular %(model)s',
            'Subtitle2 %(model)s': 'Subtitular2 %(model)s',
        }
        cls.subtitles = [
            _test_lt("Subtitle %(model)s", model="test_model"),
            _test_lt("Subtitle2 %(model)s", model="test_model2")]
        cls.addClassCleanup(code_translations.python_translations.clear)

        # Prepare some translated value for template if given
        if test_template:
            test_template.with_context(lang=lang_code).subject = 'SpanishSubject for {{ object.name }}'
            test_template.with_context(lang=lang_code).body_html = '<p>SpanishBody for <t t-out="object.name" /></p>'

        # create a custom layout for email notification
        if not layout_arch_db:
            layout_arch_db = cls.default_arch_db_layout
        view = cls.env['ir.ui.view'].create({
            'arch_db': layout_arch_db,
            'key': 'test_layout',
            'name': 'test_layout',
            'type': 'qweb',
        })
        cls.env['ir.model.data'].create({
            'model': 'ir.ui.view',
            'module': 'mail',
            'name': 'test_layout',
            'res_id': view.id
        })
        view.update_field_translations('arch_db', {
            lang_code: {
                'English Layout for': 'Spanish Layout para'
            }
        })

    def _filter_channels_fields(self, /, *channels_data):
        """ Remove store channel data dependant on other modules if they are not not installed.
        Not written in a modular way to avoid complex override for a simple test tool.
        """
        ai_livechat_installed = self.env['ir.module.module']._get('ai_livechat').state == 'installed'
        for data in channels_data:
            if "ai.agent" not in self.env or data.get("channel_type") == "livechat" and not ai_livechat_installed:
                data.pop("ai_agent_id", None)
                data.pop("ai_session_ids", None)
                data.pop("livechat_channel_has_agents", None)
        return list(channels_data)

    def _filter_messages_fields(self, /, *messages_data):
        """ Remove store message data dependant on other modules if they are not not installed.
        Not written in a modular way to avoid complex override for a simple test tool.
        """
        if "rating.rating" not in self.env:
            for data in messages_data:
                data.pop("rating_id", None)
        return list(messages_data)

    def _filter_partners_fields(self, /, *partners_data):
        """ Remove store partner data dependant on other modules if they are not not installed.
        Not written in a modular way to avoid complex override for a simple test tool.
        """
        if "ai.agent" not in self.env:
            for data in partners_data:
                data.pop("agent_ids", None)
        return list(partners_data)

    def _filter_users_fields(self, /, *users_data):
        """ Remove store user data dependant on other modules if they are not not installed.
        Not written in a modular way to avoid complex override for a simple test tool.
        """
        if "hr.employee" not in self.env:
            for data in users_data:
                data.pop("all_employee_ids", None)
                data.pop("employee_ids", None)
        if "has_active_call" not in self.env["res.users"]._fields:
            for data in users_data:
                data.pop("has_active_call", None)
                data.pop("should_display_in_call_im_status", None)
        if "calendar.event" not in self.env:
            for data in users_data:
                data.pop("is_in_meeting", None)
        return list(users_data)

    def _filter_threads_fields(self, /, *threads_data):
        """ Remove store thread data dependant on other modules if they are not not installed.
        Not written in a modular way to avoid complex override for a simple test tool.
        """
        for data in threads_data:
            if (
                "rating.mixin" not in self.env.registry
                or data["model"] not in self.env.registry
                or not issubclass(
                    self.env.registry[data["model"]], self.env.registry["rating.mixin"]
                )
            ):
                data.pop("rating_id", None)
                data.pop("rating_avg", None)
                data.pop("rating_count", None)
        return list(threads_data)

    def _filter_attachments_fields(self, /, *attachments_data):
        """ Remove store attachment data dependant on other modules if they are not not installed.
        Not written in a modular way to avoid complex override for a simple test tool.
        """
        for data in attachments_data:
            if 'ai.agent' not in self.env:
                data.pop("access_token", None)
                data.pop("description", None)
                data.pop("image_src", None)
                data.pop("image_height", None)
                data.pop("image_width", None)
                data.pop("original_id", None)
                data.pop("public", None)
                data.pop("res_id", None)
            if "documents.document" not in self.env:
                data.pop("linked_document_ids", None)
        return list(attachments_data)

    @classmethod
    def _setup_push_devices_for_partners(cls, partners, endpoint=None):
        """ Generate keys and devices """
        endpoint = endpoint or "https://test.odoo.com/webpush/user"
        cls.vapid_public_key = cls.env['mail.push.device'].get_web_push_vapid_public_key()
        return cls.env['mail.push.device'].sudo().create([
            {
                'endpoint': f'{endpoint}/{partner.name}',
                'expiration_time': None,
                'keys': json.dumps({
                    'p256dh': 'BGbhnoP_91U7oR59BaaSx0JnDv2oEooYnJRV2AbY5TBeKGCRCf0HcIJ9bOKchUCDH4cHYWo9SYDz3U-8vSxPL_A',
                    'auth': 'DJFdtAgZwrT6yYkUMgUqow'
                }),
                'partner_id': partner.id,
            } for partner in partners
        ])


class ImStatusCronCase:
    """Runs the im_status cron like ir.cron does, to check the flags users get as time passes."""

    def setUp(self):
        super().setUp()
        self.im_status_cron = self.env.ref("mail.ir_cron_send_im_status_changes")
        self.env["ir.cron.trigger"].sudo().search([("cron_id", "=", self.im_status_cron.id)]).unlink()

    def _run_cron(self, since, until):
        """Run the cron at ``until`` as if its previous run was at ``since``."""
        self.env["ir.config_parameter"].sudo().set_str("mail.im_status_changes_until", "")
        with self.mock_datetime_and_now(until):
            self.env["res.users"].with_context(lastcall=since)._cron_send_im_status_changes()

    def _run_im_status_cron(self, now, lastcall=None):
        """Run the im_status cron at ``now``, its previous run being at ``lastcall`` (default:
        ``now``). Return the flags it sent, as ``(minute, record, values)``."""
        last_id = self.env["bus.bus"].sudo().search([], order="id desc", limit=1).id
        with self.mock_datetime_and_now(now):
            self.env["res.users"].with_context(
                lastcall=lastcall or now
            )._cron_send_im_status_changes()
            self.env.cr.precommit.run()
        self._im_status_lastcall = now
        changes = []
        for notification in self.env["bus.bus"].sudo().search([("id", ">", last_id)]):
            message = json.loads(notification.message)
            if message["type"] != "mail.record/insert":
                continue
            payload = pop_store_version(message["payload"])
            for model, values_list in payload.items():
                for values in values_list:
                    record = self.env[model].browse(values.pop("id"))
                    changes.append((now.replace(second=0), record, values))
        return changes

    def _let_time_pass(self, until, records, field):
        """Run the im_status cron each time it asked to, from its last run until ``until``.
        Return the values of ``field`` sent for ``records``, as ``(minute, value)``."""
        changes = []
        while trigger := (
            self.env["ir.cron.trigger"]
            .sudo()
            .search(
                [
                    ("cron_id", "=", self.im_status_cron.id),
                    ("call_at", ">", self._im_status_lastcall),
                    ("call_at", "<=", until),
                ],
                order="call_at",
                limit=1,
            )
        ):
            changes += self._run_im_status_cron(trigger.call_at, self._im_status_lastcall)
        return [
            (minute, values[field])
            for minute, record, values in changes
            if record._name == records._name and record in records and field in values
        ]

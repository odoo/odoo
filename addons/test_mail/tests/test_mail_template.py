# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
import datetime

from freezegun import freeze_time
from markupsafe import Markup
from unittest.mock import patch

from odoo.addons.mail.tests.common import MailCommon
from odoo.addons.test_mail.tests.common import TestRecipients
from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import tagged, users, warmup
from odoo.tools import mute_logger, safe_eval


class TestMailTemplateCommon(MailCommon, TestRecipients):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.test_record = cls.env['mail.test.lang'].with_context(cls._test_context).create({
            'email_from': 'ignasse@example.com',
            'name': 'Test',
        })

        cls._attachments = [{
            'name': 'first.txt',
            'raw': b'My first attachment',
            'res_model': 'res.partner',
            'res_id': cls.user_admin.partner_id.id
        }, {
            'name': 'second.txt',
            'raw': b'My second attachment',
            'res_model': 'res.partner',
            'res_id': cls.user_admin.partner_id.id
        }]

        cls.email_1 = 'test1@example.com'
        cls.email_2 = 'test2@example.com'
        cls.email_3 = cls.partner_1.email

        # create a complete test template
        cls.test_template = cls._create_template('mail.test.lang', {
            'attachment_ids': [(0, 0, cls._attachments[0]), (0, 0, cls._attachments[1])],
            'body_html': '<p>EnglishBody for <t t-out="object.name"/></p>',
            'lang': '{{ object.customer_id.lang or object.lang }}',
            'email_to': '%s, %s' % (cls.email_1, cls.email_2),
            'email_cc': '%s' % cls.email_3,
            'partner_to': '%s,%s' % (cls.partner_2.id, cls.user_admin.partner_id.id),
            'subject': 'EnglishSubject for {{ object.name }}',
            'use_default_to': False,
        })

        # activate translations
        cls._activate_multi_lang(
            layout_arch_db='<body><t t-out="message.body"/> English Layout for <t t-out="model_description"/></body>',
            test_record=cls.test_record, test_template=cls.test_template
        )

        # admin should receive emails
        cls.user_admin.write({'notification_type': 'email'})
        # Force the attachments of the template to be in the natural order.
        cls.test_template.invalidate_recordset(['attachment_ids'])

        # dynamic reports
        cls.test_report = cls.env['ir.actions.report'].create([
            {
                'name': 'Test Report 3 with variable data on Mail Test Ticket',
                'model': 'mail.test.ticket.mc',
                'print_report_name': "'TestReport3 for %s' % object.name",
                'report_type': 'qweb-pdf',
                'report_name': 'test_mail.mail_test_ticket_test_variable_template',
            },
        ])


@tagged('mail_template')
@tagged('at_install', '-post_install')  # LEGACY at_install
class TestMailTemplate(TestMailTemplateCommon):

    @mute_logger('odoo.addons.mail.models.mail_template')
    def test_send_mail_email_custom_values(self):
        template = self.test_template.with_user(self.user_employee)

        for fname in ('partner_ids', 'recipient_ids'):
            for commands, expected in (
                ([Command.create({'name': 'New Partner'})], self.env['res.partner']),
                ([Command.link(self.partner_1.id)], self.partner_1),
                ([Command.set(self.partner_1.ids)], self.partner_1),
            ):
                with self.subTest(fname=fname, commands=commands):
                    mail_id = template.send_mail(self.test_record.id, email_values={fname: commands})
                    self.assertEqual(self.env['mail.mail'].browse(mail_id)[fname], expected)
                    self.assertFalse(self.env['res.partner'].search([('name', '=', 'New Partner')]))

        admin_record = self.env['mail.test.access'].create({'access': 'admin', 'name': 'Admin Record'})
        internal_record = self.env['mail.test.access'].create({'access': 'internal', 'name': 'Internal Record'})
        private_attachment = self.env['ir.attachment'].with_user(self.user_admin).create({
            'name': 'private.txt',
            'res_model': 'mail.test.access',
            'res_id': admin_record.id,
        })
        with self.subTest(default='attachment_ids'), self.assertRaises(AccessError):
            self.env['ir.default'].with_user(self.user_employee).set(
                'mail.message', 'attachment_ids', private_attachment.ids, user_id=True)
        public_attachment = self.env['ir.attachment'].with_user(self.user_employee).create({'name': 'public.txt'})
        for attachment_ids, expected in (
            (private_attachment, []),
            (private_attachment.ids, []),
            ([Command.link(private_attachment.id)], []),
            ([Command.set(private_attachment.ids)], []),
            ([Command.update(private_attachment.id, {'name': 'new.txt'})], []),
            ((private_attachment | public_attachment).ids, ['public.txt']),
            ([Command.create({'name': 'new.txt', 'raw': b'content', 'mimetype': 'text/plain', 'description': 'New'})], ['new.txt']),
            ([Command.create({'name': 'new.txt', 'datas': base64.b64encode(b'content'), 'mimetype': 'text/plain'})], ['new.txt']),
            ([Command.clear(), Command.link(public_attachment.id)], ['public.txt']),
            ([Command.link(public_attachment.id), Command.clear()], []),
            ([Command.link(public_attachment.id), Command.set((private_attachment | public_attachment).ids)], ['public.txt']),
        ):
            with self.subTest(attachment_ids=attachment_ids):
                mail_id = template.send_mail(self.test_record.id, email_values={'attachment_ids': attachment_ids})
                self.assertEqual(self.env['mail.mail'].browse(mail_id).attachment_ids.mapped('name'), expected)
                self.assertEqual(private_attachment.name, 'private.txt')

        with self.subTest(fname='unrestricted_attachment_ids'):
            mail_id = template.send_mail(self.test_record.id, email_values={'unrestricted_attachment_ids': private_attachment.ids})
            self.assertNotIn(private_attachment, self.env['mail.mail'].browse(mail_id).attachment_ids)

        with self.subTest(attachment_ids='document', record=admin_record.name), self.assertRaises(AccessError):
            template.send_mail(self.test_record.id, email_values={'attachment_ids': [
                Command.create({'name': 'new.txt', 'res_model': admin_record._name, 'res_id': admin_record.id}),
            ]})

        with self.subTest(attachment_ids='document', record=internal_record.name):
            mail = self.env['mail.mail'].browse(template.send_mail(self.test_record.id, email_values={'attachment_ids': [
                Command.create({'name': 'new.txt', 'res_model': internal_record._name, 'res_id': internal_record.id, 'store_fname': 'other.txt'}),
            ]}))
            attachment = mail.attachment_ids.filtered(lambda attachment: attachment.name == 'new.txt')
            self.assertEqual((attachment.res_model, attachment.res_id), (internal_record._name, internal_record.id))
            self.assertNotEqual(attachment.store_fname, 'other.txt')

        with self.subTest(fname='mail_message_id'):
            message = admin_record.message_post(body='My message', message_type='comment')
            mail = self.env['mail.mail'].browse(template.send_mail(self.test_record.id, email_values={
                'mail_message_id': message.id,
                'model': admin_record._name,
                'res_id': admin_record.id,
                'body_html': '<p>Updated</p>',
            }))
            self.assertNotEqual(mail.mail_message_id, message)
            self.assertNotEqual((mail.model, mail.res_id), (admin_record._name, admin_record.id))

            mail = self.env['mail.mail'].browse(template.send_mail(self.test_record.id, email_values={
                'model': internal_record._name,
                'res_id': internal_record.id,
            }))
            self.assertEqual((mail.model, mail.res_id), (internal_record._name, internal_record.id))

            own_message = internal_record.with_user(self.user_employee).message_post(
                body='My message', message_type='comment', attachments=[('old.txt', b'old')])
            mail = self.env['mail.mail'].browse(template.send_mail(self.test_record.id, email_values={
                'mail_message_id': own_message.id,
                'attachment_ids': [Command.create({'name': 'new.txt'})],
            }))
            self.assertEqual(mail.mail_message_id, own_message)
            self.assertEqual(sorted(own_message.attachment_ids.mapped('name')), ['new.txt', 'old.txt'])
            self.env.invalidate_all()
            self.assertEqual(message.body, Markup('<p>My message</p>'))

    def test_template_add_context_action(self):
        self.test_template.create_action()

        # check template act_window has been updated
        self.assertTrue(bool(self.test_template.ref_ir_act_window))

        # check those records
        action = self.test_template.ref_ir_act_window
        self.assertEqual(action.name, 'Send Mail (%s)' % self.test_template.name)
        self.assertEqual(action.binding_model_id.model, 'mail.test.lang')

    def test_template_fields(self):
        """ Test computed fields """
        # has_dynamic_reports: based on ir.actions.report
        test_template_lang = self.test_template.with_user(self.user_employee)
        self.assertFalse(test_template_lang.has_dynamic_reports)
        test_template_ticket_mc = self.env['mail.template'].with_user(self.user_employee).create({
            'model_id': self.env['ir.model']._get_id('mail.test.ticket.mc'),
        })
        self.assertTrue(test_template_ticket_mc.has_dynamic_reports)
        # has_mail_server: based on ir.mail_server available
        self.assertTrue(test_template_lang.has_mail_server)
        self.assertTrue(test_template_ticket_mc.has_mail_server)

    @mute_logger('odoo.addons.mail.models.mail_mail')
    @users('employee')
    def test_template_schedule_email(self):
        """ Test scheduling email sending from template. """
        now = datetime.datetime(2024, 4, 29, 10, 49, 59)
        test_template = self.test_template.with_env(self.env)

        # schedule the mail in 3 days -> patch safe_eval.datetime access
        safe_eval_orig = safe_eval.safe_eval

        def _safe_eval_hacked(*args, **kwargs):
            """ safe_eval wraps 'datetime' and freeze_time does not mock it;
            simplest solution found so far is to directly hack safe_eval just
            for this test """
            if args[0] == "datetime.datetime.now() + datetime.timedelta(days=3)":
                return now + datetime.timedelta(days=3)
            return safe_eval_orig(*args, **kwargs)

        # patch datetime and safe_eval.datetime, as otherwise using standard 'now'
        # might lead to errors due to test running right before minute switch it
        # sometimes ends at minute+1 and assert fails - see runbot-54946
        with patch.object(safe_eval, "safe_eval", autospec=True, side_effect=_safe_eval_hacked):
            test_template.scheduled_date = '{{datetime.datetime.now() + datetime.timedelta(days=3)}}'
            with freeze_time(now):
                mail_id = test_template.send_mail(self.test_record.id)
            mail = self.env['mail.mail'].sudo().browse(mail_id)
        self.assertEqual(
            mail.scheduled_date.replace(second=0, microsecond=0),
            (now + datetime.timedelta(days=3)).replace(second=0, microsecond=0),
        )
        self.assertEqual(mail.state, 'outgoing')

        # check a wrong format
        test_template.scheduled_date = '{{"test " * 5}}'
        with freeze_time(now):
            mail_id = test_template.send_mail(self.test_record.id)
        mail = self.env['mail.mail'].sudo().browse(mail_id)
        self.assertFalse(mail.scheduled_date)
        self.assertEqual(mail.state, 'outgoing')

    @mute_logger('odoo.addons.mail.models.mail_mail')
    def test_template_send_mail_body(self):
        """ Test that the body and body_html is set correctly in 'mail.mail'
        when sending an email from mail.template """
        mail_id = self.test_template.send_mail(self.test_record.id)
        mail = self.env['mail.mail'].sudo().browse(mail_id)
        body_result = '<p>EnglishBody for %s</p>' % self.test_record.name

        self.assertEqual(mail.body_html, body_result)
        self.assertEqual(mail.body, body_result)

    @mute_logger('odoo.addons.mail.models.mail_mail')
    def test_template_send_mail_body_empty_record(self):
        """ Test that the body and body_html is set correctly in 'mail.mail'
        when sending an email from mail.template """
        mail_id = self.test_template.send_mail(False)
        mail = self.env['mail.mail'].sudo().browse(mail_id)
        body_result = '<p>EnglishBody for </p>'

        self.assertEqual(mail.body_html, body_result)
        self.assertEqual(mail.body, body_result)


@tagged('mail_template', 'multi_lang', 'mail_performance', 'post_install', '-at_install')
class TestMailTemplateLanguages(TestMailTemplateCommon):

    @classmethod
    def setUpClass(cls):
        """ Create lang-based records and templates, to test batch and performances
        with language involved. """
        super().setUpClass()

        # use test notification layout
        cls.test_template.write({
            'email_layout_xmlid': 'mail.test_layout',
        })

        # double record, one in each lang
        cls.test_records = cls.test_record + cls.env['mail.test.lang'].create({
            'email_from': 'ignasse.es@example.com',
            'lang': 'es_ES',
            'name': 'Test Record 2',
        })

        # pure batch, 100 records
        cls.test_records_batch, test_partners = cls._create_records_for_batch(
            'mail.test.lang', 100,
        )
        test_partners[:50].lang = 'es_ES'

        # have a template with dynamic templates to check impact
        cls.test_template_wreports = cls.test_template.copy({
            'email_layout_xmlid': 'mail.test_layout',
        })
        cls.test_reports = cls.env['ir.actions.report'].create([
            {
                'name': f'Test Report on {cls.test_record._name}',
                'model': cls.test_record._name,
                'print_report_name': "f'TestReport for {object.name}'",
                'report_type': 'qweb-pdf',
                'report_name': 'test_mail.mail_test_ticket_test_template',
            }, {
                'name': f'Test Report 2 on {cls.test_record._name}',
                'model': cls.test_record._name,
                'print_report_name': "f'TestReport2 for {object.name}'",
                'report_type': 'qweb-pdf',
                'report_name': 'test_mail.mail_test_ticket_test_template_2',
            }
        ])
        cls.test_template_wreports.report_template_ids = cls.test_reports

        cls.env.flush_all()

    def setUp(self):
        super().setUp()
        # warm up group access cache: 5 queries + 1 query per user
        self.user_employee.has_group('base.group_user')
        # we don't use mock_mail_gateway thus want to mock smtp to test the stack
        self._mock_smtplib_connection()

    @mute_logger('odoo.addons.mail.models.mail_mail')
    @warmup
    def test_template_send_email(self):
        """ Test 'send_email' on template on a given record, used notably as
        contextual action. """
        self.env.invalidate_all()
        with self.with_user(self.user_employee.login), self.assertQueryCount(13):
            mail_id = self.test_template.with_env(self.env).send_mail(self.test_record.id)
            mail = self.env['mail.mail'].sudo().browse(mail_id)

        self.assertEqual(sorted(mail.attachment_ids.mapped('name')), ['first.txt', 'second.txt'])
        self.assertEqual(mail.body_html,
                         f'<body><p>EnglishBody for {self.test_record.name}</p> English Layout for Lang Chatter Model</body>')
        self.assertEqual(mail.email_cc, self.test_template.email_cc)
        self.assertEqual(mail.email_to, self.test_template.email_to)
        self.assertEqual(mail.recipient_ids, self.partner_2 | self.user_admin.partner_id)
        self.assertEqual(mail.subject, f'EnglishSubject for {self.test_record.name}')

    @mute_logger('odoo.addons.mail.models.mail_mail')
    @warmup
    def test_template_send_email_nolayout(self):
        """ Test without layout, just to check impact """
        self.test_template.email_layout_xmlid = False
        self.env.invalidate_all()
        with self.with_user(self.user_employee.login), self.assertQueryCount(12):
            mail_id = self.test_template.with_env(self.env).send_mail(self.test_record.id)
            mail = self.env['mail.mail'].sudo().browse(mail_id)

        self.assertEqual(sorted(mail.attachment_ids.mapped('name')), ['first.txt', 'second.txt'])
        self.assertEqual(mail.body_html,
                         f'<p>EnglishBody for {self.test_record.name}</p>')
        self.assertEqual(mail.email_cc, self.test_template.email_cc)
        self.assertEqual(mail.email_to, self.test_template.email_to)
        self.assertEqual(mail.recipient_ids, self.partner_2 | self.user_admin.partner_id)
        self.assertEqual(mail.subject, f'EnglishSubject for {self.test_record.name}')

    @mute_logger('odoo.addons.mail.models.mail_mail')
    @warmup
    def test_template_send_email_batch(self):
        """ Test 'send_email' on template in batch """
        self.env.invalidate_all()
        with self.with_user(self.user_employee.login), self.assertQueryCount(25):
            template = self.test_template.with_env(self.env)
            mails_sudo = template.send_mail_batch(self.test_records_batch.ids)

        self.assertEqual(len(mails_sudo), 100)
        for idx, (mail, record) in enumerate(zip(mails_sudo, self.test_records_batch)):
            self.assertEqual(sorted(mail.attachment_ids.mapped('name')), ['first.txt', 'second.txt'])
            self.assertEqual(mail.attachment_ids.mapped("res_id"), [template.id] * 2)
            self.assertEqual(mail.attachment_ids.mapped("res_model"), [template._name] * 2)
            self.assertEqual(mail.email_cc, template.email_cc)
            self.assertEqual(mail.email_to, template.email_to)
            self.assertEqual(mail.recipient_ids, self.partner_2 | self.user_admin.partner_id)
            if idx >= 50:
                self.assertEqual(mail.subject, f'EnglishSubject for {record.name}')
            else:
                self.assertEqual(mail.subject, f'SpanishSubject for {record.name}')

    @mute_logger('odoo.addons.mail.models.mail_mail')
    @warmup
    def test_template_send_email_wreport(self):
        """ Test 'send_email' on template on a given record, used notably as
        contextual action, with dynamic reports involved """
        self.env.invalidate_all()
        with self.with_user(self.user_employee.login), self.assertQueryCount(21):
            mail_id = self.test_template_wreports.with_env(self.env).send_mail(self.test_record.id)
            mail = self.env['mail.mail'].sudo().browse(mail_id)

        self.assertEqual(
            sorted(mail.attachment_ids.mapped('name')),
            [f'TestReport for {self.test_record.name}.html', f'TestReport2 for {self.test_record.name}.html', 'first.txt', 'second.txt']
        )
        self.assertEqual(mail.recipient_ids, self.partner_2 | self.user_admin.partner_id)
        self.assertEqual(mail.subject, f'EnglishSubject for {self.test_record.name}')

    @mute_logger('odoo.addons.mail.models.mail_mail')
    @warmup
    def test_template_send_email_wreport_batch(self):
        """ Test 'send_email' on template in batch with dynamic reports """
        self.env.invalidate_all()
        with self.with_user(self.user_employee.login), self.assertQueryCount(232):
            template = self.test_template_wreports.with_env(self.env)
            mails_sudo = template.send_mail_batch(self.test_records_batch.ids)

        self.assertEqual(len(mails_sudo), 100)
        for idx, (mail, record) in enumerate(zip(mails_sudo, self.test_records_batch)):
            self.assertEqual(
                sorted(mail.attachment_ids.mapped('name')),
                [f'TestReport for {record.name}.html', f'TestReport2 for {record.name}.html', 'first.txt', 'second.txt']
            )
            self.assertEqual(
                sorted(mail.attachment_ids.mapped("res_id")),
                sorted([self.test_template_wreports.id] * 2 + [mail.mail_message_id.id] * 2),
                "Attachments: attachment_ids -> linked to template, attachments -> to mail.message"
            )
            self.assertEqual(
                sorted(mail.attachment_ids.mapped("res_model")),
                sorted([template._name] * 2 + ["mail.message"] * 2),
                "Attachments: attachment_ids -> linked to template, attachments -> to mail.message"
            )
            self.assertEqual(mail.email_cc, self.test_template.email_cc)
            self.assertEqual(mail.email_to, self.test_template.email_to)
            self.assertEqual(mail.recipient_ids, self.partner_2 | self.user_admin.partner_id)
            if idx >= 50:
                self.assertEqual(mail.subject, f'EnglishSubject for {record.name}')
                self.assertEqual(mail.body_html,
                         f'<body><p>EnglishBody for {record.name}</p> English Layout for Lang Chatter Model</body>')
            else:
                self.assertEqual(mail.subject, f'SpanishSubject for {record.name}')
                self.assertEqual(mail.body_html,
                         f'<body><p>SpanishBody for {record.name}</p> Spanish Layout para Spanish Model Description</body>')

    @mute_logger('odoo.addons.mail.models.mail_mail')
    def test_template_send_email_wreport_batch_scalability(self):
        """ Test 'send_email' on template in batch, using configuration parameter
        for batch rendering. """
        for batch_size, exp_mail_create_count in [
            (False, 2),  # unset, default is 50
            (0, 2),  # 0: fallbacks on default
            (30, 4),  # 100 / 30 -> 4 iterations
        ]:
            with self.subTest(batch_size=batch_size):
                self.env['ir.config_parameter'].sudo().set_int(
                    "mail.batch_size", batch_size
                )
                with self.with_user(self.user_employee.login), \
                     self.mock_mail_gateway():
                    template = self.test_template_wreports.with_env(self.env)
                    mails_sudo = template.send_mail_batch(self.test_records_batch.ids)

                self.assertEqual(self.mail_mail_create_mocked.call_count, exp_mail_create_count)
                self.assertEqual(len(mails_sudo), 100)
                for idx, (mail, record) in enumerate(zip(mails_sudo, self.test_records_batch)):
                    self.assertEqual(
                        sorted(mail.attachment_ids.mapped('name')),
                        [f'TestReport for {record.name}.html', f'TestReport2 for {record.name}.html', 'first.txt', 'second.txt']
                    )
                    self.assertEqual(
                        sorted(mail.attachment_ids.mapped("res_id")),
                        sorted([self.test_template_wreports.id] * 2 + [mail.mail_message_id.id] * 2),
                        "Attachments: attachment_ids -> linked to template, attachments -> to mail.message"
                    )
                    self.assertEqual(
                        sorted(mail.attachment_ids.mapped("res_model")),
                        sorted([template._name] * 2 + ["mail.message"] * 2),
                        "Attachments: attachment_ids -> linked to template, attachments -> to mail.message"
                    )
                    self.assertEqual(mail.email_cc, self.test_template.email_cc)
                    self.assertEqual(mail.email_to, self.test_template.email_to)
                    self.assertEqual(mail.recipient_ids, self.partner_2 | self.user_admin.partner_id)
                    if idx >= 50:
                        self.assertEqual(mail.subject, f'EnglishSubject for {record.name}')
                    else:
                        self.assertEqual(mail.subject, f'SpanishSubject for {record.name}')

    @mute_logger('odoo.addons.mail.models.mail_mail')
    def test_template_translation_lang(self):
        """ Test template rendering using lang defined directly on the record """
        test_record = self.test_record.with_env(self.env)
        test_record.write({
            'lang': 'es_ES',
        })
        test_template = self.test_template.with_env(self.env)

        mail_id = test_template.send_mail(test_record.id)
        mail = self.env['mail.mail'].sudo().browse(mail_id)
        self.assertEqual(mail.body_html,
                         f'<body><p>SpanishBody for {self.test_record.name}</p> Spanish Layout para Spanish Model Description</body>')
        self.assertEqual(mail.subject, f'SpanishSubject for {self.test_record.name}')

    @mute_logger('odoo.addons.mail.models.mail_mail')
    @warmup
    def test_template_translation_partner_lang(self):
        """ Test template rendering using lang defined on a sub-record aka
        'partner_id.lang' """
        test_records = self.env['mail.test.lang'].browse(self.test_records.ids)
        customers = self.env['res.partner'].create([
            {
                'email': 'roberto.carlos@test.example.com',
                'lang': 'es_ES',
                'name': 'Roberto Carlos',
            }, {
                'email': 'rob.charly@test.example.com',
                'lang': 'en_US',
                'name': 'Rob Charly',
            }
        ])
        test_records[0].write({'customer_id': customers[0].id})
        test_records[1].write({'customer_id': customers[1].id})

        self.env.invalidate_all()
        with self.with_user(self.user_employee.login), self.assertQueryCount(18):
            template = self.test_template.with_env(self.env)
            mails_sudo = template.send_mail_batch(self.test_records.ids, email_layout_xmlid='mail.test_layout')

        self.assertEqual(mails_sudo[0].body_html,
                         f'<body><p>SpanishBody for {test_records[0].name}</p> Spanish Layout para Spanish Model Description</body>')
        self.assertEqual(mails_sudo[0].subject, f'SpanishSubject for {test_records[0].name}')
        self.assertEqual(mails_sudo[1].body_html,
                         f'<body><p>EnglishBody for {test_records[1].name}</p> English Layout for Lang Chatter Model</body>')
        self.assertEqual(mails_sudo[1].subject, f'EnglishSubject for {test_records[1].name}')


class TestMailRenderLayoutTemplateLang(MailCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.test_records = cls.env['mail.test.lang'].with_context(cls._test_context).create([{
            'email_from': f'ignasse{idx}@example.com',
            'name': f'Test{idx}',
            'lang': '{{ object.customer_id.lang or object.lang }}',
        } for idx in range(2)])
        cls.test_template = cls._create_template('mail.test.lang', {
            'body_html': '<p>EnglishBody for <t t-out="object.name"/></p>',
            'lang': '{{ object.customer_id.lang or object.lang }}',
            'subject': 'EnglishSubject for {{ object.name }}',
            'use_default_to': False,
        })
        cls.partner_es, cls.partner_en = cls.env['res.partner'].create([
            {'email': 'roberto.carlos@test.example.com', 'lang': 'es_ES', 'name': 'Roberto Carlos'},
            {'email': 'rob.charly@test.example.com', 'lang': 'en_US', 'name': 'Rob Charly'}])
        cls._activate_multi_lang()
        cls.test_context_subtitles = {
            'email_notification_force_header': True,
            'email_notification_subtitles': cls.subtitles,
            'email_notification_subtitles_highlight_index': 1,
        }

    @mute_logger('odoo.addons.mail.models.mail_mail')
    def test_template_translation_partner_lang_subtitles(self):
        """Test that subtitles are rendered in the correct language using template.send_mail_batch."""
        test_records = self.test_records.with_env(self.env)
        test_template = self.test_template.with_env(self.env)
        test_records[0].customer_id = self.partner_en
        test_records[1].customer_id = self.partner_es

        mail_ids = test_template.with_context(self.test_context_subtitles).send_mail_batch(
            test_records.ids, email_layout_xmlid='mail.test_layout')
        body_en = mail_ids[0].body_html
        self.assertIn('<span>Subtitle test_model</span>', body_en, 'Subtitles translation failed')
        self.assertIn('<b>Subtitle2 test_model2</b>', body_en, 'Subtitles translation failed')
        self.assertNotIn('<span>Subtitular test_model</span>', body_en, 'Subtitles translation failed')
        self.assertNotIn('<b>Subtitular2 test_model2</b>', body_en, 'Subtitles translation failed')
        body_es = mail_ids[1].body_html
        self.assertIn('<span>Subtitular test_model</span>', body_es, 'Subtitles translation failed')
        self.assertIn('<b>Subtitular2 test_model2</b>', body_es, 'Subtitles translation failed')
        self.assertNotIn('<span>Subtitle test_model</span>', body_es, 'Subtitles translation failed')
        self.assertNotIn('<b>Subtitle2 test_model2</b>', body_es, 'Subtitles translation failed')

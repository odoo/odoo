# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch
from datetime import timedelta
from freezegun import freeze_time
from markupsafe import Markup

from odoo.addons.sms.models.mail_thread import MailThread
from odoo.addons.sms.tests.common import SMSCommon, SMSCase
from odoo.fields import Datetime
from odoo.tests import tagged


@tagged('at_install', '-post_install')
class TestSMSComposerComment(SMSCommon, SMSCase):
    """ Test behaviors that are overridden when other modules
    are installed (e.g., mass_mailing). In these cases,
    test_mail_sms or test_mail_full should be used."""

    def test_message_post_sms_vs_notification(self):
        """Check that the conversion of html to plain text does remove links

        This is necessary when an SMS is sent from message_post with sms type
        and not from _message_sms. In this case, it can be expected to receive html
        that should be interpreted as such instead of escaped before being sent.
        """
        cases = [
            (
                'Hello there, check this awesome <b>app</b> I found:<br/>https://odoo.com',  # not a `a` link in source
                '<p>Hello there, check this awesome &lt;b&gt;app&lt;/b&gt; I found:&lt;br/&gt;<a href="https://odoo.com" target="_blank" rel="noreferrer noopener">https://odoo.com</a></p>',
                'Hello there, check this awesome <b>app</b> I found:<br/>https://odoo.com'
            ), (
                'Hello there, check this awesome <b>app</b> I found:<br/><a href="https://odoo.com">Here</a>',   # a link
                '<p>Hello there, check this awesome &lt;b&gt;app&lt;/b&gt; I found:&lt;br/&gt;&lt;a href="<a href="https://odoo.com" target="_blank" rel="noreferrer noopener">https://odoo.com</a>"&gt;Here&lt;/a&gt;</p>',
                'Hello there, check this awesome <b>app</b> I found:<br/><a href="https://odoo.com">Here</a>'  # keep all information
            )
        ]

        for message_content, expected_notification_content, expected_sms_content in cases:
            with self.subTest(message_content=message_content):
                with self.with_user('admin'), self.mockSMSGateway():
                    message = self.env.user.partner_id.message_post(
                        body=message_content, message_type='sms', sms_numbers=['+3215228817386'])

                self.assertSMSNotification(
                    [{'number': '+3215228817386'}], expected_sms_content, message,
                    mail_message_values={"body": expected_notification_content},
                )

    def test_message_post_sms_simple_marks(self):
        """ An SMS sent from an HTML body marks bold and emphasis in plain text: *bold* and /emphasis/.
        Not an 'sms' message, whose body is the SMS content as is. """
        with self.with_user('admin'), self.mockSMSGateway():
            message = self.env.user.partner_id.message_post(
                body=Markup('<p>Hello <b>there</b>, <em>check</em> <i>this</i></p>'),
                message_type='comment', sms_numbers=['+3215228817386'],
            )
        self.assertSMSNotification([{'number': '+3215228817386'}], 'Hello *there*, /check/ this', message)

    def test_message_sms_body_sms_vs_notification(self):
        """Check that the rendering of the sms notification is identical to the sms.

        The only expected difference is that links are converted to be clickable.
        The test verifies that MailThread._message_sms() works as expected."""
        # Cases are formatted as sms text, expected notification body
        cases = [
            (
                "Hello there, check this awesome app I found:\nhttps://odoo.com",
                '<p>Hello there, check this awesome app I found:<br>'
                '<a href="https://odoo.com" target="_blank" rel="noreferrer noopener">https://odoo.com</a></p>',
            ), (
                "Hello there, check this awesome <b>app</b> I found:\nhttps://odoo.com",
                # b is kept as is in notification, but link is still added as well
                '<p>Hello there, check this awesome &lt;b&gt;app&lt;/b&gt; I found:<br>'
                '<a href="https://odoo.com" target="_blank" rel="noreferrer noopener">https://odoo.com</a></p>',
            ),
            (
                # Here, we check that the sms sent is the sms written.
                "Hello there, check this awesome <b>app</b> I found:\n*https://odoo.com*",
                '<p>Hello there, check this awesome &lt;b&gt;app&lt;/b&gt; I found:<br>'
                '*<a href="https://odoo.com" target="_blank" rel="noreferrer noopener">https://odoo.com</a>*</p>',
            ),
        ]

        for sms_content, expected_notification_content in cases:
            with self.subTest(sms_content=sms_content):
                with self.with_user('admin'):
                    composer = self.env['sms.composer'].with_context(
                        active_model='res.partner', active_id=self.partner_employee).create({'body': sms_content})
                    _message_sms_patch = patch.object(
                        MailThread, '_message_sms', autospec=True, side_effect=MailThread._message_sms)
                    with self.mockSMSGateway(), _message_sms_patch as _patched_message_sms:
                        messages = composer._action_send_sms()
                        _patched_message_sms.assert_called()  # make sure we're testing `_message_sms` too
                self.assertSMSNotification(
                    [{'partner': self.partner_employee}], sms_content, messages,
                    mail_message_values={"body": expected_notification_content},
                )

    def test_sms_composer_action_create_template(self):
        """ Test to save new SMS template """
        composer = self.env['sms.composer'].with_context(
            active_model='res.partner',
            active_id=self.partner_employee.id,
        ).create({
            'body': 'SMS Template new body',
            'template_name': 'Test SMS Template',
        })

        composer.action_create_sms_template()

        template = self.env['sms.template'].search([('name', '=', 'Test SMS Template')], limit=1)
        self.assertTrue(template, 'New SMS Template must be created')
        self.assertEqual(template.body, 'SMS Template new body')
        self.assertEqual(template.model_id.model, 'res.partner')

    def test_sms_composer_default_records_vs_active_ids(self):
        """ Records given through default_res_id(s) are kept: active_id(s) from the
        context are used only when no record is given. """
        partners = self.env['res.partner'].create([{'name': f'Partner {idx}'} for idx in range(3)])
        for defaults, active_ctx, exp_res_id, exp_records in [
            ({'default_res_ids': partners[0].ids}, {'active_id': partners[1].id}, False, partners[0]),
            ({'default_res_ids': partners[0].ids}, {'active_ids': partners[1:].ids}, False, partners[0]),
            ({'default_res_id': partners[0].id}, {'active_ids': partners[1:].ids}, partners[0].id, partners[0]),
        ]:
            with self.subTest(defaults=defaults, active_ctx=active_ctx):
                composer = self.env['sms.composer'].with_context(
                    active_model='res.partner',
                    default_composition_mode='comment',
                    **defaults, **active_ctx,
                ).create({'body': 'Test'})
                self.assertEqual(composer.res_id, exp_res_id)
                self.assertEqual(composer.comment_single_recipient, bool(exp_res_id))
                self.assertEqual(composer._get_records(), exp_records)

    def test_sms_composer_schedule_action(self):
        """ Test that simulates the correct working of the 'Schedule' button in the wizard """
        test_partner = self.env['res.partner'].create({
            'name': 'Test User',
            'phone': '+393331234567',
        })
        future_date = Datetime.now() + timedelta(days=1)

        composer = self.env['sms.composer'].with_context(
            active_model='res.partner',
            active_id=test_partner.id,
        ).create({
            'body': "See our promo here:\nhttps://odoo.com\nEnjoy!",
            'composition_mode': 'comment',
            'scheduled_date': future_date,
        })

        composer.action_schedule_message()

        scheduled_msg = self.env['mail.scheduled.message'].search([
            ('model', '=', 'res.partner'),
            ('res_id', '=', test_partner.id),
        ], limit=1)

        self.assertTrue(scheduled_msg, "The wizard should have created a 'mail.scheduled.message' record.")
        self.assertEqual(
            scheduled_msg.body,
            '<p>See our promo here:<br><a href="https://odoo.com" target="_blank" rel="noreferrer noopener">https://odoo.com</a><br>Enjoy!</p>',
            "The scheduled message body should be formatted into exact HTML."
        )

        with self.mockSMSGateway():
            with freeze_time(future_date + timedelta(hours=1)):
                self.env.ref('mail.ir_cron_post_scheduled_message').method_direct_trigger()

            self.assertSMSNotification(
                [{'partner': test_partner, 'number': '+393331234567'}],
                "See our promo here:\nhttps://odoo.com\nEnjoy!",
                sent_unlink=True
            )

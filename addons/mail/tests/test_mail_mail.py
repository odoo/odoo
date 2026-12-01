from odoo.tests import TransactionCase, tagged
from odoo.tools import email_normalize
from unittest import mock
import smtplib


class MailCase(TransactionCase):

    def test_mail_send_non_connected_smtp_session(self):
        """Check to avoid SMTPServerDisconnected error while trying to
        disconnect smtp session that is not connected.

        This used to happens while trying to connect to a
        google smtp server with an expired token.

        Or here testing non recipients emails with non connected
        smtp session, we won't get SMTPServerDisconnected that would
        hide the other error that is raised earlier.
        """
        disconnected_smtpsession = mock.MagicMock()
        disconnected_smtpsession.quit.side_effect = smtplib.SMTPServerDisconnected
        mail = self.env["mail.mail"].create({})
        with mock.patch("odoo.addons.base.models.ir_mail_server.IrMailServer.connect", return_value=disconnected_smtpsession):
            with mock.patch("odoo.addons.mail.models.mail_mail._logger.info") as mock_logging_info:
                mail.send()
        disconnected_smtpsession.quit.assert_called_once()
        mock_logging_info.assert_any_call(
            "Ignoring SMTPServerDisconnected while trying to quit non open session"
        )
        # if we get here SMTPServerDisconnected was not raised
        self.assertEqual(mail.state, "exception")
        self.assertEqual(
            mail.failure_reason,
            "Error without exception. Probably due to sending "
            "an email without computed recipients."
        )


@tagged('post_install', '-at_install')
class TestMailMailBatchRecipients(TransactionCase):
    """Multi-recipient SMTP batching and unique Message-Id on splits."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_a = cls.env['res.partner'].create({
            'name': 'Store A',
            'email': 'store-a@example.com',
        })
        cls.partner_b = cls.env['res.partner'].create({
            'name': 'Store B',
            'email': 'store-b@example.com',
        })

    def _create_mail(self, partners, email_cc=False, body='<p>Hello</p>'):
        return self.env['mail.mail'].create({
            'subject': 'Batch recipients',
            'body_html': body,
            'email_from': 'info@example.com',
            'recipient_ids': [(6, 0, partners.ids)],
            'email_cc': email_cc,
            'state': 'outgoing',
            'auto_delete': False,
        })

    def test_identical_body_batches_recipients_into_one_smtp(self):
        mail = self._create_mail(self.partner_a | self.partner_b, email_cc='cc@example.com')
        outgoing = mail._prepare_outgoing_list()
        self.assertEqual(len(outgoing), 1)
        self.assertEqual(
            {email_normalize(addr) for addr in outgoing[0]['email_to']},
            {'store-a@example.com', 'store-b@example.com'},
        )
        self.assertEqual(
            {email_normalize(addr) for addr in outgoing[0]['email_cc']},
            {'cc@example.com'},
        )
        self.assertEqual(outgoing[0]['message_id'], mail.message_id)

    def test_personalized_bodies_split_with_unique_message_ids_and_shared_cc(self):
        mail = self._create_mail(
            self.partner_a | self.partner_b,
            email_cc='cc@example.com',
            body='<p>/mail/unfollow</p>',
        )

        def _fake_personalize(this, body, partner=False, recipients_follower_status=None):
            if partner:
                return f'<p>Hello {partner.id}</p>'
            return body

        with mock.patch.object(type(mail), '_personalize_outgoing_body', _fake_personalize):
            outgoing = mail._prepare_outgoing_list()

        self.assertEqual(len(outgoing), 2)
        message_ids = {entry['message_id'] for entry in outgoing}
        self.assertEqual(len(message_ids), 2)
        self.assertNotIn(mail.message_id, message_ids)
        for entry in outgoing:
            self.assertIn(mail.message_id, entry['references'] or '')
            self.assertEqual(
                {email_normalize(addr) for addr in entry['email_cc']},
                {'cc@example.com'},
            )

    def test_comment_composer_keeps_template_email_cc_on_mail(self):
        """Monorecord comment composers must put template Cc on mail.mail."""
        partner_model = self.env['ir.model']._get('res.partner')
        template = self.env['mail.template'].create({
            'name': 'Comment Cc Template',
            'model_id': partner_model.id,
            'email_from': 'info@example.com',
            'partner_to': '{{ object.id }}',
            'email_cc': 'cc@example.com',
            'subject': 'Comment Cc',
            'body_html': '<p>Hello</p>',
            'use_default_to': False,
        })
        composer = self.env['mail.compose.message'].with_context(
            default_model='res.partner',
            default_res_ids=self.partner_a.ids,
            default_composition_mode='comment',
            default_template_id=template.id,
        ).create({
            'subject': 'Comment Cc',
            'body': '<p>Hello</p>',
            'partner_ids': [(6, 0, self.partner_a.ids)],
            'template_id': template.id,
            'composition_mode': 'comment',
            'model': 'res.partner',
            'res_ids': str(self.partner_a.ids),
        })
        self.assertEqual(email_normalize(composer.email_cc), 'cc@example.com')
        composer._action_send_mail()
        mail = self.env['mail.mail'].search([
            ('mail_message_id.model', '=', 'res.partner'),
            ('mail_message_id.res_id', '=', self.partner_a.id),
            ('mail_message_id.subject', '=', 'Comment Cc'),
        ], order='id desc', limit=1)
        self.assertTrue(mail)
        self.assertEqual(email_normalize(mail.email_cc), 'cc@example.com')
        self.assertEqual(mail.recipient_ids, self.partner_a)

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
class TestMailMailCcAsHeader(TransactionCase):
    """Keep template/composer email_cc as a Cc header (not partner To copies)."""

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

    def test_prepare_outgoing_puts_cc_on_first_partner_to(self):
        """recipient_ids + email_cc must not emit a Cc-only SMTP with empty To."""
        mail = self.env['mail.mail'].create({
            'subject': 'Cc header',
            'body_html': '<p>Hello</p>',
            'email_from': 'info@example.com',
            'recipient_ids': [(6, 0, (self.partner_a | self.partner_b).ids)],
            'email_cc': 'cc@example.com',
            'state': 'outgoing',
            'auto_delete': False,
        })
        outgoing = mail._prepare_outgoing_list()
        self.assertEqual(len(outgoing), 2)
        self.assertEqual(
            {email_normalize(addr) for addr in outgoing[0]['email_to']},
            {'store-a@example.com'},
        )
        self.assertEqual(
            {email_normalize(addr) for addr in outgoing[0]['email_cc']},
            {'cc@example.com'},
        )
        self.assertFalse(outgoing[1].get('email_cc'))
        self.assertTrue(outgoing[0].get('email_to'))
        self.assertTrue(outgoing[1].get('email_to'))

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
            'auto_delete': False,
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
            'auto_delete': False,
        })
        composer._action_send_mail()
        mail = self.env['mail.mail'].search([
            ('mail_message_id.model', '=', 'res.partner'),
            ('mail_message_id.res_id', '=', self.partner_a.id),
            ('mail_message_id.subject', '=', 'Comment Cc'),
        ], order='id desc', limit=1)
        self.assertTrue(mail)
        self.assertEqual(email_normalize(mail.email_cc), 'cc@example.com')
        self.assertEqual(mail.recipient_ids, self.partner_a)
        self.assertFalse(
            self.env['res.partner'].search([('email_normalized', '=', 'cc@example.com')]),
            'email_cc must not create a partner To recipient',
        )
        outgoing = mail._prepare_outgoing_list()
        self.assertEqual(len(outgoing), 1)
        self.assertEqual(
            {email_normalize(addr) for addr in outgoing[0]['email_to']},
            {'store-a@example.com'},
        )
        self.assertEqual(
            {email_normalize(addr) for addr in outgoing[0]['email_cc']},
            {'cc@example.com'},
        )

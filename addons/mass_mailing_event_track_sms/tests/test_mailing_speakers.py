from datetime import datetime

from odoo.addons.mass_mailing_sms.tests.common import MassSMSCommon
from odoo.fields import Command
from odoo.tests import tagged, users


@tagged('post_install', '-at_install')
class TestMailingSpeakers(MassSMSCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({
            'name': 'Partner Speaker',
            'email': 'partner@test.example.com',
            'phone': '+32456001122',
        })
        cls.event = cls.env['event.event'].create({
            'name': 'Conference',
            'date_begin': datetime(2026, 3, 5, 8),
            'date_end': datetime(2026, 3, 5, 18),
        })
        stage_cancel = cls.env['event.track.stage'].create({'name': 'Cancelled', 'is_cancel': True})
        cls.env['event.track'].create([{
            'event_id': cls.event.id,
            'name': 'Panel',
            'speaker_ids': [
                Command.create({'partner_id': cls.partner.id}),
                Command.create({'name': 'No Partner', 'email': 'no.partner@test.example.com', 'phone': '+32456003344'}),
                Command.create({'name': 'No Contact'}),
            ],
        }, {
            'event_id': cls.event.id,
            'name': 'Talk of the same partner',
            'speaker_ids': [Command.create({'partner_id': cls.partner.id})],
        }, {
            'event_id': cls.event.id,
            'name': 'Cancelled',
            'stage_id': stage_cancel.id,
            'speaker_ids': [Command.create({'name': 'Cancelled', 'email': 'cancelled@test.example.com', 'phone': '+32456005566'})],
        }])

    @users('user_marketing')
    def test_mailing_speakers(self):
        """ Contacting the speakers of an event reaches every speaker of its
        not cancelled tracks, once, by email and by SMS """
        context = self.event.sudo().action_mass_mailing_track_speakers()['context']
        for mailing_type, values in [
            ('mail', {'body_html': '<p>Room changed</p>'}),
            ('sms', {'body_plaintext': 'Room changed'}),
        ]:
            with self.subTest(mailing_type=mailing_type):
                mailing = self.env['mailing.mailing'].with_context(context).create({
                    'mailing_type': mailing_type,
                    'subject': 'Room changed',
                    **values,
                })
                with self.mock_mail_gateway(mail_unlink_sent=False), self.mockSMSGateway():
                    if mailing_type == 'mail':
                        mailing.action_send_mail()
                    else:
                        mailing.action_send_sms()

                traces = self.env['mailing.trace'].search([('mass_mailing_id', '=', mailing.id)])
                self.assertEqual(len(traces), 4, 'Every speaker of the not cancelled tracks should be targeted')
                sent = traces.filtered(lambda t: not t.failure_type)
                if mailing_type == 'mail':
                    self.assertEqual(sorted(sent.mapped('email')), ['no.partner@test.example.com', 'partner@test.example.com'])
                else:
                    self.assertEqual(sorted(sent.mapped('sms_number')), ['+32456001122', '+32456003344'])
                self.assertEqual(
                    sorted((traces - sent).mapped('failure_type')),
                    sorted(['mail_email_missing' if mailing_type == 'mail' else 'sms_number_missing',
                            'mail_dup' if mailing_type == 'mail' else 'sms_duplicate']),
                    'Speakers without contact and the same partner on another track are not reached twice')

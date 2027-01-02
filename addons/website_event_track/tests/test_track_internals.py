# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, timedelta
from freezegun import freeze_time
from unittest.mock import patch

from odoo import fields
from odoo.fields import Command
from odoo.addons.website.models.ir_http import IrHttp
from odoo.addons.website_event.tests.common import TestEventOnlineCommon
from odoo.tests.common import tagged, users


@tagged('event_track_internals')
class TestTrackData(TestEventOnlineCommon):

    @users('user_eventmanager')
    def test_track_duration(self):
        """ Test updating duration / end date """
        event = self.event_0.with_env(self.env)

        now = datetime(2025, 3, 5, 14, 0, 0)
        with freeze_time(now):
            tracks = self.env['event.track'].create([
                {
                    'date': now,
                    'duration': 4.5,
                    'event_id': event.id,
                    'name': 'Date + duration',
                }, {
                    'date': now,
                    'date_end': now + timedelta(hours=6, minutes=15),
                    'event_id': event.id,
                    'name': 'Date + end',
                }, {
                    'date': now,
                    'duration': False,
                    'event_id': event.id,
                    'name': 'Start only (duration False)',
                }, {
                    'date': now,
                    'event_id': event.id,
                    'name': 'Start only (default duration)',
                }, {
                    'duration': 3.75,
                    'event_id': event.id,
                    'name': 'Duration only',
                }, {
                    'duration': False,
                    'date_end': now,
                    'event_id': event.id,
                    'name': 'End only (duration False)',
                }, {
                    'duration': 2.5,
                    'date_end': now,
                    'event_id': event.id,
                    'name': 'End + duration',
                }, {
                    'date': now,
                    'date_end': now + timedelta(hours=6, minutes=15),
                    'duration': 10,
                    'event_id': event.id,
                    'name': 'Date + end + duration (such schrizo)',
                },
            ])

        for track, (exp_date, exp_date_end, exp_duration) in zip(tracks, [
            (now, now + timedelta(hours=4, minutes=30), 4.5),
            (now, now + timedelta(hours=6, minutes=15), 6.25),
            (now, now, 0),  # duration False = 0 = end = start
            (now, now + timedelta(minutes=30), 0.5),  # default duration is 0.5
            (False, False, 3.75),
            (now, now, 0),  # duration False = 0 = end = start
            (now - timedelta(hours=2, minutes=30), now, 2.5),
            (now, now + timedelta(hours=6, minutes=15), 6.25),
        ], strict=True):
            with self.subTest(track_name=track.name):
                self.assertEqual(track.date, exp_date)
                self.assertEqual(track.date_end, exp_date_end)
                self.assertEqual(track.duration, exp_duration)

        # update duration to check start / end update
        tracks[0].duration = 12
        self.assertEqual(tracks[0].date, now)
        self.assertEqual(tracks[0].date_end, now + timedelta(hours=12))
        self.assertEqual(tracks[0].duration, 12)

    @users('user_eventmanager')
    def test_track_partner_sync(self):
        """ Test speaker computed fields about partner """
        test_email = '"Nibbler In Space" <nibbler@futurama.example.com>'
        test_phone = '0456001122'
        customer = self.env['res.partner'].browse(self.event_customer.id)
        customer2 = self.env['res.partner'].browse(self.event_customer2.id)

        # take values from partner, unless given at creation
        from_partner, with_input, manual = self.env['event.track'].create({
            'event_id': self.event_0.id,
            'name': 'Mega Track',
            'speaker_ids': [
                Command.create({'partner_id': customer.id, 'sequence': 1}),
                Command.create({'partner_id': customer.id, 'name': 'Nibbler In Space', 'email': test_email, 'sequence': 2}),
                Command.create({'name': 'Nibbler In Space', 'phone': test_phone, 'contact_phone': test_phone, 'biography': '<p>UserInput</p>', 'sequence': 3}),
            ],
        }).speaker_ids.sorted()
        self.assertEqual(
            (from_partner.name, from_partner.email, from_partner.phone, from_partner.biography),
            (customer.name, customer.email, customer.phone, customer.website_description))
        self.assertEqual(
            (with_input.name, with_input.email, with_input.phone),
            ('Nibbler In Space', test_email, customer.phone),
            'Speaker should take user input over computed partner value')

        # setting or changing the partner updates the speaker information
        for partner in customer + customer2:
            manual.write({'partner_id': partner.id})
            self.assertEqual(
                (manual.name, manual.email, manual.phone, manual.biography, manual.contact_email, manual.contact_phone),
                (partner.name, partner.email, partner.phone, partner.website_description, partner.email, partner.phone))

        # removing the partner keeps the information for manual edition
        manual.write({'partner_id': False})
        self.assertEqual((manual.name, manual.email), (customer2.name, customer2.email))

    @users('user_eventmanager')
    def test_track_speakers(self):
        """ Test adding, ordering, copying and removing several speakers """
        customer = self.env['res.partner'].browse(self.event_customer.id)
        track = self.env['event.track'].create({
            'event_id': self.event_0.id,
            'name': 'Panel',
            'speaker_ids': [
                Command.create({'name': 'Alice', 'function': 'CEO', 'company_name': 'Acme', 'sequence': 2}),
                Command.create({'name': 'Bob', 'company_name': 'Initech', 'sequence': 1}),
                Command.create({'partner_id': customer.id, 'sequence': 3}),
            ],
        })
        bob, alice = track.speaker_ids.sorted()[:2]
        self.assertEqual(track.speaker_names, f'Bob, Alice, {customer.name}')
        self.assertEqual(track.speaker_partner_ids, customer)
        self.assertEqual(track.speaker_phone, customer.phone, 'SMS should reach the first speaker having a phone')
        self.assertEqual(alice.tag_line, 'Alice, CEO at Acme')
        self.assertEqual(bob.tag_line, 'Bob from Initech')
        self.assertEqual(
            self.env['event.track'].search([('speaker_ids.name', 'ilike', 'alice')]), track,
            'Tracks should be found from any of their speakers')

        # reorder
        alice.sequence = 0
        self.assertEqual(track.speaker_names, f'Alice, Bob, {customer.name}')

        # copy keeps the speakers and their details
        track_copy = track.copy()
        self.assertEqual(track_copy.speaker_names, f'Alice, Bob, {customer.name}')
        self.assertEqual(track_copy.speaker_ids.sorted()[0].function, 'CEO')
        self.assertFalse(track_copy.speaker_ids & track.speaker_ids)

        # remove a speaker
        track.write({'speaker_ids': [Command.unlink(bob.id)]})
        self.assertFalse(bob.exists())
        self.assertEqual(track.speaker_names, f'Alice, {customer.name}')


class TestTrackSuggestions(TestEventOnlineCommon):

    def test_track_suggestion(self):
        [location_1, location_2] = self.env['event.track.location'].create([
            {'name': 'Location 1'},
            {'name': 'Location 2'},
        ])

        [tag_1, tag_2, tag_3, tag_4] = self.env['event.track.tag'].create([
            {'name': 'Tag 1'}, {'name': 'Tag 2'}, {'name': 'Tag 3'}, {'name': 'Tag 4'}
        ])

        date = fields.Datetime.from_string(datetime.now().strftime('%Y-%m-%d %H:00:00'))
        [track_1, track_2, track_3, track_4, track_5, track_6] = self.env['event.track'].create([{
            'name': 'Track 1',
            'location_id': location_1.id,
            'event_id': self.event_0.id,
            'tag_ids': [(4, tag_1.id), (4, tag_2.id)],
            'date': date + timedelta(hours=-1),
        }, {
            'name': 'Track 2',
            'location_id': location_2.id,
            'event_id': self.event_0.id,
            'date': date,
        }, {
            'name': 'Track 3',
            'location_id': location_2.id,
            'event_id': self.event_0.id,
            'tag_ids': [(4, tag_1.id), (4, tag_3.id), (4, tag_4.id)],
            'date': date,
        }, {
            'name': 'Track 4',
            'event_id': self.event_0.id,
            'tag_ids': [(4, tag_1.id), (4, tag_2.id)],
            'date': date,
        }, {
            'name': 'Track 5',
            'event_id': self.event_0.id,
            'tag_ids': [(4, tag_1.id), (4, tag_3.id)],
            'wishlisted_by_default': True,
            'date': date,
        }, {
            'name': 'Track 6',
            'location_id': location_1.id,
            'event_id': self.event_0.id,
            'tag_ids': [(4, tag_1.id), (4, tag_3.id)],
            'date': date,
        }])

        emp_visitor = self.env['website.visitor'].create({
            'partner_id': self.user_employee.partner_id.id,
            'access_token': self.user_employee.partner_id.id,
        })
        visitor_track = self.env['event.track.visitor'].create({
            'visitor_id': emp_visitor.id,
            'track_id': track_3.id,
            'is_wishlisted': True,
        })

        with patch.object(IrHttp, '_get_visitor_from_request', lambda *args, **kwargs: emp_visitor), \
                self.with_user('user_employee'):
            current_track = self.env['event.track'].browse(track_1.id)
            all_suggestions = current_track._get_track_suggestions()
            self.assertEqual(
                all_suggestions.ids,
                (track_3 + track_5 + track_4 + track_6 + track_2).ids # whlst / wishlst def / tags count / location
            )

            track_suggestion = current_track._get_track_suggestions(limit=1)
            self.assertEqual(track_suggestion, track_3,
                'Returned track should be the manually wishlisted one')

            # remove wishlist, keynote should be top
            visitor_track.unlink()
            track_suggestion = current_track._get_track_suggestions(limit=1)
            self.assertEqual(
                track_suggestion, track_5,
                'Returned track should be the default wishlisted one')

            # toggle wishlisted by default off through blacklist
            track_5_visitor = self.env['event.track.visitor'].sudo().create({
                'visitor_id': emp_visitor.id,
                'track_id': track_5.id,
                'is_blacklisted': True,
            })
            track_suggestion = current_track._get_track_suggestions(limit=1)
            self.assertEqual(
                track_suggestion, track_4,
                'Returned track should the one with the most common tags as keynote is blacklisted')
            track_5_visitor.unlink()

            # remove keynote default, now based on tags
            track_5.write({'wishlisted_by_default': False})
            # all_suggestions.invalidate_model(['is_reminder_on'])
            track_suggestion = current_track._get_track_suggestions(limit=1)
            self.assertEqual(
                track_suggestion, track_4,
                'Returned track should the one with the most common tags')

            # remove tags, now based on location
            all_suggestions.sudo().write({'tag_ids': [(5,)]})
            track_suggestion = current_track._get_track_suggestions(limit=1)
            self.assertEqual(
                track_suggestion, track_6,
                'Returned track should the one with matching location')

            # remove location, now based o random
            all_suggestions.sudo().write({'location_id': False})
            track_suggestion = current_track._get_track_suggestions(limit=1)
            self.assertTrue(
                track_suggestion in [track_2, track_3, track_4, track_5, track_6],
                "Returned track should the a random one (but not the one we're trying to get suggestion for)")

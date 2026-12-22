# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import unittest
from datetime import datetime, timedelta

from odoo.exceptions import UserError
from odoo.fields import Command, Datetime as FieldsDatetime
from odoo.tests.common import tagged, users
from odoo.addons.website.tests.common import set_url_code
from odoo.addons.website.tests.test_website_visitor import MockVisitor
from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website_event.controllers.main import WebsiteEventController
from odoo.addons.website_event.models.event_event import EventEvent
from odoo.addons.event.tests.common import EventCase

_logger = logging.getLogger(__name__)

try:
    import vobject
except ImportError:
    _logger.warning("`vobject` Python module not found, iCal file generation disabled. Consider installing this module if you want to generate iCal files")
    vobject = None


class TestEventData(EventCase, MockVisitor):

    @classmethod
    def setUpClass(cls):
        super(TestEventData, cls).setUpClass()
        set_url_code(cls.env.ref('base.lang_fr'))
        cls.event_public, cls.event_link_only, cls.event_logged_users = cls.env['event.event'].sudo().create([{
            'name': 'event',
            'website_visibility': website_visibility,
            'website_published': True,
        } for website_visibility in ['public', 'link', 'logged_users']])
        cls.events_visibility_test = cls.event_public | cls.event_link_only | cls.event_logged_users

    @users('public_test')
    def test_ics_file_html_description(self):
        """Verify that _get_ics_file returns a valid .ics description
        that will be rendered correctly for the user.
        """
        if not vobject:
            raise unittest.SkipTest("Skip test when `vobject` Python module is not found.")

        event = self.event_public
        event.write({
            'date_begin': FieldsDatetime.to_string(datetime(2022, 12, 31, 10, 0, 0)),
            'date_end': FieldsDatetime.to_string(datetime(2022, 12, 31, 12, 0, 0)),
            'subtitle': 'This is a plaintext description with a url for some reason <a href="/hello"/>',
            'event_register_url': 'https://www.example.com',
        })

        ics_map = event._get_ics_file()
        ics_bytes = ics_map[event.id]
        ics_str = ics_bytes.decode('utf-8')

        cal = vobject.readOne(ics_str)
        vevent = cal.vevent

        external_description = event._get_ics_description()
        self.assertIn('This is a plaintext description with a url for some reason <a href="/hello"/>', external_description)
        self.assertEqual(vevent.description.value, external_description)

        self.assertIn('x-alt-desc', vevent.contents)
        xalt = vevent.contents['x-alt-desc'][0]
        self.assertEqual(xalt.params.get('FMTTYPE'), ['text/html'])
        self.assertEqual(xalt.value, external_description)

    def test_process_attendees_form(self):
        event = self.env['event.event'].create({
            'name': 'Event Update Type',
            'event_type_id': self.event_type_questions.with_user(self.env.user).id,
            'date_begin': FieldsDatetime.to_string(datetime.today() + timedelta(days=1)),
            'date_end': FieldsDatetime.to_string(datetime.today() + timedelta(days=15)),
        })
        ticket_id_1 = self.env['event.event.ticket'].create([{
            'name': 'Regular',
            'event_id': event.id,
            'seats_max': 200,
        }])
        ticket_id_2 = self.env['event.event.ticket'].create([{
            'name': 'VIP',
            'event_id': event.id,
            'seats_max': 200,
        }])

        [name_question, email_question, phone_question] = event.question_ids.filtered(
            lambda q: q.question_type in ('name', 'email', 'phone', 'company_name'))

        [second_phone_question, company_name_question] = self.env['event.question'].create([{
            'title': 'Second Phone',
            'question_type': 'phone',
            'event_ids': [Command.set(event.ids)],
        }, {
            'title': 'Company Name',
            'question_type': 'company_name',
            'event_ids': [Command.set(event.ids)],
        }])

        q1_answer_1, q1_answer_2 = self.event_question_1.answer_ids
        q2_answer_1 = self.event_question_2.answer_ids[0]
        form_details = {
            '1-name-%s' % name_question.id: 'Pixis',
            '1-email-%s' % email_question.id: 'pixis@gmail.com',
            '1-phone-%s' % phone_question.id: '+32444444444',
            '1-phone-%s' % second_phone_question.id: '+32555555555',
            '1-event_ticket_id': ticket_id_1.id,
            '2-name-%s' % name_question.id: 'Geluchat',
            '2-email-%s' % email_question.id: 'geluchat@gmail.com',
            '2-phone-%s' % phone_question.id: '+32777777777',
            '2-company_name-%s' % company_name_question.id: 'My Company',
            '2-event_ticket_id': ticket_id_2.id,
            '1-simple_choice-%s' % self.event_question_1.id: str(q1_answer_1.id),
            '2-simple_choice-%s' % self.event_question_1.id: str(q1_answer_2.id),
            '0-simple_choice-%s' % self.event_question_2.id: str(q2_answer_1.id),
            '0-text_box-%s' % self.event_question_3.id: 'Free Text',
            'custom-field': 'custom-value',
            'recaptcha_token_response': 'opaquetokenvalue',
        }

        with MockRequest(self.env):
            registrations = WebsiteEventController()._process_attendees_form(event, form_details)

        self.assertEqual(registrations, [
            {'name': 'Pixis', 'email': 'pixis@gmail.com', 'phone': '+32444444444', 'event_ticket_id': ticket_id_1.id,
            'registration_answer_ids': [
                (0, 0, {'question_id': name_question.id, 'value_text_box': 'Pixis'}),
                (0, 0, {'question_id': email_question.id, 'value_text_box': 'pixis@gmail.com'}),
                (0, 0, {'question_id': phone_question.id, 'value_text_box': '+32444444444'}),
                (0, 0, {'question_id': second_phone_question.id, 'value_text_box': '+32555555555'}),
                (0, 0, {'question_id': self.event_question_1.id, 'value_answer_id': q1_answer_1.id}),
                (0, 0, {'question_id': self.event_question_2.id, 'value_answer_id': q2_answer_1.id}),
                (0, 0, {'question_id': self.event_question_3.id, 'value_text_box': 'Free Text'})]},
            {'name': 'Geluchat', 'email': 'geluchat@gmail.com', 'phone': '+32777777777', 'company_name': 'My Company',
            'event_ticket_id': ticket_id_2.id,
            'registration_answer_ids': [
                (0, 0, {'question_id': name_question.id, 'value_text_box': 'Geluchat'}),
                (0, 0, {'question_id': email_question.id, 'value_text_box': 'geluchat@gmail.com'}),
                (0, 0, {'question_id': phone_question.id, 'value_text_box': '+32777777777'}),
                (0, 0, {'question_id': company_name_question.id, 'value_text_box': 'My Company'}),
                (0, 0, {'question_id': self.event_question_1.id, 'value_answer_id': q1_answer_2.id}),
                (0, 0, {'question_id': self.event_question_2.id, 'value_answer_id': q2_answer_1.id}),
                (0, 0, {'question_id': self.event_question_3.id, 'value_text_box': 'Free Text'})]}
        ])

    def test_process_attendees_form_no_tickets(self):
        """Check that registering with no ticket works."""
        event = self.env['event.event'].create({
            'name': 'Test Event',
            'event_type_id': self.event_type_questions.id,
            'date_begin': FieldsDatetime.to_string(datetime.today() + timedelta(days=1)),
            'date_end': FieldsDatetime.to_string(datetime.today() + timedelta(days=15)),
        })

        name_question, email_question = event.question_ids.filtered(
            lambda q: q.question_type in ('name', 'email'))

        form_details = {
            '1-name-%s' % name_question.id: 'Attendee Name',
            '1-email-%s' % email_question.id: 'attendee@example.com',
            '1-event_ticket_id': '0',
        }

        with MockRequest(self.env):
            registrations = WebsiteEventController()._process_attendees_form(event, form_details)

        self.assertEqual(len(registrations), 1)
        self.assertDictEqual(registrations[0], {
            'name': 'Attendee Name',
            'email': 'attendee@example.com',
            'event_ticket_id': False,
            'registration_answer_ids': [
                (0, 0, {'question_id': name_question.id, 'value_text_box': 'Attendee Name'}),
                (0, 0, {'question_id': email_question.id, 'value_text_box': 'attendee@example.com'})
            ]
        })
        self.assertTrue(registrations[0]['event_ticket_id'] is False,
                        f'Falsy string ids should be False, not {registrations[0]["event_ticket_id"]}')

    def test_process_attendees_form_closed_ticket(self):
        """ Tickets outside of their sales window cannot be registered from the
        website, even when their id is forged in the posted form. """
        event = self.env['event.event'].create({
            'name': 'Test Event',
            'event_type_id': self.event_type_questions.id,
            'date_begin': FieldsDatetime.to_string(datetime.today() + timedelta(days=1)),
            'date_end': FieldsDatetime.to_string(datetime.today() + timedelta(days=15)),
        })
        open_ticket, expired_ticket, not_launched_ticket = self.env['event.event.ticket'].create([{
            'name': 'On Sale',
            'event_id': event.id,
        }, {
            'name': 'Early Bird',
            'event_id': event.id,
            'end_sale_datetime': FieldsDatetime.to_string(datetime.today() - timedelta(days=1)),
        }, {
            'name': 'Late Bird',
            'event_id': event.id,
            'start_sale_datetime': FieldsDatetime.to_string(datetime.today() + timedelta(days=1)),
        }])
        name_question = event.question_ids.filtered(lambda q: q.question_type == 'name')

        def form_details(ticket):
            return {
                '1-name-%s' % name_question.id: 'Attendee Name',
                '1-event_ticket_id': str(ticket.id),
            }

        with MockRequest(self.env):
            registrations = WebsiteEventController()._process_attendees_form(event, form_details(open_ticket))
            self.assertEqual(registrations[0]['event_ticket_id'], open_ticket.id)

            for ticket in (expired_ticket, not_launched_ticket):
                with self.subTest(ticket=ticket.name), self.assertRaises(UserError):
                    WebsiteEventController()._process_attendees_form(event, form_details(ticket))

    def test_process_attendees_form_answers(self):
        """ Only the answers to the questions asked for the ticket of each attendee are kept, and a
        suggested answer must belong to its question, even when the posted form is forged. """
        event = self.env['event.event'].create({
            'name': 'Test Event',
            'event_type_id': self.event_type_questions.id,
            'date_begin': FieldsDatetime.to_string(datetime.today() + timedelta(days=1)),
            'date_end': FieldsDatetime.to_string(datetime.today() + timedelta(days=15)),
        })
        standard_ticket, vip_ticket = self.env['event.event.ticket'].create([
            {'name': 'Standard', 'event_id': event.id},
            {'name': 'VIP', 'event_id': event.id},
        ])
        vip_question = self.env['event.question'].create({
            'title': 'VIP Lounge',
            'question_type': 'simple_choice',
            'event_ids': [Command.set(event.ids)],
            'event_ticket_ids': [Command.set(vip_ticket.ids)],
            'answer_ids': [Command.create({'name': 'Yes'})],
        })
        vip_answer = vip_question.answer_ids
        q1_answer = self.event_question_1.answer_ids[0]

        form_details = {
            '1-event_ticket_id': str(standard_ticket.id),
            # Answer of another question
            '1-simple_choice-%s' % self.event_question_1.id: str(vip_answer.id),
            # Question not asked for the Standard ticket
            '1-simple_choice-%s' % vip_question.id: str(vip_answer.id),
            '2-event_ticket_id': str(vip_ticket.id),
            '2-simple_choice-%s' % self.event_question_1.id: str(q1_answer.id),
            '2-simple_choice-%s' % vip_question.id: str(vip_answer.id),
        }
        with MockRequest(self.env):
            registrations = WebsiteEventController()._process_attendees_form(event, form_details)

        self.assertEqual([registration['registration_answer_ids'] for registration in registrations], [
            [],
            [
                (0, 0, {'question_id': self.event_question_1.id, 'value_answer_id': q1_answer.id}),
                (0, 0, {'question_id': vip_question.id, 'value_answer_id': vip_answer.id}),
            ],
        ])

    def test_registration_answer_search(self):
        """ Test our custom name_search implementation in 'event.registration.answer'.
        We search on both the 'value_answer_id' and 'value_text_box' fields to allow users to easily
        filter registrations based on the selected answers of the attendees. """

        event = self.env['event.event'].create({
            'name': 'Test Event',
            'event_type_id': self.event_type_questions.id,
            'date_begin': FieldsDatetime.to_string(datetime.today() + timedelta(days=1)),
            'date_end': FieldsDatetime.to_string(datetime.today() + timedelta(days=15)),
        })

        [registration_1, registration_2, registration_3] = self.env['event.registration'].create([{
            'event_id': event.id,
            'partner_id': self.env.user.partner_id.id,
            'registration_answer_ids': [
                (0, 0, {
                    'question_id': self.event_question_1.id,
                    'value_answer_id': self.event_question_1.answer_ids[0].id,
                }),
            ]
        }, {
            'event_id': event.id,
            'partner_id': self.env.user.partner_id.id,
            'registration_answer_ids': [
                (0, 0, {
                    'question_id': self.event_question_1.id,
                    'value_answer_id': self.event_question_1.answer_ids[1].id,
                }),
                (0, 0, {
                    'question_id': self.event_question_3.id,
                    'value_text_box': "My Answer",
                }),
            ]
        }, {
            'event_id': event.id,
            'partner_id': self.env.user.partner_id.id,
            'registration_answer_ids': [
                (0, 0, {
                    'question_id': self.event_question_3.id,
                    'value_text_box': "Answer2",
                }),
            ]
        }])

        search_res = self.env['event.registration'].search([
            ('registration_answer_ids', 'ilike', 'Answer1')
        ])
        # should fetch "registration_1" because the answer to the first question is "Q1-Answer1"
        self.assertEqual(search_res, registration_1)

        search_res = self.env['event.registration'].search([
            ('registration_answer_ids', 'ilike', 'Answer2')
        ])
        # should fetch "registration_2" because the answer to the first question is "Q1-Answer2"
        # should fetch "registration_3" because the answer to the third question is "Answer2" (as free text)
        self.assertEqual(search_res, registration_2 | registration_3)

    @users('user_employee')
    def test_website_visibility_internal_user(self):
        """ Check website visibility value for an internal user """
        visible_events = self.env['event.event'].search([
            ('id', 'in', self.events_visibility_test.ids),
            ('is_visible_on_website', '=', True)])
        self.assertIn(self.event_public, visible_events)
        self.assertNotIn(self.event_link_only, visible_events)
        self.assertIn(self.event_logged_users, visible_events)

    @users('portal_test')
    def test_website_visibility_portal_user(self):
        """ Check website visibility value for a portal user """
        visible_events = self.env['event.event'].search([
            ('id', 'in', self.events_visibility_test.ids),
            ('is_visible_on_website', '=', True)])
        self.assertIn(self.event_public, visible_events)
        self.assertNotIn(self.event_link_only, visible_events)
        self.assertIn(self.event_logged_users, visible_events)

    @users('public_test')
    def test_website_visibility_public_user(self):
        """ Check website visibility value for public user """
        visible_events = self.env['event.event'].search([
            ('id', 'in', self.events_visibility_test.ids),
            ('is_visible_on_website', '=', True)])
        self.assertIn(self.event_public, visible_events)
        self.assertNotIn(self.event_link_only, visible_events)
        self.assertNotIn(self.event_logged_users, visible_events)

        # Check that a visitor can see event where he is participating
        website_visitor = self.env['website.visitor'].sudo().create({
            "name": 'Website Visitor',
            "access_token": 'c8d20bd006c3bf46b875451defb5991d'
        })
        self.env['event.registration'].sudo().create({
            'name': "Registration from visitor",
            'event_id': self.event_link_only.id,
            'visitor_id': website_visitor.id,
        })
        with self.mock_visitor_from_request(force_visitor=website_visitor):
            visible_events = self.env['event.event'].search([
                ('id', 'in', self.events_visibility_test.ids),
                ('is_visible_on_website', '=', True)])
            self.assertIn(self.event_public, visible_events)
            self.assertIn(self.event_link_only, visible_events, "Should now be visible because visitor is participating")
            self.assertNotIn(self.event_logged_users, visible_events)

    def test_jsonld_offer_url_on_other_website(self):
        # The offer gets the visited website's language prefix, so it needs its domain too
        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        website_2 = self.env['website'].create({
            'name': 'Website 2',
            'domain': 'https://site2.example',
            'language_ids': [Command.set((self.env.ref('base.lang_en') + lang_fr).ids)],
        })
        ticket = self.env['event.event.ticket'].create({'name': 'Standard', 'event_id': self.event_public.id})
        with MockRequest(self.env, website=website_2, context={'lang': 'fr_FR'}) as request:
            # Only this module's builder: price overrides (website_event_sale) need a pricelist the mock lacks
            offer = EventEvent._build_offer_jsonld_vals(self.event_public.with_env(request.env), ticket)
        self.assertEqual(offer['url'], f'https://site2.example/fr{self.event_public.website_url}/register')

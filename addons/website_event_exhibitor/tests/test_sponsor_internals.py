# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime
from freezegun import freeze_time
from lxml import html

from odoo.addons.website_event_exhibitor.tests.common import TestEventExhibitorCommon
from odoo.tests.common import HttpCase, tagged, users


class TestSponsorData(TestEventExhibitorCommon):

    @users('user_eventmanager')
    def test_event_date_computation(self):
        """ Test date computation. Pay attention that mocks returns UTC values, meaning
        we have to take into account Europe/Brussels offset (+2 in July) """
        with freeze_time(self.reference_now):
            event = self.env['event.event'].browse(self.event_0.id)
            sponsor = self.env['event.sponsor'].browse(self.sponsor_0.id)
            event.invalidate_model(['is_ongoing'])
            self.assertTrue(sponsor.is_in_opening_hours)
            self.assertTrue(event.is_ongoing)

        # After hour_from (9 > 8)
        with freeze_time(datetime(2020, 7, 6, 7, 0, 0)):
            event.invalidate_model(['is_ongoing'])
            sponsor.invalidate_model(['is_in_opening_hours'])
            self.assertTrue(sponsor.is_in_opening_hours)
            self.assertTrue(event.is_ongoing)

        # At hour_from (8 = 8)
        with freeze_time(datetime(2020, 7, 6, 6, 0, 0)):
            event.invalidate_model(['is_ongoing'])
            sponsor.invalidate_model(['is_in_opening_hours'])
            self.assertTrue(sponsor.is_in_opening_hours)
            self.assertTrue(event.is_ongoing)

        # Started but not opened (7h59 < 8)
        with freeze_time(datetime(2020, 7, 6, 5, 59, 59)):
            event.invalidate_model(['is_ongoing'])
            sponsor.invalidate_model(['is_in_opening_hours'])
            self.assertFalse(sponsor.is_in_opening_hours)
            self.assertTrue(event.is_ongoing)

        # Evening event is not in opening hours (20 > 18)
        with freeze_time(datetime(2020, 7, 6, 18, 0, 0)):
            event.invalidate_model(['is_ongoing'])
            sponsor.invalidate_model(['is_in_opening_hours'])
            self.assertFalse(sponsor.is_in_opening_hours)
            self.assertTrue(event.is_ongoing)

        # First day begins later
        with freeze_time(datetime(2020, 7, 5, 6, 30, 0)):
            event.invalidate_model(['is_ongoing'])
            sponsor.invalidate_model(['is_in_opening_hours'])
            self.assertFalse(sponsor.is_in_opening_hours)
            self.assertFalse(event.is_ongoing)

        # End day finished sooner
        with freeze_time(datetime(2020, 7, 7, 13, 0, 1)):
            event.invalidate_model(['is_ongoing'])
            sponsor.invalidate_model(['is_in_opening_hours'])
            self.assertFalse(sponsor.is_in_opening_hours)
            self.assertFalse(event.is_ongoing)

        # Use "00:00" as opening hours for sponsor -> should still work
        event.invalidate_model(fnames=['is_ongoing'])
        sponsor.hour_from = 0.0  # 0 -> 18

        # Inside opening hours (17 < 18)
        with freeze_time(datetime(2020, 7, 6, 15, 0, 1)):
            sponsor.invalidate_model(fnames=['is_in_opening_hours'])
            self.assertTrue(sponsor.is_in_opening_hours)

        # Outside opening hours (21 > 18)
        with freeze_time(datetime(2020, 7, 6, 19, 0, 1)):
            sponsor.invalidate_model(fnames=['is_in_opening_hours'])
            self.assertFalse(sponsor.is_in_opening_hours)

        # Use "00:00" as closing hours for sponsor -> should still work
        # (considered 'at midnight the next day')
        sponsor.hour_from = 10.0
        sponsor.hour_to = 0.0

        # Inside opening hours (11 > 10)
        with freeze_time(datetime(2020, 7, 6, 9, 0, 1)):
            sponsor.invalidate_model(fnames=['is_in_opening_hours'])
            self.assertTrue(sponsor.is_in_opening_hours)

        # Outside opening hours (7 < 10)
        with freeze_time(datetime(2020, 7, 6, 5, 0, 1)):
            sponsor.invalidate_model(fnames=['is_in_opening_hours'])
            self.assertFalse(sponsor.is_in_opening_hours)

    def test_sponsor_level_text_color(self):
        """ The badge text is white, or a shade of the badge color when it is too light. """
        for bg_color, text_color in [
            ('#000000', '#FFFFFF'), ('#5e76fe', '#FFFFFF'), ('#EE2D2D', '#FFFFFF'), ('#949494', '#FFFFFF'),
            ('#FFFFFF', '#666666'), ('#f4dc9d', '#62583f'), ('#61C36E', '#274e2c'), ('#959595', '#3c3c3c'),
            ('red', '#FFFFFF'),
        ]:
            with self.subTest(bg_color=bg_color):
                self.sponsor_type_0.bg_color = bg_color
                self.assertEqual(self.sponsor_type_0.text_color, text_color)

    def test_sponsor_level_website_title(self):
        """ The title styled from the website doesn't outlive the name it was written for. """
        level = self.sponsor_type_0
        level.website_title = '<h3><strong>Giga</strong></h3>'
        self.assertFalse(level.copy().website_title)
        level.sequence = 5
        self.assertTrue(level.website_title)
        level.name = 'TeraTop'
        self.assertFalse(level.website_title)


@tagged('post_install', '-at_install')
class TestSponsorLevelBadge(HttpCase, TestEventExhibitorCommon):

    def test_sponsor_level_badge(self):
        """ The level of the sponsors is shown as a badge, in the chosen color. """
        self.event_0.write({'is_published': True, 'website_menu': True, 'exhibitor_menu': True})
        self.sponsor_type_0.write({'bg_color': '#123456'})
        self.sponsor_0.write({'exhibitor_type': 'exhibitor', 'is_published': True})
        self.sponsor_0.copy({
            'is_published': True,
            'sponsor_type_id': self.env['event.sponsor.type'].create({'name': 'Partner'}).id,
        })
        style = '--badge-bg: #123456; --badge-color: #FFFFFF;'

        footer = html.fromstring(self.url_open(f'{self.event_0.website_url}/register').content)
        badges = footer.xpath("//a[contains(@class, 'o_wevent_sponsor_card')]//span[contains(@class, 'badge')]")
        self.assertEqual([badge.text for badge in badges], ['GigaTop', 'Partner'])
        self.assertIn(style, badges[0].get('style'))

        page = html.fromstring(self.url_open(self.sponsor_0.website_url).content)
        [badge] = page.xpath("//div[contains(@class, 'o_wesponsor_exhibitor_main')]//span[contains(@class, 'badge')]")
        self.assertEqual(badge.text, 'GigaTop')
        self.assertIn(style, badge.get('style'))
        [badge] = page.xpath("//ul[@id='collapse_exhibitor_aside']//span[contains(@class, 'badge')]")
        self.assertEqual(badge.text, 'Partner')

    def test_sponsor_layout_options(self):
        """ The sponsors at the bottom of the event pages follow the layout options. """
        self.event_0.write({'is_published': True, 'website_menu': True})
        self.sponsor_type_0.sequence = 2
        self.sponsor_0.write({'is_published': True, 'sequence': 1})
        self.sponsor_0.copy({
            'is_published': True,
            'sponsor_type_id': self.env['event.sponsor.type'].create({'name': 'TeraTop', 'sequence': 1}).id,
        })

        def get_sponsors():
            page = html.fromstring(self.url_open(f'{self.event_0.website_url}/register').content)
            return page.xpath("//div[contains(@class, 'o_wevent_sponsor_wrapper')]")[0]

        def toggle(*options, active=True):
            for option in options:
                self.env.ref(f'website_event_exhibitor.opt_event_sponsor_{option}').active = active

        sponsors = get_sponsors()
        self.assertTrue(sponsors.xpath(".//h2"))
        self.assertFalse(sponsors.xpath(".//h3"))
        self.assertEqual(len(sponsors.xpath(".//div[contains(@class, 'justify-content-center')]")), 1)
        self.assertEqual(len(sponsors.xpath(".//span[contains(@class, 'o_wevent_sponsor_name')]")), 2)
        self.assertEqual(len(sponsors.xpath(".//span[contains(@class, 'badge')]")), 2)

        toggle('width_full', 'group_by_level', 'size_lg', 'align_start')
        toggle('title', 'names', 'badges', active=False)
        sponsors = get_sponsors()
        self.assertIn('o_wevent_sponsor_lg', sponsors.get('class'))
        self.assertTrue(sponsors.xpath("./div[contains(@class, 'container-fluid')]"))
        self.assertEqual(sponsors.xpath(".//h3/text()"), ['TeraTop', 'GigaTop'])
        self.assertEqual(
            [len(group.xpath("./a")) for group in sponsors.xpath(".//div[contains(@class, 'justify-content-start')]")],
            [1, 1],
        )
        self.assertFalse(sponsors.xpath(".//h2"))
        self.assertFalse(sponsors.xpath(".//span[contains(@class, 'o_wevent_sponsor_name')]"))
        self.assertFalse(sponsors.xpath(".//span[contains(@class, 'badge')]"))

        # The title of a level can be styled from the page, by the users who can write on it.
        self.sponsor_type_0.website_title = '<h3><strong>Giga</strong></h3>'
        sponsors = get_sponsors()
        self.assertEqual(sponsors.xpath(".//h3//text()"), ['TeraTop', 'Giga'])
        self.assertEqual(len(sponsors.xpath(".//div[contains(@class, 'o_not_editable')]/h3")), 2)
        self.authenticate('admin', 'admin')
        self.assertFalse(get_sponsors().xpath(".//div[contains(@class, 'o_not_editable')]/h3"))

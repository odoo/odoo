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

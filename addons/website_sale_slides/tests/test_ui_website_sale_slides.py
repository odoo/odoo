# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from lxml import html

from odoo import fields, tests
from odoo.addons.website_slides.tests import test_ui_wslides


@tests.common.tagged('post_install', '-at_install')
class TestUiWebsiteSaleSlides(test_ui_wslides.TestUICommon):

    def setUp(self):
        super(TestUiWebsiteSaleSlides, self).setUp()
        self.course_product = self.env['product.product'].create({
            'name': "Course Product",
            'standard_price': 100,
            'list_price': 150,
            'type': 'service',
            'invoice_policy': 'order',
            'is_published': True,
        })

        self.channel.write({
            'enroll': 'payment',
            'product_id': self.course_product.id,
            'visibility': 'connected',
        })

        self.channel_partner_portal = self.env['slide.channel.partner'].create({
            'channel_id': self.channel.id,
            'partner_id': self.user_portal.partner_id.id,
            'member_status': 'invited',
            'last_invitation_date': fields.Datetime.now(),
        })
        self.portal_invite_url = self.channel_partner_portal.invitation_link

    def test_course_unpublished_product_public(self):
        def get_course_jsonld():
            res = self.url_open(self.channel.website_url)
            self.assertEqual(res.status_code, 200)
            jsonld = json.loads(html.fromstring(res.content).xpath('//script[@type="application/ld+json"]')[0].text)
            return next(node for node in jsonld['@graph'] if node['@type'] == 'Course')

        self.channel.visibility = 'public'
        self.course_product.is_published = False
        self.assertNotIn('offers', get_course_jsonld(), "A course that cannot be bought should have no offer")

        self.channel.enroll = 'public'
        self.assertEqual(get_course_jsonld()['offers']['price'], 0)

    def test_invited_on_payment_course_logged_connected(self):
        self.start_tour(self.portal_invite_url, 'invited_on_payment_course_logged', login='portal')

    def test_invited_on_payment_course_public_connected(self):
        self.start_tour(self.portal_invite_url, 'invited_on_payment_course_public', login=None)

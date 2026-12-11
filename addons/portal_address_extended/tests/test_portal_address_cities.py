# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import html

from odoo.tests import tagged

from odoo.addons.base.tests.common import HttpCaseWithUserPortal


@tagged('post_install', '-at_install')
class TestPortalAddressCities(HttpCaseWithUserPortal):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        country = cls.env.ref('base.cl')
        country.enforce_cities = True
        cls.state = cls.env['res.country.state'].create({
            'name': 'Test State', 'code': 'TST', 'country_id': country.id,
        })
        City = cls.env['res.city']
        cls.city = City.create({'name': 'Test City', 'state_id': cls.state.id, 'country_id': country.id})
        City.create({'name': 'Stateless City', 'country_id': country.id})
        cls.partner_portal.write({
            'country_id': country.id,
            'state_id': cls.state.id,
            'city_id': cls.city.id,
        })

    def test_state_info_matches_rendered_cities(self):
        """The cities fetched on state change are the ones rendered for that state."""
        self.authenticate('portal', 'portal')
        res = self.url_open('/my/account')
        city_select = html.fromstring(res.content).xpath('//select[@name="city_id"]')[0]
        rendered_city_ids = [int(value) for value in city_select.xpath('./option[@value!=""]/@value')]
        self.assertEqual(city_select.xpath('./option[@selected]/@value'), [str(self.city.id)])

        state_info = self.make_jsonrpc_request(f'/my/address/state_info/{self.state.id}')
        self.assertCountEqual([city['id'] for city in state_info['cities']], rendered_city_ids)

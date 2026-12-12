# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import html

from odoo.tests import tagged

from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website.controllers.main import Website
from odoo.addons.website_partnership.tests.test_search import PartnersSearchCommon


@tagged('post_install', '-at_install')
class TestPartnersSearchLocation(PartnersSearchCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.belgium = cls.env.ref('base.be')
        cls.france = cls.env.ref('base.fr')
        published_company = {'grade_id': cls.grade_gold.id, 'vat': "BE0477472701", 'is_published': True}
        cls.partner_be, cls.partner_fr, cls.partner_no_address = cls.env['res.partner'].create([{
            **published_company,
            'name': "Wombat Consulting",
            'street': "Rue de la Gare 1",
            'zip': "1300",
            'city': "Quokkaville",
            'country_id': cls.belgium.id,
            'website_description': "<p>Web agency.</p>",
        }, {
            **published_company,
            'name': "Koala Partners",
            'city': "Paris",
            'country_id': cls.france.id,
            'vat': "FR23334175221",
            'website_description': "<p>We organise trips to Quokkaville.</p>",
        }, {
            **published_company,
            'name': "Platypus Ltd",
        }])

    def test_autocomplete_shows_matching_location(self):
        """ The location is shown only when it holds the match """
        suggestions, __ = self._autocomplete("quokkaville", country_all=True)

        by_address = suggestions["Wombat Consulting"]
        self.assertIn('o_search_matching_text', by_address['location'])
        self.assertIn("Rue de la Gare 1, 1300 ", by_address['location'])
        self.assertFalse(by_address.get('description'), "The location match hides the description")

        by_description = suggestions["Koala Partners"]
        self.assertIn('o_search_matching_text', by_description['description'])
        rendered = self.make_jsonrpc_request('/website/snippet/autocomplete', {
            'search_type': 'partners',
            'term': "quokkaville",
            'limit': 20,
            'options': {'searchType': 'partners', 'country_all': True, 'renderTemplate': True},
        })['results']
        items = html.fromstring(f"<ul>{rendered}</ul>")
        location_xpath = "//li[.//h3[contains(., '%s')]]//*[hasclass('o_search_result_location')]"
        wombat_location = items.xpath(location_xpath % "Wombat Consulting")
        self.assertTrue(wombat_location, "The matching location is shown")
        self.assertTrue(wombat_location[0].xpath(".//*[hasclass('o_search_matching_text')]"))
        self.assertFalse(items.xpath(location_xpath % "Koala Partners"),
                         "The description match hides the location")

        slug = self.env['ir.http']._slug
        suggestions, __ = self._autocomplete("belgium", grade=slug(self.grade_gold), country_all=True)
        self.assertEqual({"Wombat Consulting"}, set(suggestions), "The country name is searched")
        self.assertIn('o_search_matching_text', suggestions["Wombat Consulting"]['location'])

        suggestions, __ = self._autocomplete("platypus")
        self.assertFalse(suggestions["Platypus Ltd"].get('location'))

    def test_autocomplete_country_scope(self):
        """ The selected country restricts the suggestions without any fallback """
        slug = self.env['ir.http']._slug
        suggestions, __ = self._autocomplete("quokkaville", country=slug(self.france))
        self.assertEqual({"Koala Partners"}, set(suggestions))

        germany = self.env.ref('base.de')
        suggestions, __ = self._autocomplete("quokkaville", country=slug(germany))
        self.assertFalse(suggestions, "Suggestions do not fall back on the other countries")

        page = self._open(f"/partners/country/{slug(germany)}?search=quokkaville")
        self.assertEqual({"Wombat Consulting", "Koala Partners"}, self._listed_partners(page),
                         "The list falls back on the other countries")
        self.assertTrue(page.xpath("//div[hasclass('alert-primary')]"))

    def test_autocomplete_geoip_country(self):
        """ Without a selected country, the visitor's country restricts the suggestions """
        controller = Website()
        for options, expected in (
            ({}, {"Wombat Consulting"}),
            ({'country_all': "True"}, {"Wombat Consulting", "Koala Partners"}),
        ):
            with MockRequest(self.env, website=self.env.ref('base.default_website'), country_code='BE'):
                response = controller.autocomplete(
                    search_type='partners', term="quokkaville", limit=20,
                    options={'searchType': 'partners', **options})
            names = {suggestion['name'].striptags() for suggestion in response['results']['res_partner']['data']}
            self.assertEqual(expected, names)

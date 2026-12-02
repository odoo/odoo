# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import tagged

from odoo.addons.website_partnership.tests.test_search import PartnersSearchCommon


@tagged('post_install', '-at_install')
class TestCustomersSearch(PartnersSearchCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.industry = cls.env['res.partner.industry'].create({'name': "Zorglub Construction"})
        cls.tag = cls.env['res.partner.tag'].create({'name': "Zorglub Retail"})
        published_customer = {'assigned_partner_id': cls.partner_gold.id, 'is_published': True}
        cls.customer_by_industry, cls.customer_by_description, cls.customer_by_name = cls.env['res.partner'].create([{
            **published_customer,
            'name': "Numbat Farms",
            'industry_id': cls.industry.id,
            'website_description': "<p>Organic farm.</p>",
            'website_tag_ids': [cls.tag.id],
        }, {
            **published_customer,
            'name': "Bilby Bakery",
            'website_description': "<p>The best zorglub bread.</p>",
        }, {
            **published_customer,
            'name': "Zorglub Shop",
            'website_tag_ids': [cls.tag.id],
        }])

    def test_autocomplete_matches_listing(self):
        """ The search bar suggests the customers listed once the search is submitted """
        suggestions, response = self._autocomplete("zorglub", search_type='customers')
        listed = self._listed_partners(self._open("/customers?search=zorglub"))
        self.assertEqual({"Numbat Farms", "Bilby Bakery", "Zorglub Shop"}, listed)
        self.assertEqual(listed, set(suggestions))
        self.assertEqual(len(listed), response['results_count'])

    def test_autocomplete_shows_matching_areas(self):
        """ The industry and the description are only shown when they hold the match """
        suggestions, __ = self._autocomplete("zorglub", search_type='customers')

        by_industry = suggestions["Numbat Farms"]
        self.assertIn('o_search_matching_text', by_industry['tags'])
        self.assertIn("Construction", by_industry['tags'])
        self.assertFalse(by_industry.get('description'))

        by_description = suggestions["Bilby Bakery"]
        self.assertFalse(by_description.get('tags'))
        self.assertIn('o_search_matching_text', by_description['description'])

        by_name = suggestions["Zorglub Shop"]
        self.assertIn('o_search_matching_text', by_name['name'])
        self.assertFalse(by_name.get('location'), "Customers have no location line")

        slug = self.env['ir.http']._slug
        self.assertEqual(f"/customers/{slug(self.customer_by_name)}", by_name['website_url'])

    def test_tag_filter(self):
        """ The selected tag restricts the suggestions and is kept by the search """
        slug = self.env['ir.http']._slug
        suggestions, __ = self._autocomplete("zorglub", search_type='customers', tag_id=slug(self.tag))
        self.assertEqual({"Numbat Farms", "Zorglub Shop"}, set(suggestions))

        page = self._open(f"/customers?tag_id={slug(self.tag)}")
        self.assertEqual(slug(self.tag), page.xpath("//form//input[@name='tag_id']")[0].get('value'))
        page = self._open(f"/customers?tag_id={slug(self.tag)}&search=zorglub")
        self.assertEqual(set(suggestions), self._listed_partners(page))

    def test_search_type_scope(self):
        """ Customers are only searched from the customers page and its search bar """
        customers = {"Numbat Farms", "Bilby Bakery", "Zorglub Shop"}
        suggestions, __ = self._autocomplete("zorglub", search_type='customers', searchType=None)
        self.assertFalse(suggestions, "Customers are only searched when the options ask for them")
        suggestions, __ = self._autocomplete("quokka", search_type='customers', searchType='partners')
        self.assertFalse(suggestions, "A mismatched searchType does not search the partners instead")

        page_text = self._open("/website/search/customers?search=zorglub").text_content()
        self.assertFalse({name for name in customers if name in page_text},
                         "The generic search page does not list customers")

    def test_pager_keeps_industry_slug(self):
        """ Pages after the first keep the industry slug the search bar reads its filter from """
        self.env['res.partner'].create([{
            'name': f"Pager Customer {index}",
            'assigned_partner_id': self.partner_gold.id,
            'industry_id': self.industry.id,
            'is_published': True,
        } for index in range(20)])
        slug = self.env['ir.http']._slug
        response = self.url_open(f"/customers/industry/{slug(self.industry)}")
        self.assertIn(f"/customers/industry/{slug(self.industry)}/page/2", response.text)

# Part of Odoo. See LICENSE file for full copyright and licensing details.

from lxml import html

from odoo.tests import HttpCase, tagged


class PartnersSearchCommon(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grade_gold, cls.grade_silver = cls.env['res.partner.grade'].create([
            {'name': "Zorglub Gold", 'sequence': 1},
            {'name': "Zorglub Silver", 'sequence': 2},
        ])
        # Partners are companies when they have a VAT, only companies are listed by default.
        published_company = {'grade_id': cls.grade_silver.id, 'vat': "BE0477472701", 'is_published': True}
        cls.partner_by_name, cls.partner_by_description, cls.partner_by_both = cls.env['res.partner'].create([{
            **published_company,
            'name': "Quokka Consulting",
            'website_description': "<p>We build websites.</p>",
        }, {
            **published_company,
            'name': "Acme Builders",
            'website_description': "<p>Friends of the <b>quokka</b> since 1990.</p>",
        }, {
            **published_company,
            'name': "Quokka Friends",
            'website_description': "<p>Every quokka is welcome.</p>",
        }])
        cls.partner_gold = cls.env['res.partner'].create({
            'name': "Wombat Gold",
            'grade_id': cls.grade_gold.id,
            'vat': "BE0477472701",
            'is_published': True,
        })

    def _autocomplete(self, term, search_type='partners', **options):
        """ Return the suggestions of the search bar by name, and the whole response.

        Like the search bar, the options repeat the search type unless `searchType` is given.
        """
        response = self.make_jsonrpc_request('/website/snippet/autocomplete', {
            'search_type': search_type,
            'term': term,
            'limit': 20,
            'max_nb_chars': 200,
            'options': {'allowFuzzy': True, 'searchType': search_type, **options},
        })
        suggestions = {
            html.fromstring(f"<div>{suggestion['name']}</div>").text_content().strip(): suggestion
            for group in response['results'].values()
            for suggestion in group['data']
        }
        return suggestions, response

    def _open(self, url):
        response = self.url_open(url)
        self.assertEqual(response.status_code, 200)
        return html.fromstring(response.content)

    def _listed_partners(self, page):
        return {title.text_content().strip() for title in page.xpath("//h5[hasclass('card-title')]")}


@tagged('post_install', '-at_install')
class TestPartnersSearch(PartnersSearchCommon):

    def test_selected_grade_kept_without_results(self):
        """ The selected grade stays selected when none of its partners match the search """
        slug = self.env['ir.http']._slug
        page = self._open(f"/partners/grade/{slug(self.grade_gold)}?search=quokka")

        self.assertFalse(self._listed_partners(page))
        dropdown = page.xpath("//div[@id='dropdown_grades_selection']")[0]
        self.assertEqual("Zorglub Gold", dropdown.xpath("./button")[0].text_content().strip())
        counts = {
            item.text.strip(): item.xpath(".//span[hasclass('badge')]")[0].text_content()
            for item in dropdown.xpath(".//a[hasclass('dropdown-item')]")
            if "Zorglub" in item.text_content()
        }
        self.assertEqual({"Zorglub Gold": "0", "Zorglub Silver": "3"}, counts)
        self.assertIn('checked', page.xpath(f"//input[@id='grade_{self.grade_gold.id}']")[0].attrib)

    def test_autocomplete_matches_listing(self):
        """ The search bar suggests the partners listed once the search is submitted """
        for term in ("quokka", "quokka friends welcome"):
            suggestions, response = self._autocomplete(term)
            listed = self._listed_partners(self._open(f"/partners?search={term}"))
            self.assertTrue(listed)
            self.assertEqual(listed, set(suggestions), f"Suggested and listed partners differ for {term!r}")
            self.assertEqual(len(listed), response['results_count'])

        slug = self.env['ir.http']._slug
        suggestions, __ = self._autocomplete("quokka", grade=slug(self.grade_gold))
        self.assertFalse(suggestions, "The selected grade restricts the suggestions")

    def test_autocomplete_shows_matching_areas(self):
        """ The description is only shown when it holds the match, highlighted """
        suggestions, __ = self._autocomplete("quokka")

        by_name = suggestions["Quokka Consulting"]
        self.assertIn('o_search_matching_text', by_name['name'])
        self.assertFalse(by_name.get('description'))

        by_description = suggestions["Acme Builders"]
        self.assertNotIn('o_search_matching_text', by_description['name'])
        self.assertIn('o_search_matching_text', by_description['description'])

        by_both = suggestions["Quokka Friends"]
        self.assertIn('o_search_matching_text', by_both['name'])
        self.assertFalse(by_both.get('description'), "The name match hides the description match")

    def test_fuzzy_search(self):
        """ A misspelled search suggests and lists the partners of the closest word """
        suggestions, response = self._autocomplete("quokak")
        self.assertEqual("quokka", response['fuzzy_search'])

        page = self._open("/partners?search=quokak")
        self.assertEqual(set(suggestions), self._listed_partners(page))
        notice = page.xpath("//div[hasclass('alert-warning')]")[0].text_content()
        self.assertIn("quokak", notice)
        self.assertIn("quokka", notice)
        self.assertEqual("quokak", page.xpath("//input[@name='search']")[0].get('value'))

    def test_autocomplete_link(self):
        """ Suggestions only lead to partner pages when the partners list links them """
        suggestions, __ = self._autocomplete("acme")
        self.assertEqual(self.partner_by_description.website_url, suggestions["Acme Builders"]['website_url'])

        self.env.ref('website_partnership.linked_partner_page_setting').active = False
        suggestions, __ = self._autocomplete("acme")
        self.assertEqual("/partners?search=Acme+Builders", suggestions["Acme Builders"]['website_url'])

    def test_search_type_scope(self):
        """ Partners are only searched from the partners page and its search bar """
        quokka_partners = {"Quokka Consulting", "Acme Builders", "Quokka Friends"}
        suggestions, __ = self._autocomplete("quokka", search_type='all')
        self.assertFalse(set(suggestions) & quokka_partners)
        self.assertNotIn('partners', self.env['website']._get_search_scopes())

        suggestions, __ = self._autocomplete("quokka", searchType=None)
        self.assertFalse(suggestions, "Partners are only searched when the options ask for them")

        page_text = self._open("/website/search/partners?search=quokka").text_content()
        self.assertFalse({name for name in quokka_partners if name in page_text},
                         "The generic search page does not list partners")

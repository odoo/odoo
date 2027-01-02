# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website_crm_partner_assign.controllers.main import WebsiteCrmPartnerAssign


@tagged('post_install', '-at_install')
class TestPartnerFilterSlug(TransactionCase):
    """ The grade and country filters on /partners must link to the localised
    slug (e.g. /grade/gold-4, /country/belgium-20), not the bare database id
    (/grade/4, /country/20).

    A bare id makes the <model> converter canonicalise the URL with one extra
    redirect on every filter click (GSC "Page with redirect"). The slug is what
    every other filter link in the module already emits. """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env.ref('base.default_website')
        cls.country = cls.env.ref('base.be')
        cls.grade = cls.env['res.partner.grade'].create({
            'name': 'Diamond',
            'website_published': True,
        })
        # is_company is computed from the VAT, so a vat is needed for the
        # partner to show up in the (companies-only) reseller listing.
        cls.env['res.partner'].create({
            'name': 'ACME Belgium',
            'vat': 'BE0477472701',
            'website_published': True,
            'grade_id': cls.grade.id,
            'country_id': cls.country.id,
        })

    def _render_partners_page(self):
        captured = {}
        with MockRequest(self.env, website=self.website) as mock_request:
            mock_request.render = lambda _, values, *a, **k: captured.update(values) or 'ok'
            WebsiteCrmPartnerAssign().partners()
            return self.env['ir.ui.view'].sudo()._render_template(
                'website_crm_partner_assign.index_content', captured)

    def test_country_filter_link_uses_slug(self):
        html = self._render_partners_page()
        country_slug = self.env['ir.http']._slug(self.country)
        self.assertIn(
            '/country/%s' % country_slug, html,
            "The country filter link must point to the localised slug.")
        self.assertNotRegex(
            html, r'/country/%d(?![-\d])' % self.country.id,
            "The country filter link must not emit the bare country id.")

    def test_grade_filter_link_uses_slug(self):
        html = self._render_partners_page()
        grade_slug = self.env['ir.http']._slug(self.grade)
        self.assertIn(
            '/grade/%s' % grade_slug, html,
            "The grade filter link must point to the localised slug.")
        self.assertNotRegex(
            html, r'/partners/grade/\d+(?![-\d])',
            "The grade filter link must not emit the bare grade id.")

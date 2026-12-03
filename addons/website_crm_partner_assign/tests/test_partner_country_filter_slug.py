# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website_crm_partner_assign.controllers.main import WebsiteCrmPartnerAssign


@tagged('post_install', '-at_install')
class TestPartnerCountryFilterSlug(TransactionCase):
    """ The country filter dropdown on /partners must link to the localised
    slug (e.g. /country/belgium-20), not the bare database id (/country/20).

    A bare id makes the ModelConverter canonicalise the URL with one extra
    redirect on every filter click (GSC "Page with redirect"). The slug is what
    every other country link in the module already emits. """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env.ref('base.default_website')
        cls.country = cls.env.ref('base.be')
        grade = cls.env['res.partner.grade'].create({
            'name': 'Gold',
            'website_published': True,
        })
        # is_company is computed from the VAT, so a vat is needed for the
        # partner to show up in the (companies-only) reseller listing.
        cls.env['res.partner'].create({
            'name': 'ACME Belgium',
            'vat': 'BE0477472701',
            'website_published': True,
            'grade_id': grade.id,
            'country_id': cls.country.id,
        })

    def test_country_filter_link_uses_slug(self):
        country_slug = self.env['ir.http']._slug(self.country)
        captured = {}
        with MockRequest(self.env, website=self.website) as mock_request:
            mock_request.render = lambda _, values, *a, **k: captured.update(values) or 'ok'
            WebsiteCrmPartnerAssign().partners()
            html = self.env['ir.ui.view'].sudo()._render_template(
                'website_crm_partner_assign.index_content', captured)

        self.assertIn(
            '/country/%s' % country_slug, html,
            "The country filter link must point to the localised slug.")
        self.assertNotRegex(
            html, r'/country/%d(?![-\d])' % self.country.id,
            "The country filter link must not emit the bare country id.")

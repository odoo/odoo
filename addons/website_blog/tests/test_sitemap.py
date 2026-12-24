# Part of Odoo. See LICENSE file for full copyright and licensing details.
import odoo.tests
from odoo.tests import HttpCase


@odoo.tests.common.tagged('post_install', '-at_install')
class TestSitemap(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # Set up a website in French
        cls.website = cls.env.ref('base.default_website')
        cls.lang_fr = cls.env['res.lang']._activate_lang('fr_FR')
        cls.website.language_ids = cls.env.ref('base.lang_en') + cls.lang_fr
        cls.website.default_lang_id = cls.env.ref('base.lang_en')

        # Load translations for testing
        cls.env['ir.module.module'].search([('name', '=', 'website_blog')])._update_translations(['fr_FR'])

        # Fetch the first blog post for testing
        cls.blog_post = cls.env['blog.post'].search([], limit=1)

    def test_feed_not_indexed(self):
        """Ensure search engines are neither sent to the feed nor allowed to list it."""
        blog = self.env['blog.blog'].create({'name': 'Feed Blog'})

        response = self.url_open(f'/blog/{blog.id}/feed')
        self.assertEqual(response.headers.get('X-Robots-Tag'), 'noindex')

        locs = [page['loc'] for page in self.website._enumerate_pages()]
        self.assertIn(f'/blog/feed-blog-{blog.id}', locs)
        self.assertNotIn(f'/blog/feed-blog-{blog.id}/feed', locs)

    def test_01_sitemap_language(self):
        """Ensure sitemap is in English even when navigating to the French version of the website."""

        # Navigate to the French version of the website. The prefix is `fr` only as
        # long as no other French variant is active: activating e.g. fr_BE while fr_FR
        # is inactive hands `fr` to fr_BE and leaves fr_FR with `fr_FR`.
        fr_prefix = self.lang_fr.url_code
        response = self.url_open("/fr_FR")
        self.assertTrue(f'/{fr_prefix}/contactus' in response.text, f"The French homepage should link to /{fr_prefix}/contactus")

        # Access the sitemap
        response = self.url_open("/sitemap.xml")

        # Ensure the sitemap content is still in English as it's the default language
        if self.blog_post:
            self.assertTrue(self.blog_post.website_url in response.text, f"The sitemap should contain the default language URL {self.blog_post.website_url}")

    def test_02_sitemap_language(self):
        """Ensure sitemap is in the default language"""

        # Set the default language to French
        self.website.default_lang_id = self.env['res.lang'].sudo()._activate_lang('fr_FR')

        # Access the sitemap
        response = self.url_open("/sitemap.xml")

        # Ensure the sitemap content is in French
        if self.blog_post:
            translated_url = self.blog_post.with_context(lang='fr_FR').website_url
            self.assertTrue(translated_url in response.text, f"The sitemap should contain the French URL {translated_url}")

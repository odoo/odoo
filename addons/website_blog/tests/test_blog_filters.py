# Part of Odoo. See LICENSE file for full copyright and licensing details.
from lxml import html

from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestBlogFilters(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref('website_blog.opt_sidebar_blog_index_archives').active = True
        cls.env.ref('website_blog.opt_sidebar_blog_index_tags').active = True

        # Two blogs, as /blog redirects to the blog when there is only one.
        cls.blog, _other_blog = cls.env['blog.blog'].create([{'name': 'First Blog'}, {'name': 'Second Blog'}])
        cls.tag_a, cls.tag_b = cls.env['blog.tag'].create([{'name': 'Tag A'}, {'name': 'Tag B'}])
        cls.env['blog.post'].create({
            'name': 'Tagged Post',
            'blog_id': cls.blog.id,
            'tag_ids': (cls.tag_a + cls.tag_b).ids,
            'is_published': True,
            'published_date': '2025-09-15 12:00:00',
        })
        slug = cls.env['ir.http']._slug
        cls.blog_slug, cls.a, cls.b = slug(cls.blog), slug(cls.tag_a), slug(cls.tag_b)
        cls.dates = 'date_begin=2025-09-01+00:00:00&date_end=2025-10-01+00:00:00'

    def _assert_redirect(self, url, expected_url):
        response = self.url_open(url, allow_redirects=False)
        self.assertEqual(response.status_code, 301, url)
        self.assertURLEqual(response.headers['Location'], expected_url)

    def test_get_redirects_to_first_tag(self):
        self._assert_redirect(f'/blog/tag/{self.a},{self.b}', f'/blog/tag/{self.a}')
        self._assert_redirect(f'/blog/tag/{self.a}?{self.dates}', f'/blog/tag/{self.a}')
        self._assert_redirect(
            f'/blog/{self.blog_slug}/tag/{self.a},{self.b}/page/2?{self.dates}',
            f'/blog/{self.blog_slug}/tag/{self.a}',
        )

    def test_filter_links(self):
        self.authenticate(None, None)

        # Crawlers follow the href of a link: it never combines filters.
        page = html.fromstring(self.url_open(f'/blog/tag/{self.a}?{self.dates}&search=Tagged').content)
        links = '//*[@id="o_wblog_posts_loop" or @id="o_wblog_sidebar"]//a'
        hrefs = ' '.join(page.xpath(f'{links}/@href'))
        data_posts = ' '.join(page.xpath(f'{links}/@data-post'))
        for link_filter in (f'{self.a},{self.b}', 'date_begin=', 'search='):
            self.assertNotIn(link_filter, hrefs)
            self.assertIn(link_filter, data_posts)

        # Visitors combine filters: a link sends them with POST, the search form with GET.
        url = f'/blog/tag/{self.a},{self.b}?{self.dates}'
        filter_link = self.url_open(url, data={'csrf_token': self.csrf_token()}, allow_redirects=False)
        search_form = self.url_open(f'{url}&search=', allow_redirects=False)
        # The Translate button of the editor also opens the page with GET.
        translate_button = self.url_open(f'{url}&edit_translations=1', allow_redirects=False)
        for response in (filter_link, search_form, translate_button):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.text.count('o_filter_tag'), 2)
            self.assertIn('calendar_today', response.text)

# Part of Odoo. See LICENSE file for full copyright and licensing details.
from lxml import html

from odoo import http
from odoo.tests import HttpCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestBlogFilters(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lang_fr = cls.env['res.lang']._activate_lang('fr_FR')
        cls.env['website'].get_current_website().language_ids += cls.lang_fr
        cls.env.ref('website_blog.opt_blog_sidebar_show').active = True

        # Two blogs, as /blog redirects to the blog when there is only one.
        cls.blog, _other_blog = cls.env['blog.blog'].create([{'name': 'First Blog'}, {'name': 'Second Blog'}])
        cls.tag_a, cls.tag_b = cls.env['blog.tag'].create([{'name': 'Tag A'}, {'name': 'Tag B'}])
        cls.post = cls.env['blog.post'].create({
            'name': 'Tagged Post',
            'blog_id': cls.blog.id,
            'tag_ids': (cls.tag_a + cls.tag_b).ids,
            'is_published': True,
            'post_date': '2025-09-15 12:00:00',
        })
        slug = cls.env['ir.http']._slug
        cls.blog_slug, cls.a, cls.b = slug(cls.blog), slug(cls.tag_a), slug(cls.tag_b)
        cls.dates = 'date_begin=2025-09-01+00:00:00&date_end=2025-10-01+00:00:00'

    def _assert_redirect(self, url, expected_url):
        response = self.url_open(url, allow_redirects=False)
        self.assertEqual(response.status_code, 301, url)
        self.assertURLEqual(response.headers['Location'], expected_url)

    def _get_links(self, url, attribute):
        tree = html.fromstring(self.url_open(url).content)
        return tree.xpath(f'//*[@id="o_wblog_posts_loop" or @id="o_wblog_sidebar"]//a/@{attribute}')

    def test_get_redirects_to_first_tag(self):
        self._assert_redirect(f'/blog/tag/{self.a},{self.b}', f'/blog/tag/{self.a}')
        self._assert_redirect(f'/blog/tag/{self.a}?{self.dates}', f'/blog/tag/{self.a}')
        self._assert_redirect(
            f'/blog/{self.blog_slug}/tag/{self.a},{self.b}/page/2?{self.dates}',
            f'/blog/{self.blog_slug}/tag/{self.a}',
        )

    def test_redirects_keep_language(self):
        self.tag_a.with_context(lang='fr_FR').name = 'Rubrique A'
        fr = self.lang_fr.url_code
        self._assert_redirect(f'/{fr}/blog/tag/{self.a},{self.b}', f'/{fr}/blog/tag/{self.a}')
        self._assert_redirect(f'/{fr}/blog/tag/{self.a}', f'/{fr}/blog/tag/rubrique-a-{self.tag_a.id}')

    def test_visitors_combine_filters(self):
        self.authenticate(None, None)
        url = f'/blog/tag/{self.a},{self.b}?{self.dates}'
        filter_link = self.url_open(url, data={'csrf_token': http.Request.csrf_token(self)}, allow_redirects=False)
        search_form = self.url_open(f'{url}&search=', allow_redirects=False)
        for response in (filter_link, search_form):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.text.count('o_filter_tag'), 2)
            self.assertIn('fa-calendar-o', response.text)

    def test_links_hide_filters_from_crawlers(self):
        for url, link_filter in (
            (f'/blog/tag/{self.a}', f'{self.a},{self.b}'),
            (f'/blog?{self.dates}', 'date_begin='),
            ('/blog?search=Tagged', 'search='),
        ):
            self.assertIn(link_filter, ' '.join(self._get_links(url, 'data-post')), url)
            self.assertNotIn(link_filter, ' '.join(self._get_links(url, 'href')), url)

    def test_old_dates_redirect_to_month(self):
        fr = self.lang_fr.url_code
        may = 'date_begin=2018-05-01+00%3A00%3A00&date_end=2018-06-01+00%3A00%3A00'
        for dates in (
            'date_begin=2018-04-30+22:00:00&date_end=2018-05-31+22:00:00',  # Brussels
            'date_begin=2018-05-01+05:00:00&date_end=2018-06-01+05:00:00',  # Chicago
            'date_begin=2018-05-10&date_end=2018-05-20',
        ):
            self._assert_redirect(f'/{fr}/blog/page/2?{dates}&search=a', f'/{fr}/blog/page/2?{may}&search=a')
        self.assertEqual(self.url_open(f'/{fr}/blog?{may}', allow_redirects=False).status_code, 200)

    def test_months_use_website_timezone(self):
        self.patch(self.registry['website'], '_get_tz', lambda website: 'Asia/Tokyo')
        self.post.post_date = '2025-09-30 15:00:00'  # October 1, 00:00 in Tokyo
        new_test_user(self.env, 'new_york', groups='base.group_portal', tz='America/New_York')
        self.authenticate('new_york', 'new_york')

        blog_page = html.fromstring(self.url_open(f'/blog/{self.blog_slug}').content)
        [october] = blog_page.xpath('//select[@name="archive"]/optgroup/option')
        self.assertEqual(october.text_content().split(), ['October', '2025'])
        october_page = self.url_open(october.get('value')).text
        self.assertIn('Tagged Post', october_page)
        self.assertIn('Oct 2025', october_page)
        self.assertNotIn('Tagged Post', self.url_open(f'/blog?{self.dates}').text)

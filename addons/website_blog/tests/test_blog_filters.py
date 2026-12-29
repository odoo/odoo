# Part of Odoo. See LICENSE file for full copyright and licensing details.
from lxml import html

from odoo.tests import HttpCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestBlogFilters(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lang_fr = cls.env['res.lang']._activate_lang('fr_FR')
        cls.env.ref('base.default_website').language_ids += cls.lang_fr
        cls.env.ref('website_blog.opt_sidebar_blog_index_archives').active = True
        cls.env.ref('website_blog.opt_sidebar_blog_index_tags').active = True

        # Two blogs, as /blog redirects to the blog when there is only one.
        cls.blog, _other_blog = cls.env['blog.blog'].create([{'name': 'First Blog'}, {'name': 'Second Blog'}])
        cls.tag_a, cls.tag_b = cls.env['blog.tag'].create([{'name': 'Tag A'}, {'name': 'Tag B'}])
        cls.post = cls.env['blog.post'].create({
            'name': 'Tagged Post',
            'blog_id': cls.blog.id,
            'tag_ids': (cls.tag_a + cls.tag_b).ids,
            'is_published': True,
            'published_date': '2025-09-15 12:00:00',
        })
        slug = cls.env['ir.http']._slug
        cls.blog_slug, cls.a, cls.b = slug(cls.blog), slug(cls.tag_a), slug(cls.tag_b)
        cls.september = 'month=2025-09'

    def _assert_redirect(self, url, expected_url):
        response = self.url_open(url, allow_redirects=False)
        self.assertEqual(response.status_code, 301, url)
        self.assertURLEqual(response.headers['Location'], expected_url)

    def test_get_redirects_to_first_tag(self):
        self._assert_redirect(f'/blog/tag/{self.a},{self.b}', f'/blog/tag/{self.a}')
        self._assert_redirect(f'/blog/tag/{self.a}?{self.september}', f'/blog/tag/{self.a}')
        self._assert_redirect(
            f'/blog/{self.blog_slug}/tag/{self.a}/page/2?date_begin=2025-09-01+00:00:00&date_end=2025-10-01+00:00:00',
            f'/blog/{self.blog_slug}/tag/{self.a}',
        )

    def test_filter_links(self):
        self.authenticate(None, None)

        # Crawlers follow the href of a link: it never combines filters.
        page = html.fromstring(self.url_open(f'/blog/tag/{self.a}?{self.september}&search=Tagged').content)
        links = '//*[@id="o_wblog_posts_loop" or @id="o_wblog_sidebar"]//a'
        hrefs = ' '.join(page.xpath(f'{links}/@href'))
        data_posts = ' '.join(page.xpath(f'{links}/@data-post'))
        for link_filter in (f'{self.a},{self.b}', 'month=', 'search='):
            self.assertNotIn(link_filter, hrefs)
            self.assertIn(link_filter, data_posts)

        # Visitors combine filters: a link sends them with POST, the search form with GET.
        url = f'/blog/tag/{self.a},{self.b}?{self.september}'
        filter_link = self.url_open(url, data={'csrf_token': self.csrf_token()}, allow_redirects=False)
        search_form = self.url_open(f'{url}&search=', allow_redirects=False)
        # The Translate button of the editor also opens the page with GET.
        translate_button = self.url_open(f'{url}&edit_translations=1', allow_redirects=False)
        for response in (filter_link, search_form, translate_button):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.text.count('o_filter_tag'), 2)
            self.assertIn('calendar_today', response.text)

    def test_old_dates_redirect_to_month(self):
        fr = self.lang_fr.url_code
        may = 'date_begin=2018-04-30+22:00:00&date_end=2018-05-31+22:00:00'  # in Brussels
        self._assert_redirect(f'/{fr}/blog/page/2?{may}&search=a', f'/{fr}/blog/page/2?month=2018-05&search=a')

    def test_invalid_month(self):
        for query in ('month=2025-13', 'month=2025-9', 'date_begin=abc&date_end=abc'):
            self.assertEqual(self.url_open(f'/blog?{query}').status_code, 404, query)
        # A month without posts is a normal page.
        self.assertEqual(self.url_open('/blog?month=2020-01').status_code, 200)

    def test_months_use_website_timezone(self):
        self.patch(self.registry['website'], '_get_tz', lambda website: 'Asia/Tokyo')
        self.post.published_date = '2025-09-30 15:00:00'  # October 1, 00:00 in Tokyo
        new_test_user(self.env, 'new_york', groups='base.group_portal', tz='America/New_York')
        self.authenticate('new_york', 'new_york')

        blog_page = html.fromstring(self.url_open(f'/blog/{self.blog_slug}').content)
        [october] = blog_page.xpath('//select[@name="archive"]/optgroup/option')
        self.assertEqual(october.text_content().split(), ['October', '2025'])
        october_page = self.url_open(october.get('value')).text
        self.assertIn('Tagged Post', october_page)
        self.assertIn('Oct 2025', october_page)
        self.assertNotIn('Tagged Post', self.url_open(f'/blog?{self.september}').text)

# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

import odoo.tests
from odoo.addons.website_blog.tests.common import TestWebsiteBlogCommon
from datetime import datetime, timedelta


@odoo.tests.tagged('post_install', '-at_install')
class TestWebsiteBlogUi(odoo.tests.HttpCase, TestWebsiteBlogCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        blog = cls.env['blog.blog'].create({
            "name": 'aaa Blog Test',
            "subtitle": 'Blog Test Subtitle',
            "cover_properties": """{"background-image": "url('/website_blog/static/src/img/blog_1.jpeg')", "resize_class": "o_record_has_cover o_half_screen_height", "opacity": "0.4"}""",
        })

        blog_tag = cls.env.ref('website_blog.blog_tag_2', raise_if_not_found=False)
        if not blog_tag:
            blog_tag = cls.env['blog.tag'].create({'name': 'adventure'})
        cls.env['blog.post'].create({
            "name": "Post Test",
            "subtitle": "Subtitle Test",
            "blog_id": blog.id,
            "author_id": cls.env.user.id,
            "tag_ids": [(4, blog_tag.id)],
            "is_published": True,
            "cover_properties": """{"background-image": "url('/website_blog/static/src/img/cover_1.jpg')", "resize_class": "o_record_has_cover o_half_screen_height", "opacity": "0"}""",
        })

    def test_admin(self):
        # Ensure at least two blogs exist for the step asking to select a blog
        self.env['blog.blog'].create({'name': 'Travel'})

        # Ensure at least one image exists for the step that chooses one
        self.env['ir.attachment'].create({
            'public': True,
            'type': 'url',
            'url': '/web/image/123/transparent.png',
            'name': 'transparent.png',
            'mimetype': 'image/png',
        })

        self.start_tour(self.env['website'].get_client_action_url('/'), 'blog', login='admin')

    def test_blog_post_tags(self):
        self.start_tour(self.env['website'].get_client_action_url('/blog'), 'blog_tags', login='admin')

    def test_autocomplete_with_date(self):
        self.env.ref('website_blog.opt_blog_sidebar_show').active = True
        self.env.ref('website_blog.opt_sidebar_blog_index_follow_us').active = False
        self.start_tour("/blog", 'blog_autocomplete_with_date')

    def test_avatar_comment(self):
        mail_message = self.env['mail.message'].create({
            'author_id': self.user_public.partner_id.id,
            'model': self.test_blog_post._name,
            'res_id': self.test_blog_post.id,
            'subtype_id': self.ref('mail.mt_comment'),
        })
        portal_message = mail_message.portal_message_format()
        response = self.url_open(portal_message[0]['author_avatar_url'])
        # Ensure that the avatar is visible
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get('Content-Type'), 'image/png')
        self.assertRegex(response.headers.get('Content-Disposition', ''), r'mail_message-\d+-author_avatar\.png')

    def test_sidebar_with_date_and_tag(self):
        Blog = self.env['blog.blog']
        Post = self.env['blog.post']

        Blog1 = Blog.create({'name': 'Nature'})
        Blog2 = Blog.create({'name': 'Space'})

        # Create first blog post (Feb 2025)
        blog_post_1 = Post.create({
            'name': 'First Blog Post',
            'blog_id': Blog1.id,
            'author_id': self.env.user.id,
            'is_published': True,
            'published_date': datetime(2025, 2, 10, 12, 0, 0),
        })

        # Create second blog post (Jan 2025)
        blog_post_2 = Post.create({
            'name': 'Second Blog Post',
            'blog_id': Blog2.id,
            'author_id': self.env.user.id,
            'is_published': True,
            'published_date': datetime(2025, 1, 15, 14, 30, 0),
        })

        self.env.ref("website_blog.opt_blog_sidebar_show").active = True
        self.env.ref("website_blog.opt_blog_post_sidebar").active = True
        self.start_tour("/blog", "blog_sidebar_with_date_and_tag", login="admin")

        blog_tag = self.env.ref('website_blog.blog_tag_5', raise_if_not_found=False)
        if not blog_tag:
            blog_tag = self.env['blog.tag'].create({'name': "discovery"})
        blog_post_1.write({'tag_ids': [(4, blog_tag.id)]})
        blog_post_2.write({'tag_ids': [(4, blog_tag.id)]})

        self.start_tour("/blog", "blog_tags_with_date", login="admin")

        # A website that edited its month list keeps its own copy, even after an
        # upgrade: with `oninput`, and without the class `post_link`.
        # The standard list is the same up to 19.0, but not in later versions.
        view = self.env.ref("website_blog.date_selector")
        old_select = '<select name="archive" oninput="location = this.value;" class="form-select">'
        view.arch = re.sub(r"<select [^>]*>", old_select, view.arch)
        self.start_tour("/blog", "blog_tags_with_date", login="admin")

    def test_blog_posts_dynamic_snippet_visibility(self):
        self.start_tour(self.env['website'].get_client_action_url('/'), 'blog_posts_dynamic_snippet_edit', login='admin')
        # Unpublish blog posts so the dynamic snippet can't show content.
        blog_posts = self.env['blog.post'].search([])
        blog_posts.write({'website_published': False})
        self.start_tour(self.env['website'].get_client_action_url('/'), 'blog_posts_dynamic_snippet_empty', login='admin')
        # Compatibility with old snippets only with the `o_dynamic_empty` class.
        homepage_view = self.env['ir.ui.view'].search([
            ('website_id', '=', self.env.ref('website.default_website').id),
            ('key', '=', 'website.homepage'),
        ])
        homepage_view_arch_old = homepage_view.arch_db.replace('s_dynamic_empty', 'o_dynamic_empty').replace('o_dynamic_snippet_empty', '')
        homepage_view.write({'arch': homepage_view_arch_old})
        self.start_tour(self.env['website'].get_client_action_url('/'), 'blog_posts_dynamic_snippet_empty', login='admin')
        blog_posts.write({'website_published': True})
        self.start_tour(self.env['website'].get_client_action_url('/'), 'blog_posts_dynamic_snippet_visible', login='admin')
        # Compatibility with old but edited snippets (having `o_dynamic_empty` & `o_dynamic_snippet_empty` classes).
        homepage_view_arch_old_edited = homepage_view.arch_db.replace('o_dynamic_empty', 'o_dynamic_empty o_dynamic_snippet_empty')
        homepage_view.write({'arch': homepage_view_arch_old_edited})
        self.start_tour(self.env['website'].get_client_action_url('/'), 'blog_posts_dynamic_snippet_visible', login='admin')
        blog_posts.write({'website_published': False})
        self.start_tour(self.env['website'].get_client_action_url('/'), 'blog_posts_dynamic_snippet_empty', login='admin')

    def test_blog_feed_only_lists_published_posts(self):
        blog = self.env['blog.blog'].create({'name': 'Feed Blog'})
        now = datetime.now()
        self.env['blog.post'].create([{
            'name': 'Past Post',
            'blog_id': blog.id,
            'is_published': True,
            'post_date': now - timedelta(days=1),
        }, {
            'name': 'Future Post',
            'blog_id': blog.id,
            'is_published': True,
            'post_date': now + timedelta(days=1),
        }])

        res = self.url_open(f'/blog/{blog.id}/feed')
        self.assertIn('Past Post', res.text)
        self.assertNotIn('Future Post', res.text)

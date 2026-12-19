# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json

from werkzeug.exceptions import NotFound
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import users, HttpCase, tagged
from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website_blog.controllers.main import WebsiteBlog
from odoo.addons.website_blog.tests.common import TestWebsiteBlogCommon
from odoo.addons.mail.controllers.thread import ThreadController


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestWebsiteBlogFlow(TestWebsiteBlogCommon):
    def setUp(self):
        super(TestWebsiteBlogFlow, self).setUp()
        group_portal = self.env.ref('base.group_portal')
        self.user_portal = self.env['res.users'].with_context({'no_reset_password': True}).create({
            'name': 'Dorian Portal',
            'login': 'portal_user',
            'email': 'portal_user@example.com',
            'notification_type': 'email',
            'group_ids': [(6, 0, [group_portal.id])]
        })
        self.test_blog_post_unpublished = self.env['blog.post'].create({
            'name': 'Unpublished Post',
            'blog_id': self.test_blog.id,
            'is_published': False,
        })

    def _get_listed_posts_count(self):
        website = self.env['website'].get_current_website()
        with MockRequest(self.env, website=website):
            values = WebsiteBlog()._prepare_blog_values(self.test_blog, blog=self.test_blog, page=1)
        return len(values['posts'])

    def test_website_blog_followers(self):
        """ Test the flow of followers and notifications for blogs. Intended
        flow :

         - people subscribe to a blog
         - when creating a new post, nobody except the creator follows it
         - people subscribed to the blog does not receive comments on posts
         - when published, a notification is sent to all blog followers
         - if someone subscribe to the post or comment it, it become follower
           and receive notification for future comments. """

        # Create a new blog, subscribe the employee to the blog
        self.assertIn(
            self.user_blogmanager.partner_id, self.test_blog.message_partner_ids,
            'website_blog: blog create should be in the blog followers')
        self.test_blog.message_subscribe([self.user_employee.partner_id.id, self.user_public.partner_id.id])

        # Create a new post, blog followers should not follow the post
        self.assertNotIn(
            self.user_employee.partner_id, self.test_blog_post.message_partner_ids,
            'website_blog: subscribing to a blog should not subscribe to its posts')
        self.assertNotIn(
            self.user_public.partner_id, self.test_blog_post.message_partner_ids,
            'website_blog: subscribing to a blog should not subscribe to its posts')

        # Publish the blog post at a future date
        self.test_blog_post.write({"website_published": False, "publish_on": '2050-01-01 00:00:00', "published_date": False})

        publish_message = next((m for m in self.test_blog_post.blog_id.message_ids if m.subtype_id.id == self.ref('website_blog.mt_blog_blog_published')), None)
        self.assertTrue(
            not publish_message or publish_message.notified_partner_ids != (self.user_employee.partner_id | self.user_public.partner_id),
            'website_blog: people following a blog should not be notified of a post that will be published in the future')

        # Publish the blog post now
        self.test_blog_post.write({"website_published": True, "publish_on": False, "published_date": False})

        # Check publish message has been sent to blog followers
        publish_message = next((m for m in self.test_blog_post.blog_id.message_ids if m.subtype_id.id == self.ref('website_blog.mt_blog_blog_published')), None)
        self.assertTrue(publish_message)
        self.assertEqual(
            publish_message.notified_partner_ids,
            self.user_employee.partner_id | self.user_public.partner_id,
            'website_blog: people following a blog should be notified of a published post')

        # Armand posts a message -> becomes follower
        self.test_blog_post.with_user(self.user_employee).message_post(
            body='Armande BlogUser Commented',
            message_type='comment',
            author_id=self.user_employee.partner_id.id,
            subtype_xmlid='mail.mt_comment',
        )
        self.assertIn(
            self.user_employee.partner_id, self.test_blog_post.message_partner_ids,
            'website_blog: people commenting a post should follow it afterwards')

    @users('cedric', 'portal_user')
    def test_blog_post_comment_permissions(self):
        """ Test that public and portal users are prevented from posting comments via RPC
        when comments are disabled in the website editor options. """
        def post_comment(body):
            ThreadController().mail_message_post(
                "blog.post",
                self.test_blog_post.id,
                {
                    "body": f"<p>{body}</p>",
                    "message_type": "comment",
                    "subtype_xmlid": "mail.mt_comment",
                },
            )
            return self.env['mail.message'].search([
                ('model', '=', 'blog.post'),
                ('res_id', '=', self.test_blog_post.id),
                ('body', "=", f'<p>{body}</p>'),
            ])

        opt_blog_post_comment_view = self.env.ref('website_blog.opt_blog_post_comment').sudo()
        opt_blog_post_comment_view.active = False
        with MockRequest(self.env):
            with self.assertRaises(NotFound):
                post_comment("UNAUTHENTICATED_BOT_SPAM_TEST")
            opt_blog_post_comment_view.active = True
            self.assertTrue(post_comment("ALLOWED_PUBLIC_COMMENT"))

    @users('portal_user')
    def test_blog_comment(self):
        """Test comment on blog post with attachment."""
        self.env.ref('website_blog.opt_blog_post_comment').sudo().active = True
        attachment = self.env['ir.attachment'].sudo().create({
            'name': 'some_attachment.pdf',
            'res_model': 'mail.compose.message',
            'raw': b'test',
            'type': 'binary',
        })

        with MockRequest(self.env):
            ThreadController().mail_message_post(
                "blog.post",
                self.test_blog_post.id,
                {
                    "body": "Test message blog post",
                    "attachment_ids": [attachment.id],
                    "attachment_tokens": [attachment._get_ownership_token()],
                },
            )

        self.assertTrue(self.env['mail.message'].sudo().search(
            [('model', '=', 'blog.post'), ('attachment_ids', 'in', attachment.ids)]))

        second_attachment = self.env['ir.attachment'].sudo().create({
            'name': 'some_attachment.pdf',
            'res_model': 'mail.compose.message',
            'raw': b'test',
            'type': 'binary',
        })

        with self.assertRaises(UserError), MockRequest(self.env):
            ThreadController().mail_message_post(
                "blog.post",
                self.test_blog_post.id,
                {
                    "body": "Test message blog post",
                    "attachment_ids": [second_attachment.id],
                    "attachment_tokens": ["wrong_token"],
                },
            )

        self.assertFalse(self.env['mail.message'].sudo().search(
            [('model', '=', 'blog.post'), ('attachment_ids', 'in', second_attachment.ids)]))

    def test_website_blog_teaser_content(self):
        """ Make sure that the content of the post is correctly rendered in
            proper plain text. """

        self.test_blog_post.content = "<h2>Test Content</h2>"

        self.assertEqual(self.test_blog_post.teaser, "Test Content...")

    def test_website_blog_content_sanitize(self):
        """ Blog managers can save website snippets in the content but not
            executable code, which is reserved to users allowed to bypass the
            sanitization (e.g. website designers). """
        user_designer = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Jimbo Designer',
            'login': 'jimbo',
            'email': 'jimbo.designer@example.com',
            'group_ids': [(6, 0, [
                self.ref('base.group_user'),
                self.ref('website_blog.group_website_blog_manager'),
                self.ref('website.group_website_designer'),
            ])],
        })
        snippet = (
            '<section class="s_accordion" data-snippet="s_accordion" data-name="Accordion">'
            '<button class="accordion-button" type="button" data-bs-toggle="collapse" '
            'data-bs-target="#acc_1" aria-expanded="true" aria-controls="acc_1">Title</button>'
            '<div id="acc_1" class="accordion-collapse collapse show"><p>Body</p></div>'
            '</section>'
        )
        dangerous_script = '<script>alert("Looks like the joke\'s on us!");</script>'
        for record in (self.test_blog_post, self.test_blog):
            # keep snippets saved by a blog manager
            record.with_user(self.user_blogmanager).content = snippet
            for attribute in ('data-snippet="s_accordion"', 'data-bs-target="#acc_1"', 'aria-controls="acc_1"'):
                self.assertIn(attribute, record.content)

            # content with snippets remains editable by a blog manager
            record.with_user(user_designer).content = snippet
            record.with_user(self.user_blogmanager).content = snippet + '<p>More</p>'
            self.assertIn('data-bs-target="#acc_1"', record.content)

            # scripts are stripped for blog managers
            record.with_user(self.user_blogmanager).content = snippet + dangerous_script
            self.assertNotIn('<script', record.content)

            # scripts are kept for designers, and the field is then locked for blog managers
            record.with_user(user_designer).content = dangerous_script
            self.assertIn('<script', record.content)
            with self.assertRaises(UserError):
                record.with_user(self.user_blogmanager).content = snippet

    @users('admin', 'bastien')
    def test_unpublished_posts_visible_to_blog_editors(self):
        self.assertFalse(self.user_blogmanager.has_group('website.group_website_designer'))
        self.assertEqual(self._get_listed_posts_count(), 2)

    @users('armande', 'public')
    def test_unpublished_posts_hidden_from_others(self):
        self.assertFalse(self.user_employee.has_groups(
            'website.group_website_designer,website_blog.group_website_blog_manager'))
        self.assertEqual(self._get_listed_posts_count(), 1)


@tagged('-at_install', 'post_install')
class TestWebsiteBlogTranslationFlow(HttpCase, TestWebsiteBlogCommon):
    
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.parseltongue = cls.env['res.lang'].create({
            'name': 'Parseltongue',
            'code': 'pa_GB',
            'iso_code': 'pa_GB',
            'url_code': 'pa_GB',
        })
        cls.env["base.language.install"].create({
            'overwrite': True,
            'lang_ids': [(6, 0, [cls.parseltongue.id])],
        }).lang_install()
        cls.headers = {"Content-Type": "application/json"}

    def test_teaser_manual(self):
        blog_post_parseltongue = self.test_blog_post.with_context(lang=self.parseltongue.code)

        # No manual teaser, ensure everything works as expected in multi langs
        self.test_blog_post.content = "English Content"
        self.test_blog_post.update_field_translations('content', {
            self.parseltongue.code: {
                "English Content": "Parseltongue Content",
            }
        })
        self.assertEqual(self.test_blog_post.teaser, "English Content...")
        self.assertEqual(blog_post_parseltongue.teaser, "Parseltongue Content...")
        self.assertFalse(self.test_blog_post.teaser_manual)
        self.assertFalse(blog_post_parseltongue.teaser_manual)

        # Manual teaser in translation but not in main lang
        blog_post_parseltongue.teaser = "Parseltongue Teaser Manual"
        self.assertEqual(self.test_blog_post.teaser, "English Content...")
        self.assertEqual(blog_post_parseltongue.teaser, "Parseltongue Teaser Manual")
        self.assertFalse(self.test_blog_post.teaser_manual)
        self.assertEqual(blog_post_parseltongue.teaser_manual, "Parseltongue Teaser Manual")

        # Manual teaser in both langs
        self.test_blog_post.teaser = "English Teaser Manual"
        self.assertEqual(self.test_blog_post.teaser, "English Teaser Manual")
        self.assertEqual(blog_post_parseltongue.teaser, "Parseltongue Teaser Manual")
        self.assertEqual(self.test_blog_post.teaser_manual, "English Teaser Manual")
        self.assertEqual(blog_post_parseltongue.teaser_manual, "Parseltongue Teaser Manual")

        # Empty manual teaser in translation, english one should remain
        blog_post_parseltongue.teaser = ""
        self.assertEqual(self.test_blog_post.teaser, "English Teaser Manual")
        self.assertEqual(blog_post_parseltongue.teaser, "Parseltongue Content...", "Should fallback again to content")
        self.assertEqual(self.test_blog_post.teaser_manual, "English Teaser Manual")
        self.assertFalse(blog_post_parseltongue.teaser_manual, "Should have been emptied")

        # Modifying content should be reflected in teaser if not manually set
        blog_post_parseltongue.content = "New Parseltongue Content"
        self.assertEqual(self.test_blog_post.teaser, "English Teaser Manual")
        self.assertEqual(blog_post_parseltongue.teaser, "New Parseltongue Content...", "Should still fallback to content")
        self.assertEqual(self.test_blog_post.teaser_manual, "English Teaser Manual")
        self.assertFalse(blog_post_parseltongue.teaser_manual, "Should still be empty")

    def test_update_field_translation(self):
        """Test updating the translated text when default lang isn't en_US"""
        self.authenticate('admin', 'admin')

        # Setup
        br_lang = self.env['res.lang']._activate_lang('pt_BR')
        en_lang = self.env['res.lang']._activate_lang('en_US')
        
        website = self.env['website'].browse(1)
        website.language_ids += br_lang
        website.default_lang_id = br_lang

        blog_post = self.env['blog.post'].with_context(lang=br_lang.code).create({
            'name':'Test Blog',
            'content':'Todos os blogs', 
        })
        # sha256 encoding of 'Todos os blogs'
        sha = 'c10cb3d9aeec6fe03ed86f24efb262c65ed9de7e9263db1605e3196c343de7a3'

        # Ensure that initial translations for 'en_US' and 'pt_BR' are different
        blog_post.update_field_translations('content', {
            en_lang.code: {'Todos os blogs' : 'All blogs'}
        })
        self.assertEqual('Todos os blogs', blog_post.with_context(lang=br_lang.code).content)
        self.assertEqual('All blogs', blog_post.with_context(lang=en_lang.code).content)
        
        # Test updating translation
        payload = self.build_rpc_payload({
            'model': blog_post._name,
            'record_id': blog_post.id,
            'field_name': 'content',
            'translations': {en_lang.code: {sha: 'Updated blogs'}},
        })
        self.url_open('/website/field/translation/update', data=json.dumps(payload), headers=self.headers)
        self.assertEqual('Todos os blogs', blog_post.with_context(lang=br_lang.code).content)
        self.assertEqual('Updated blogs', blog_post.with_context(lang=en_lang.code).content)

    def test_url_with_falsy_value(self):
        """Test that accessing a tag without id in the url does not crash."""
        blog = self.env['blog.blog'].create({'name': 'Test Blog'})
        blog_tag = self.env['blog.tag'].create({'name': 'demo'})
        self.env['blog.post'].create({
            'name': 'Test Blog Post',
            'blog_id': blog.id,
            'tag_ids': [(6, 0, [blog_tag.id])],
            'author_id': self.env.user.id,
            'is_published': True,
        })
        response = self.url_open('/blog/tag/demo')
        self.assertEqual(response.status_code, 200)

    def test_cannot_delete_field_used_in_website_blog(self):
        self.partner_model = self.env['ir.model'].search([('model', '=', 'res.partner')])
        self.test_field = self.env['ir.model.fields'].create({
            'name': 'x_test_field',
            'model_id': self.partner_model.id,
            'ttype': 'char',
            'field_description': 'test',
        })
        self.env['blog.post'].create({
            'name': 'Test Blog',
            'content': f'''
                <form data-model_name="res.partner">
                    <input name="{self.test_field.name}">
                </form>
            ''',
        })
        with self.assertRaisesRegex(ValidationError, f"The field '{self.test_field.name}' cannot be deleted because it is referenced in a website view."):
            self.test_field.unlink()

        self.assertTrue(self.test_field.exists())

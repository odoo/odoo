# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http
from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website_forum.controllers.website_forum import WebsiteForum
from odoo.addons.website_forum.tests.common import KARMA, TestForumCommon
from odoo.exceptions import AccessError
from odoo.tests.common import HttpCase
from odoo.tools import mute_logger


class TestForumController(TestForumCommon, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._activate_multi_website()
        cls.minimum_karma_allowing_to_post = KARMA['ask']
        cls.forums = cls.env['forum.forum'].create([{
            'name': f'Forum {idx + 2}',
            'karma_ask': cls.minimum_karma_allowing_to_post,
            'website_id': website.id,
        } for idx, website in enumerate(
            (cls.base_website, cls.base_website, cls.base_website, cls.website_2, cls.website_2))])
        cls.forum_1, cls.forum_2, cls.forum_3, cls.forum_1_website_2, cls.forum_2_website_2 = cls.forums
        cls.controller = WebsiteForum()

    def _get_my_other_forums(self, forum):
        """ Get user other forums limited to the forums of the test (self.forums). """
        return self.forums & self.controller._prepare_user_values(forum=forum).get('my_other_forums')

    def add_french_localization_to_forum(self):
        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        self.base_website.language_ids = self.env.ref('base.lang_en') + lang_fr
        self.forum.with_context(lang='fr_FR').name = 'Super forum'

    def forum_post(self, user, forum):
        return self.env['forum.post'].with_user(user).create({
            'content': 'A post ...',
            'forum_id': forum.id,
            'name': 'Post...',
        })

    def test_prepare_user_values_my_other_forum(self):
        """ Test user other forums values (my_other_forums) in various contexts. """
        employee_2_forum_2_post = self.forum_post(self.user_employee_2, self.forum_2)
        employee_2_website_2_forum_2_post = self.forum_post(self.user_employee_2, self.forum_2_website_2)
        for user in (self.user_admin, self.user_employee, self.user_portal, self.user_public):
            with self.with_user(user.login), MockRequest(self.env, website=self.base_website):
                self.assertFalse(self._get_my_other_forums(self.forum_1))
                self.assertFalse(self._get_my_other_forums(None))
                self.assertFalse(self._get_my_other_forums(True))
                if user != self.user_public:
                    self.env.user.karma = self.minimum_karma_allowing_to_post
                    # Like a post on forum 2 and verify that forum 2 is now in "my other forum"
                    employee_2_forum_2_post.favourite_ids += self.env.user
                    self.assertEqual(self._get_my_other_forums(self.forum_1), self.forum_2)
                    self.assertFalse(self._get_my_other_forums(self.forum_2))
                    # Check similarly with posting and also checking that we don't see forum of website 2
                    self.forum_post(self.env.user, self.forum_3)
                    self.forum_post(self.env.user, self.forum_1_website_2)
                    self.assertEqual(self._get_my_other_forums(self.forum_1), self.forum_2 + self.forum_3)
                    self.assertEqual(self._get_my_other_forums(self.forum_2), self.forum_3)
                    self.assertEqual(self._get_my_other_forums(self.forum_3), self.forum_2)
            with self.with_user(user.login), MockRequest(self.env, website=self.website_2):
                self.assertFalse(self._get_my_other_forums(None))
                self.assertFalse(self._get_my_other_forums(True))
                if user != self.user_public:
                    self.assertFalse(self._get_my_other_forums(self.forum_1_website_2))
                    self.assertEqual(self._get_my_other_forums(self.forum_2_website_2), self.forum_1_website_2)
                    employee_2_website_2_forum_2_post.favourite_ids += self.env.user
                    self.assertEqual(self._get_my_other_forums(self.forum_1_website_2), self.forum_2_website_2)

    @mute_logger('odoo.http')
    def test_post_comment_without_subscribed_partner_read_rights(self):
        """ Test restricted portal user comments properly notify subscribers. """
        self.forum_1.write({
            'karma_answer': KARMA['ans'],
            'karma_comment_own': KARMA['com_own'],
            'karma_comment_all': KARMA['com_all'],
        })
        self.user_employee.karma = KARMA['com_all']
        self.user_portal.karma = 0
        with self.assertRaises(AccessError):
            self.user_employee.partner_id.with_user(self.user_portal).check_access('read')

        forum_slug = self.env['ir.http']._slug(self.forum_1)
        forum_post = self.forum_post(self.user_employee, self.forum_1)
        # user_employee: follows the question and the answer (because he's the author)
        # user_employee_2: follows the question only
        forum_post.sudo().message_subscribe((self.user_employee | self.user_employee_2).partner_id.ids)
        forum_answer = self.env['forum.post'].with_user(self.user_employee).create({
            'name': 'This is an answer',
            'forum_id': self.forum_1.id,
            'parent_id': forum_post.id,
        })
        forum_answer_slug = self.env['ir.http']._slug(forum_answer)

        self.authenticate(self.user_portal.login, self.user_portal.login)
        data = {
            'post_id': forum_answer.id,
            'comment': 'Answer comment by the portal user',
            'csrf_token': http.Request.csrf_token(self),
        }
        res = self.url_open(
            f'/forum/{forum_slug}/post/{forum_answer_slug}/comment',
            data=data,
            allow_redirects=False,
        )
        self.assertEqual(res.status_code, 403)

        self.user_portal.karma = KARMA['com_all']
        res = self.url_open(
            f'/forum/{forum_slug}/post/{forum_answer_slug}/comment',
            data=data,
            allow_redirects=False,
        )
        self.assertEqual(res.status_code, 303)
        message = forum_answer.message_ids.filtered(lambda message: message.message_type == 'comment')
        self.assertEqual(message.author_id, self.user_portal.partner_id)
        self.assertEqual(message.notification_ids.res_partner_id, self.user_employee.partner_id | self.user_employee_2.partner_id)

    def test_answer_url_redirects_to_localized_question(self):
        """ Answers have no page of their own: their URL is the question's one,
        with an anchor on the answer. Former answer URLs (using the answer's own
        slug) must redirect there in a single hop, keeping the visitor's
        language."""
        self.add_french_localization_to_forum()

        slug = self.env['ir.http']._slug
        forum_slug = slug(self.forum)
        forum_slug_fr = slug(self.forum.with_context(lang='fr_FR'))

        self.assertNotEqual(forum_slug, forum_slug_fr)
        self.assertEqual(
            self.answer.website_url,
            f'/forum/{forum_slug}/{slug(self.post)}#answer-{self.answer.id}',
        )

        for old_url, expected_location in [
            (
                f'/forum/{forum_slug}/{slug(self.answer)}',
                f'/forum/{forum_slug}/{slug(self.post)}#answer-{self.answer.id}',
            ),
            (
                f'/fr/forum/{forum_slug}/{slug(self.answer)}',
                f'/fr/forum/{forum_slug_fr}/{slug(self.post)}#answer-{self.answer.id}',
            ),
            (
                f'/fr/forum/{forum_slug_fr}/{slug(self.answer)}',
                f'/fr/forum/{forum_slug_fr}/{slug(self.post)}#answer-{self.answer.id}',
            ),
        ]:
            with self.subTest(old_url=old_url):
                res = self.url_open(old_url, allow_redirects=False)
                self.assertEqual(res.status_code, 301)
                self.assertURLEqual(res.headers['Location'], expected_location)

    def test_legacy_question_url_redirects_to_localized_question(self):
        """ Pre-v14 question URLs (/forum/<forum>/question/<question>) must
        redirect to the question page in a single hop, keeping the visitor's
        language. """
        self.add_french_localization_to_forum()

        slug = self.env['ir.http']._slug
        forum_slug = slug(self.forum)
        forum_slug_fr = slug(self.forum.with_context(lang='fr_FR'))
        self.assertNotEqual(forum_slug, forum_slug_fr)

        for old_url, expected_location in [
            (
                f'/forum/{forum_slug}/question/{slug(self.post)}',
                f'/forum/{forum_slug}/{slug(self.post)}',
            ),
            (
                f'/fr/forum/{forum_slug_fr}/question/{slug(self.post)}',
                f'/fr/forum/{forum_slug_fr}/{slug(self.post)}',
            ),
        ]:
            with self.subTest(old_url=old_url):
                res = self.url_open(old_url, allow_redirects=False)
                self.assertEqual(res.status_code, 301)
                self.assertURLEqual(res.headers['Location'], expected_location)

    def test_mail_view_redirects_to_post_url(self):
        """Email notifications must redirect to the answer on its question
        page in a single hop. """
        for post in (self.post, self.answer):
            with self.subTest(post=post.name):
                res = self.url_open(f'/mail/view?model=forum.post&res_id={post.id}', allow_redirects=False)
                self.assertEqual(res.status_code, 303)
                self.assertURLEqual(res.headers['Location'], post.website_url)

        self.add_french_localization_to_forum()
        self.opener.cookies.set('frontend_lang', 'fr_FR')
        slug = self.env['ir.http']._slug
        forum_slug_fr = slug(self.forum.with_context(lang='fr_FR'))
        for post, expected_location in [
            (self.post, f'/fr/forum/{forum_slug_fr}/{slug(self.post)}'),
            (self.answer, f'/fr/forum/{forum_slug_fr}/{slug(self.post)}#answer-{self.answer.id}'),
        ]:
            with self.subTest(post=post.name, lang='fr_FR'):
                res = self.url_open(f'/mail/view?model=forum.post&res_id={post.id}', allow_redirects=False)
                self.assertEqual(res.status_code, 303)
                self.assertURLEqual(res.headers['Location'], expected_location)

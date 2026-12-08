# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from lxml import html

from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website.tests.common import set_url_code
from odoo.addons.website_forum.controllers.website_forum import WebsiteForum
from odoo.tests import tagged

from odoo.addons.website_forum.tests.common import KARMA, TestForumCommon
from odoo.exceptions import AccessError
from odoo.tests.common import HttpCase
from odoo.tools import mute_logger


class TestForumController(TestForumCommon, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        set_url_code(cls.env.ref('base.lang_fr'))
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

    def forum_post(self, env, user, forum):
        return env['forum.post'].with_user(user).create({
            'content': 'A post ...',
            'forum_id': forum.id,
            'name': 'Post...',
        })

    def test_prepare_user_values_my_other_forum(self):
        """ Test user other forums values (my_other_forums) in various contexts. """
        employee_2_forum_2_post = self.forum_post(self.env, self.user_employee_2, self.forum_2)
        employee_2_website_2_forum_2_post = self.forum_post(self.env, self.user_employee_2, self.forum_2_website_2)
        for user in (self.user_admin, self.user_employee, self.user_portal, self.user_public):
            with self.with_user(user.login), MockRequest(self.env, website=self.base_website) as request:
                forum_1 = self.forum_1.with_env(request.env)
                forum_2 = self.forum_2.with_env(request.env)
                forum_3 = self.forum_3.with_env(request.env)

                forum_1_website_2 = self.forum_1_website_2.with_env(request.env)
                self.assertFalse(self._get_my_other_forums(forum_1))
                self.assertFalse(self._get_my_other_forums(None))
                self.assertFalse(self._get_my_other_forums(True))
                if user != self.user_public:
                    self.env.user.karma = self.minimum_karma_allowing_to_post
                    # Like a post on forum 2 and verify that forum 2 is now in "my other forum"
                    karma = self.env.user.karma
                    employee_2_forum_2_post.with_user(self.env.user).user_favourite = True
                    self.assertEqual(self.env.user.karma, karma)
                    self.assertIn(self.env.user, employee_2_forum_2_post.sudo().favourite_ids)
                    self.assertEqual(self._get_my_other_forums(self.forum_1), self.forum_2)
                    self.assertFalse(self._get_my_other_forums(self.forum_2))
                    # Check similarly with posting and also checking that we don't see forum of website 2
                    self.forum_post(request.env, self.env.user, forum_3)
                    self.forum_post(request.env, self.env.user, forum_1_website_2)
                    self.assertEqual(self._get_my_other_forums(forum_1), forum_2 + forum_3)
                    self.assertEqual(self._get_my_other_forums(forum_2), forum_3)
                    self.assertEqual(self._get_my_other_forums(forum_3), forum_2)
            with self.with_user(user.login), MockRequest(self.env, website=self.website_2) as request:
                self.assertFalse(self._get_my_other_forums(None))
                self.assertFalse(self._get_my_other_forums(True))
                if user != self.user_public:
                    self.assertFalse(self._get_my_other_forums(self.forum_1_website_2))
                    self.assertEqual(self._get_my_other_forums(self.forum_2_website_2), self.forum_1_website_2)
                    employee_2_website_2_forum_2_post.with_user(self.env.user).user_favourite = True
                    self.assertIn(self.env.user, employee_2_website_2_forum_2_post.sudo().favourite_ids)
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
        forum_post = self.forum_post(self.env, self.user_employee, self.forum_1)
        forum_post.with_user(self.user_employee).is_follower = True
        forum_answer = self.env['forum.post'].with_user(self.user_employee).create({
            'name': 'This is an answer',
            'forum_id': self.forum_1.id,
            'parent_id': forum_post.id,
        })
        forum_answer.with_user(self.user_employee).is_follower = True
        forum_answer_slug = self.env['ir.http']._slug(forum_answer)

        self.authenticate(self.user_portal.login, self.user_portal.login)
        data = {
            'post_id': forum_answer.id,
            'comment': 'Answer comment by the portal user',
            'csrf_token': self.csrf_token(),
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

    def test_forum_index_jsonld_lists_displayed_questions(self):
        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        self.base_website.language_ids = self.env.ref('base.lang_en') + lang_fr
        self.user_employee_2.karma = KARMA['post']
        self.env['forum.post'].with_user(self.user_employee_2).create([{
            'name': f'Question {idx}',
            'content': 'Content',
            'forum_id': self.forum.id,
        } for idx in range(WebsiteForum._post_per_page + 1)])
        # Active, but hidden from the public user: its author has no karma
        self.user_employee.karma = KARMA['post']
        hidden_question = self.env['forum.post'].with_user(self.user_employee).create({
            'name': 'Hidden question',
            'content': 'Content',
            'forum_id': self.forum.id,
        })
        self.user_employee.karma = 0

        forum_slug = self.env['ir.http']._slug(self.forum)
        res = self.url_open(f'/fr/forum/{forum_slug}')
        res.raise_for_status()
        root = html.fromstring(res.content)
        jsonld = json.loads(root.xpath('//script[@type="application/ld+json"]')[0].text)
        collection_page = next(node for node in jsonld['@graph'] if node['@type'] == 'CollectionPage')
        items = collection_page['mainEntity']['itemListElement']
        self.assertEqual(len(items), WebsiteForum._post_per_page)
        self.assertNotIn(hidden_question.name, [item['name'] for item in items])
        for item in items:
            self.assertTrue(item['url'].startswith(f'{self.base_url()}/fr/forum/'))

    def test_answer_url_redirects_to_localized_question(self):
        """ Answers have no page of their own: their URL is the question's one,
        with an anchor on the answer. Former answer URLs (using the answer's own
        slug) must redirect there in a single hop, keeping the visitor's language
        (they used to drop it, causing a second redirect to the default one). """
        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        self.base_website.language_ids = self.env.ref('base.lang_en') + lang_fr
        self.forum.with_context(lang='fr_FR').name = 'Super forum'

        user = self.user_employee_2
        user.karma = KARMA['post']
        question = self.env['forum.post'].with_user(user).create({
            'name': 'Here a good question',
            'content': 'How?',
            'forum_id': self.forum.id,
        })
        answer = self.env['forum.post'].with_user(user).create({
            'name': 'Here is an even greater answer',
            'content': '42',
            'forum_id': self.forum.id,
            'parent_id': question.id,
        })
        slug = self.env['ir.http']._slug
        forum_slug = slug(self.forum)
        forum_slug_fr = slug(self.forum.with_context(lang='fr_FR'))
        self.assertNotEqual(forum_slug, forum_slug_fr)

        self.assertEqual(
            answer.website_url,
            f'/forum/{forum_slug}/{slug(question)}#answer-{answer.id}',
        )

        for old_url, expected_location in [
            (
                f'/forum/{forum_slug}/{slug(answer)}',
                f'/forum/{forum_slug}/{slug(question)}#answer-{answer.id}',
            ),
            (
                f'/fr/forum/{forum_slug_fr}/{slug(answer)}',
                f'/fr/forum/{forum_slug_fr}/{slug(question)}#answer-{answer.id}',
            ),
        ]:
            with self.subTest(old_url=old_url):
                res = self.url_open(old_url, allow_redirects=False)
                self.assertEqual(res.status_code, 301)
                self.assertURLEqual(res.headers['Location'], expected_location)

    def test_legacy_question_url_redirects_to_localized_question(self):
        """ Pre-v14 question URLs (/forum/<forum>/question/<question>) must
        redirect to the question page in a single hop, keeping the visitor's
        language (they used to drop it, causing a second redirect to the
        default one). """
        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        self.base_website.language_ids = self.env.ref('base.lang_en') + lang_fr
        self.forum.with_context(lang='fr_FR').name = 'Super forum'

        user = self.user_employee_2
        user.karma = KARMA['post']
        question = self.env['forum.post'].with_user(user).create({
            'name': 'Here a good question',
            'content': 'How?',
            'forum_id': self.forum.id,
        })
        slug = self.env['ir.http']._slug
        forum_slug = slug(self.forum)
        forum_slug_fr = slug(self.forum.with_context(lang='fr_FR'))
        self.assertNotEqual(forum_slug, forum_slug_fr)

        for old_url, expected_location in [
            (
                f'/forum/{forum_slug}/question/{slug(question)}',
                f'/forum/{forum_slug}/{slug(question)}',
            ),
            (
                f'/fr/forum/{forum_slug_fr}/question/{slug(question)}',
                f'/fr/forum/{forum_slug_fr}/{slug(question)}',
            ),
        ]:
            with self.subTest(old_url=old_url):
                res = self.url_open(old_url, allow_redirects=False)
                self.assertEqual(res.status_code, 301)
                self.assertURLEqual(res.headers['Location'], expected_location)

    def test_question_page_jsonld_answer_urls(self):
        """ Answers' JSON-LD `url` must point there (with an anchor on the answer), and
        their `@id` must derive from the question URL like the other `@id` of the page. """
        user = self.user_employee_2
        user.karma = KARMA['post']
        question = self.env['forum.post'].with_user(user).create({
            'name': 'Here a good question',
            'content': 'How?',
            'forum_id': self.forum.id,
        })
        answer = self.env['forum.post'].with_user(user).create({
            'name': 'Here is an even greater answer',
            'content': '42',
            'forum_id': self.forum.id,
            'parent_id': question.id,
        })
        slug = self.env['ir.http']._slug
        question_url = f'{self.base_url()}/forum/{slug(self.forum)}/{slug(question)}'

        for mode, page_type, get_reply, reply_type in [
            ('questions', 'QAPage', lambda node: node['mainEntity']['suggestedAnswer'][0], 'answer'),
            ('discussions', 'DiscussionForumPosting', lambda node: node['comment'][0], 'comment'),
        ]:
            with self.subTest(mode=mode):
                self.forum.mode = mode
                res = self.url_open(question_url)
                res.raise_for_status()
                root = html.fromstring(res.content)
                jsonld = json.loads(root.xpath('//script[@type="application/ld+json"]')[0].text)
                page_node = next(node for node in jsonld['@graph'] if node['@type'] == page_type)
                reply = get_reply(page_node)
                self.assertEqual(reply['url'], f'{question_url}#answer-{answer.id}')
                self.assertEqual(reply['@id'], f'{question_url}/#{reply_type}-{answer.id}')

    def test_profile_page_post_links(self):
        """ Links to forum posts from the profile page (answers and votes tabs)
        must be the canonical URL of the post: answers link to their question
        page, with an anchor on the answer. They used to link to the answer's
        own URL with a trailing slash before the anchor, which search engines
        crawl without the anchor, leading to redirects. """
        self.user_admin.karma = KARMA['upv']
        self.user_employee_2.karma = KARMA['post']
        question = self.env['forum.post'].with_user(self.user_employee_2).create({
            'name': 'Here a good question',
            'content': 'How?',
            'forum_id': self.forum.id,
        })
        other_answer, admin_answer = (
            self.env['forum.post'].with_user(user).create({
                'name': 'Here is an even greater answer',
                'content': '42',
                'forum_id': self.forum.id,
                'parent_id': question.id,
            }) for user in (self.user_employee_2, self.user_admin)
        )
        self.env['forum.post.vote'].with_user(self.user_admin).create([
            {'post_id': post.id, 'vote': '1'} for post in (question, other_answer)
        ])

        self.authenticate('admin', 'admin')
        res = self.url_open(f'/profile/user/{self.user_admin.id}')
        res.raise_for_status()
        hrefs = set(html.fromstring(res.content).xpath('//a[contains(@href, "/forum/")]/@href'))

        question_url = f'/forum/{self.env["ir.http"]._slug(self.forum)}/{self.env["ir.http"]._slug(question)}'
        expected_urls = {
            question_url,  # vote on the question
            f'{question_url}#answer-{other_answer.id}',  # vote on an answer
            f'{question_url}#answer-{admin_answer.id}',  # own answer
        }
        self.assertLessEqual(expected_urls, hrefs)
        for href in hrefs:
            self.assertNotIn('/#', href)

    def test_mark_as_offensive_redirects_to_localized_answer(self):
        """ Marking an answer as offensive must redirect to the answer on its
        question page, in the moderator's language, in a single hop. """
        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        self.base_website.language_ids = self.env.ref('base.lang_en') + lang_fr
        self.forum.with_context(lang='fr_FR').name = 'Super forum'
        self.user_admin.karma = KARMA['moderate']

        slug = self.env['ir.http']._slug
        forum_slug_fr = slug(self.forum.with_context(lang='fr_FR'))
        self.assertNotEqual(slug(self.forum), forum_slug_fr)

        self.authenticate('admin', 'admin')
        res = self.url_open(
            f'/fr/forum/{forum_slug_fr}/post/{slug(self.answer)}/mark_as_offensive',
            data={
                'reason_id': self.env.ref('website_forum.reason_8').id,
                'csrf_token': self.csrf_token(),
            },
            allow_redirects=False,
        )
        self.assertEqual(res.status_code, 303)
        self.assertURLEqual(
            res.headers['Location'],
            f'/fr/forum/{forum_slug_fr}/{slug(self.post)}#answer-{self.answer.id}',
        )
        self.assertEqual(self.answer.state, 'offensive')

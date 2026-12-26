# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from lxml import html

from odoo import fields
from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website.tests.common import set_url_code
from odoo.addons.website_forum.controllers.website_forum import WebsiteForum
from odoo.tests import tagged

from odoo.addons.website_forum.tests.common import KARMA, TestForumCommon
from odoo.exceptions import AccessError
from odoo.tests.common import HttpCase, JsonRpcException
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

    def test_question_page_answer_authors(self):
        """The question page tells apart the comments of the users who answered."""
        self.forum_1.mode = 'discussions'
        self.user_employee.karma = KARMA['ans']
        question = self.forum_post(self.env, self.user_admin, self.forum_1)
        Post = self.env['forum.post']
        admin_answer = Post.with_user(self.user_admin).create({
            'name': 'Admin answer', 'forum_id': self.forum_1.id, 'parent_id': question.id,
        })
        Post.with_user(self.user_employee).create({
            'name': 'Employee answer', 'forum_id': self.forum_1.id, 'parent_id': question.id,
        })
        Comment = self.env['forum.post.comment']
        answerer_comment = Comment.with_user(self.user_employee).create({
            'post_id': question.id, 'body': 'Comment by an answerer',
        })
        other_comment = Comment.with_user(self.user_employee_2).create({
            'post_id': question.id, 'body': 'Comment by someone else',
        })

        self.authenticate('admin', 'admin')
        res = self.url_open(question.website_url)
        self.assertEqual(res.status_code, 200)
        root = html.fromstring(res.content)
        convert_actions = root.xpath('//form[contains(@action, "/convert_to_answer")]/@action')
        self.assertEqual(len(convert_actions), 1)
        self.assertTrue(convert_actions[0].endswith(
            f'/comment/{self.env["ir.http"]._slug(other_comment)}/convert_to_answer'))
        self.assertNotIn(f'/comment/{self.env["ir.http"]._slug(answerer_comment)}/', convert_actions[0])
        self.assertEqual(root.xpath('//a[contains(., "View my answer")]/@href'),
                         [f'#answer-{admin_answer.id}'])

        res = self.url_open(
            f'/forum/{self.env["ir.http"]._slug(self.forum_1)}'
            f'/question/{self.env["ir.http"]._slug(question)}/edit_answer',
            allow_redirects=False,
        )
        self.assertEqual(res.status_code, 303)
        self.assertTrue(res.headers['Location'].endswith(
            f'/post/{self.env["ir.http"]._slug(admin_answer)}/edit'))

    def _create_answers(self, question, count):
        now = fields.Datetime.now()
        return self.env['forum.post'].create([{
            'name': f'Answer {i}',
            'forum_id': question.forum_id.id,
            'parent_id': question.id,
            'last_activity_date': fields.Datetime.subtract(now, minutes=i + 1),
        } for i in range(count)])

    def _get_displayed_answers(self, url, expected_status=200):
        res = self.url_open(url)
        self.assertEqual(res.status_code, expected_status)
        root = html.fromstring(res.content)
        answer_ids = [int(anchor_id.removeprefix('answer-'))
                      for anchor_id in root.xpath('//a[starts-with(@id, "answer-")]/@id')]
        return self.env['forum.post'].browse(answer_ids), root

    def test_question_page_answers_pagination(self):
        self.forum_1.mode = 'discussions'
        question = self.forum_post(self.env, self.user_admin, self.forum_1)
        answers = self._create_answers(question, 45)
        answers[30].is_correct = True
        ordered_answers = answers[30] | answers[:30] | answers[31:]
        page_size = WebsiteForum._answer_per_page

        displayed, root = self._get_displayed_answers(question.website_url)
        self.assertEqual(displayed, ordered_answers[:page_size])
        self.assertIn(f'{question.website_url}/page/2', root.xpath('//ul[hasclass("pagination")]//a/@href'))

        displayed, root = self._get_displayed_answers(f'{question.website_url}/page/2')
        self.assertEqual(displayed, ordered_answers[page_size:2 * page_size])
        self.assertEqual(root.xpath('//link[@rel="canonical"]/@href'),
                         [f'{self.base_url()}{question.website_url}/page/2'])

        displayed, _root = self._get_displayed_answers(f'{question.website_url}/page/3')
        self.assertEqual(displayed, ordered_answers[2 * page_size:])

        self._get_displayed_answers(f'{question.website_url}/page/4', expected_status=404)

    def test_question_page_answers_pagination_flagged(self):
        """Flagged answers are only shown, and counted in the pages, for moderators."""
        self.forum_1.mode = 'discussions'
        question = self.forum_post(self.env, self.user_admin, self.forum_1)
        answers = self._create_answers(question, 22)
        answers[:3].state = 'flagged'
        page_size = WebsiteForum._answer_per_page

        displayed, root = self._get_displayed_answers(question.website_url)
        self.assertEqual(displayed, answers[3:3 + page_size])
        self.assertFalse(root.xpath('//ul[hasclass("pagination")]'))
        self._get_displayed_answers(f'{question.website_url}/page/2', expected_status=404)

        self.authenticate('admin', 'admin')
        displayed, _root = self._get_displayed_answers(question.website_url)
        self.assertEqual(displayed, answers[:page_size])
        displayed, _root = self._get_displayed_answers(f'{question.website_url}/page/2')
        self.assertEqual(displayed, answers[page_size:])

    def _assert_answer_redirect(self, answer, expected_path):
        res = self.url_open(answer.website_url, allow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res.headers['Location'].endswith(f'{expected_path}#answer-{answer.id}'),
                        res.headers['Location'])

    def test_answer_url_redirects_to_its_page(self):
        self.forum_1.mode = 'discussions'
        question = self.forum_post(self.env, self.user_admin, self.forum_1)
        answers = self._create_answers(question, 45)

        self._assert_answer_redirect(answers[0], question.website_url)
        self._assert_answer_redirect(answers[19], question.website_url)
        self._assert_answer_redirect(answers[20], f'{question.website_url}/page/2')
        self._assert_answer_redirect(answers[44], f'{question.website_url}/page/3')

    def test_answer_url_redirects_to_its_page_flagged(self):
        """Flagged answers only count in the position of an answer for moderators."""
        self.forum_1.mode = 'discussions'
        question = self.forum_post(self.env, self.user_admin, self.forum_1)
        answers = self._create_answers(question, 22)
        answers[:3].state = 'flagged'

        self._assert_answer_redirect(answers[21], question.website_url)
        self.authenticate('admin', 'admin')
        self._assert_answer_redirect(answers[21], f'{question.website_url}/page/2')

    def test_view_my_answer_on_another_page(self):
        self.forum_1.mode = 'discussions'
        question = self.forum_post(self.env, self.user_employee_2, self.forum_1)
        self._create_answers(question, WebsiteForum._answer_per_page)
        admin_answer = self.env['forum.post'].with_user(self.user_admin).create({
            'name': 'Admin answer',
            'forum_id': self.forum_1.id,
            'parent_id': question.id,
            'last_activity_date': fields.Datetime.subtract(fields.Datetime.now(), days=1),
        })

        self.authenticate('admin', 'admin')
        _displayed, root = self._get_displayed_answers(question.website_url)
        self.assertEqual(root.xpath('//a[contains(., "View my answer")]/@href'), [admin_answer.website_url])
        _displayed, root = self._get_displayed_answers(f'{question.website_url}/page/2')
        self.assertEqual(root.xpath('//a[contains(., "View my answer")]/@href'), [f'#answer-{admin_answer.id}'])

    def test_answer_url_route(self):
        self.forum_1.mode = 'discussions'
        question, other_question = (
            self.forum_post(self.env, self.user_admin, self.forum_1) for _i in range(2))
        answers = self._create_answers(question, 45)
        other_answer = self._create_answers(other_question, 1)
        answers[44].state = 'flagged'
        route = f'/forum/{self.forum_1.id}/{question.id}/answer_url'

        self.assertEqual(self.make_jsonrpc_request(route, {'answer_id': answers[43].id}),
                         f'{question.website_url}/page/3#answer-{answers[43].id}')
        self.assertFalse(self.make_jsonrpc_request(route, {'answer_id': other_answer.id}))
        self.assertFalse(self.make_jsonrpc_request(route, {'answer_id': answers[44].id}))

        question.state = 'pending'
        with self.assertRaises(JsonRpcException), mute_logger('odoo.http'):
            self.make_jsonrpc_request(route, {'answer_id': answers[43].id})

        self.authenticate('admin', 'admin')
        self.assertEqual(self.make_jsonrpc_request(route, {'answer_id': answers[44].id}),
                         f'{question.website_url}/page/3#answer-{answers[44].id}')

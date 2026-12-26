# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import lxml
from datetime import datetime
from itertools import product
from unittest.mock import patch

from odoo import http
from odoo.addons.mail.models import mail_message as mail_message_module
from odoo.addons.test_mail_full.tests.common import TestMailFullCommon
from odoo.addons.test_mail_sms.tests.common import TestSMSRecipients
from odoo.tests import tagged
from odoo.tests.common import users, warmup
from odoo.tools import mute_logger


class TestRatingCommon(TestMailFullCommon, TestSMSRecipients):

    @classmethod
    def setUpClass(cls):
        super(TestRatingCommon, cls).setUpClass()

        cls.record_rating = cls.env['mail.test.rating'].create({
            'customer_id': cls.partner_1.id,
            'name': 'Test Rating',
            'user_id': cls.user_admin.id,
        })
        cls.record_rating_thread = cls.env['mail.test.rating.thread'].create({
            'customer_id': cls.partner_1.id,
            'name': 'Test rating without rating mixin',
            'user_id': cls.user_admin.id,
        })


@tagged('rating')
class TestRatingFlow(TestRatingCommon):

    def test_initial_values(self):
        for record_rating in [self.record_rating, self.record_rating_thread]:
            record_rating = record_rating.with_env(self.env)
            self.assertFalse(record_rating.rating_ids)
            self.assertEqual(record_rating.message_partner_ids, self.partner_admin)
            self.assertEqual(len(record_rating.message_ids), 1)

    @users('employee')
    @mute_logger('odoo.addons.mail.models.mail_mail')
    def test_rating_prepare(self):
        for record_rating, desc in ((self.record_rating, 'With rating mixin'),
                                    (self.record_rating_thread, 'Without rating mixin')):
            with self.subTest(desc):
                record_rating = record_rating.with_env(self.env)

                # prepare rating token
                access_token = record_rating._rating_get_access_token()

                # check rating creation
                rating = record_rating.rating_ids
                self.assertEqual(rating.access_token, access_token)
                self.assertFalse(rating.consumed)
                self.assertFalse(rating.is_internal)
                self.assertEqual(rating.partner_id, self.partner_1)
                self.assertEqual(rating.rated_partner_id, self.user_admin.partner_id)
                self.assertFalse(rating.rating)

    @users('employee')
    @mute_logger('odoo.addons.mail.models.mail_mail')
    def test_rating_rating_apply(self):
        for record_rating, expected_subtype, is_rating_mixin_test in (
            (self.record_rating_thread, self.env.ref('mail.mt_comment'), False),
            (self.record_rating, self.env.ref('test_mail_full.mt_mail_test_rating_rating_done'), True),
        ):
            with self.subTest('With rating mixin' if is_rating_mixin_test else 'Without rating mixin'):
                record_rating = record_rating.with_env(self.env)
                record_messages = record_rating.message_ids

                # prepare rating token
                access_token = record_rating._rating_get_access_token()

                # simulate an email click: notification should be delayed
                with self.mock_mail_gateway(mail_unlink_sent=False), self.mock_mail_app():
                    record_rating.rating_apply(5, token=access_token, feedback='Top Feedback', notify_delay_send=True)
                message = record_rating.message_ids[0]
                rating = record_rating.rating_ids

                # check posted message
                self.assertEqual(record_rating.message_ids, record_messages + message)
                self.assertIn('Top Feedback', message.body)
                self.assertIn('/rating/static/src/img/rating_5.png', message.body)
                self.assertEqual(message.author_id, self.partner_1)
                self.assertEqual(message.rating_ids, rating)
                self.assertFalse(message.notified_partner_ids)
                self.assertEqual(message.subtype_id, expected_subtype)

                # check rating update
                self.assertTrue(rating.consumed)
                self.assertEqual(rating.feedback, 'Top Feedback')
                self.assertEqual(rating.message_id, message)
                self.assertEqual(rating.rating, 5)
                if is_rating_mixin_test:
                    self.assertEqual(record_rating.rating_last_value, 5)

                # give a feedback: send notifications (notify_delay_send set to False)
                # sudo: as in the rating controller, the customer's message is updated from the token
                with self.mock_mail_gateway(mail_unlink_sent=False), self.mock_mail_app():
                    record_rating.sudo().rating_apply(1, token=access_token, feedback='Bad Feedback')

                # check posted message: message is updated
                update_message = record_rating.message_ids[0]
                self.assertEqual(update_message, message, 'Should update first message')
                self.assertEqual(record_rating.message_ids, record_messages + update_message)
                self.assertIn('Bad Feedback', update_message.body)
                self.assertIn('/rating/static/src/img/rating_1.png', update_message.body)
                self.assertEqual(update_message.author_id, self.partner_1)
                self.assertEqual(update_message.rating_ids, rating)
                self.assertEqual(update_message.notified_partner_ids, self.partner_admin)
                self.assertEqual(update_message.subtype_id, expected_subtype)

                # check rating update
                new_rating = record_rating.rating_ids
                self.assertEqual(new_rating, rating, 'Should update first rating')
                self.assertTrue(new_rating.consumed)
                self.assertEqual(new_rating.feedback, 'Bad Feedback')
                self.assertEqual(new_rating.message_id, update_message)
                self.assertEqual(new_rating.rating, 1)
                if is_rating_mixin_test:
                    self.assertEqual(record_rating.rating_last_value, 1)

    @users("admin")
    def test_rating_unlink(self):
        record_rating = self.record_rating.with_env(self.env)
        access_token = record_rating._rating_get_access_token()
        with self.mock_mail_gateway(), self.mock_mail_app():
            record_rating.rating_apply(5, token=access_token, feedback="Top Feedback")
        rating = record_rating.rating_ids
        message = rating.message_id
        self.assertTrue(message)
        self.patch(mail_message_module, "MAX_SEARCH_LIMIT", 2)
        rating.unlink()
        self.assertFalse(message.exists())


@tagged('rating')
class TestRatingMixin(TestRatingCommon):

    @users('employee')
    @warmup
    def test_rating_values(self):
        record_rating = self.record_rating.with_env(self.env)

        # prepare rating token
        access_0 = record_rating._rating_get_access_token()
        last_rating = record_rating.rating_apply(3, token=access_0, feedback="This record is meh but it's cheap.")
        # Make sure to update the write_date which is used to retrieve the last rating
        last_rating.write_date = datetime(2022, 1, 1, 14, 00)
        access_1 = record_rating._rating_get_access_token()
        last_rating = record_rating.rating_apply(1, token=access_1, feedback="This record sucks so much. I want to speak to the manager !")
        last_rating.write_date = datetime(2022, 2, 1, 14, 00)
        access_2 = record_rating._rating_get_access_token()
        last_rating = record_rating.rating_apply(5, token=access_2, feedback="This is the best record ever ! I wish I read the documentation before complaining !")
        last_rating.write_date = datetime(2022, 3, 1, 14, 00)
        record_rating.rating_ids.flush_model(['write_date'])

        self.assertEqual(record_rating.rating_last_value, 5, "The last rating is kept.")
        self.assertEqual(record_rating.rating_avg, 3, "The average should be equal to 3")


@tagged("rating", "rating_portal")
class TestRatingRoutes(TestRatingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._create_portal_user()

    def test_open_rating_route(self):
        for record_rating, is_rating_mixin_test in ((self.record_rating_thread, False),
                                                    (self.record_rating, True)):
            with self.subTest('With rating mixin' if is_rating_mixin_test else 'Without rating mixin'):
                """
                16.0 + expected behavior
                1) Clicking on the smiley image triggers the /rate/<string:token>/<int:rate>
                route should not update the rating of the record but simply redirect
                to the feedback form
                2) Customer interacts with webpage and submits FORM. Triggers /rate/<string:token>/submit_feedback
                route. Should update the rating of the record with the data in the POST request
                """
                self.authenticate(None, None)  # set up session for public user
                access_token = record_rating._rating_get_access_token()

                # First round of clicking the URL and then submitting FORM data
                response_click_one = self.url_open(f"/rate/{access_token}/5")
                response_click_one.raise_for_status()

                # there should be a form to post to validate the feedback and avoid one-click anyway
                forms = lxml.html.fromstring(response_click_one.content).xpath('//form')
                matching_rate_form = next((form for form in forms if form.get("action", "").startswith("/rate")), None)
                self.assertEqual(matching_rate_form.get('method'), 'post')
                self.assertEqual(matching_rate_form.get('action', ''), f'/rate/{access_token}/submit_feedback')

                # rating should not change, i.e. default values
                rating = record_rating.rating_ids
                self.assertFalse(rating.consumed)
                self.assertEqual(rating.rating, 0)
                self.assertFalse(rating.feedback)
                if is_rating_mixin_test:
                    self.assertEqual(record_rating.rating_last_value, 0)

                response_submit_one = self.url_open(
                    f"/rate/{access_token}/submit_feedback",
                    data={
                        "rate": 5,
                        "csrf_token": self.csrf_token(),
                        "feedback": "good",
                    }
                )
                response_submit_one.raise_for_status()

                rating_post_submit_one = record_rating.rating_ids
                self.assertTrue(rating_post_submit_one.consumed)
                self.assertEqual(rating_post_submit_one.rating, 5)
                self.assertEqual(rating_post_submit_one.feedback, "good")
                if is_rating_mixin_test:
                    self.assertEqual(record_rating.rating_last_value, 5)

                # Second round of clicking the URL and then submitting FORM data
                response_click_two = self.url_open(f"/rate/{access_token}/1")
                response_click_two.raise_for_status()
                if is_rating_mixin_test:
                    self.assertEqual(record_rating.rating_last_value, 5)  # should not be updated to 1

                # check returned form
                forms = lxml.html.fromstring(response_click_two.content).xpath('//form')
                matching_rate_form = next((form for form in forms if form.get("action", "").startswith("/rate")), None)
                self.assertEqual(matching_rate_form.get('method'), 'post')
                self.assertEqual(matching_rate_form.get('action', ''), f'/rate/{access_token}/submit_feedback')

                response_submit_two = self.url_open(
                    f"/rate/{access_token}/submit_feedback",
                    data={
                        "rate": 1,
                        "csrf_token": self.csrf_token(),
                        "feedback": "bad job"
                    }
                )
                response_submit_two.raise_for_status()

                rating_post_submit_second = record_rating.rating_ids
                self.assertTrue(rating_post_submit_second.consumed)
                self.assertEqual(rating_post_submit_second.rating, 1)
                self.assertEqual(rating_post_submit_second.feedback, "bad job")
                if is_rating_mixin_test:
                    self.assertEqual(record_rating.rating_last_value, 1)

    @mute_logger("odoo.http")
    def test_rating_stats_access(self):
        """ Thread rating stats are published (e.g. courses) or restricted to internal
        users (see 'rating_avg'), even when messages are formatted in sudo for share
        users (post, public). """
        record_rating = self.record_rating
        record_rating._portal_ensure_token()
        record_rating.message_post(body="Shared", message_type="comment", subtype_xmlid="mail.mt_comment")
        self.env["rating.rating"].create({
            "consumed": True,
            "partner_id": self.partner_1.id,
            "rating": 5,
            "res_id": record_rating.id,
            "res_model_id": self.env["ir.model"]._get_id(record_rating._name),
        })
        thread_params = {"thread_model": record_rating._name, "thread_id": record_rating.id}
        for published, login in product((True, False), (None, "portal_test", "employee")):
            has_stats = published or login == "employee"
            self.authenticate(login, login)
            with patch.object(self.registry[record_rating._name], "_allow_publish_rating_stats", return_value=published):
                fetch_data = self.make_jsonrpc_request("/mail/store", {"fetch_params": [[
                    "/mail/thread/messages",
                    {**thread_params, "access_params": {"token": record_rating.access_token}},
                ]]})
                post_data = self.make_jsonrpc_request("/mail/message/post", {
                    **thread_params, "post_data": {"body": "Hello"}, "token": record_rating.access_token,
                })["store_data"]
            for route, data in (("fetch", fetch_data), ("post", post_data)):
                with self.subTest(published=published, login=login, route=route):
                    thread = next(
                        t for t in data["mail.thread"]
                        if (t["model"], t["id"]) == (record_rating._name, record_rating.id)
                    )
                    self.assertEqual("rating_avg" in thread, has_stats)
                    self.assertEqual("rating_count" in thread, has_stats)
                    self.assertEqual("rating_stats" in thread, published)

    def test_portal_user_can_post_message_with_rating(self):
        """Test portal user can post a message with a rating on a thread with
        _mail_post_access as read. In this case, sudo() is not necessary for
        message_post itself, but it is necessary for adding the rating. This
        tests covers the rating part is properly allowed."""
        record_rating = self.env["mail.test.rating.thread.read"].create(
            {
                "customer_id": self.partner_1.id,
                "name": "Test read access post + rating",
                "user_id": self.user_admin.id,
            }
        )
        # from model
        message = record_rating.with_user(self.user_portal).message_post(
            body="Not bad",
            message_type="comment",
            rating_value=3,
            subtype_xmlid="mail.mt_comment",
        )
        rating = message.sudo().rating_id
        self.assertEqual(rating.rating, 3, "rating was properly set")
        # stealing attempt from another user
        message2 = record_rating.message_post(
            body="Attempt to steal rating with another user",
            message_type="comment",
            rating_id=rating.id,
            subtype_xmlid="mail.mt_comment",
        )
        self.assertEqual(message.sudo().rating_id, rating, "rating was not removed from m1")
        self.assertFalse(message2.rating_id, "rating was not added to m2")
        # from controller
        self.authenticate("portal_test", "portal_test")
        res = self.make_jsonrpc_request(
            "/mail/message/post",
            {
                "post_data": {
                    "body": "Good service",
                    "message_type": "comment",
                    "rating_value": 5,
                    "subtype_xmlid": "mail.mt_comment",
                },
                "thread_id": record_rating.id,
                "thread_model": "mail.test.rating.thread.read",
            },
        )
        message = next(
            m for m in res["store_data"]["mail.message"] if m["id"] == res["message_id"]
        )
        rating = next(
            r for r in res["store_data"]["rating.rating"] if r["id"] == message["rating_id"]
        )
        self.assertEqual(rating["rating"], 5)

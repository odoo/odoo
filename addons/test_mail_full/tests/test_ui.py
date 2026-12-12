# Part of Odoo. See LICENSE file for full copyright and licensing details.

from markupsafe import Markup
from urllib.parse import urlencode

from odoo import tests
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.addons.test_mail_full.tests.test_portal import TestPortal


@tests.common.tagged("post_install", "-at_install")
class TestUIPortal(TestPortal):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["mail.message"].create(
            {
                "author_id": cls.user_employee.partner_id.id,
                "body": "Test Message",
                "model": cls.record_portal._name,
                "res_id": cls.record_portal.id,
                "subtype_id": cls.env.ref("mail.mt_comment").id,
            }
        )

    def test_bookmark_message(self):
        self.start_tour(
            f"/my/test_portal_records/{self.record_portal.id}",
            "bookmark_message_tour",
            login=self.user_employee.login,
        )

    def test_no_copy_link_for_non_readable_portal_record(self):
        # mail.test.portal has read access only for base.group_user
        self.start_tour(
            f"/my/test_portal_records/{self.record_portal.id}?{urlencode({'token': self.record_portal.access_token})}",
            "portal_no_copy_link_tour",
            login=None,
        )

    def test_copy_link_for_readable_portal_record(self):
        # mail.test.portal has read access only for base.group_user
        self.start_tour(
            f"/my/test_portal_records/{self.record_portal.id}?{urlencode({'token': self.record_portal.access_token})}",
            "portal_copy_link_tour",
            login=self.user_employee.login,
        )

    def test_load_more(self):
        self.env["mail.message"].create(
            [
                {
                    "author_id": self.user_employee.partner_id.id,
                    "body": f"Test Message {i + 1}",
                    "model": self.record_portal._name,
                    "res_id": self.record_portal.id,
                    "subtype_id": self.ref("mail.mt_comment"),
                }
                for i in range(30)
            ]
        )
        self.start_tour(
            f"/my/test_portal_records/{self.record_portal.id}",
            "load_more_tour",
            login=self.user_employee.login,
        )

    def test_message_actions_without_login(self):
        self.start_tour(
            f"/my/test_portal_records/{self.record_portal.id}?token={self.record_portal._portal_ensure_token()}",
            "message_actions_tour",
        )

    def test_message_actions_portal_when_follower(self):
        portal_user = self._create_portal_user()
        self.record_portal.message_subscribe(partner_ids=[portal_user.partner_id.id])
        self.assertTrue(self.record_portal.with_user(portal_user).has_access('read'))
        self.assertFalse(self.record_portal.partner_id.with_user(portal_user).has_access('read'))
        self.start_tour(
            f"/my/test_portal_records/{self.record_portal.id}?token={self.record_portal._portal_ensure_token()}",
            "message_actions_tour",
            login=portal_user.login,
        )

    def test_rating_record_portal(self):
        record_rating = self.env["mail.test.rating"].create({"name": "Test rating record"})
        # To check if there is no message with rating, there is no rating cards feature.
        record_rating.message_post(
            body="Message without rating",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        self.start_tour(
            f"/my/test_portal_rating_records/{record_rating.id}?display_rating=True&token={record_rating._portal_ensure_token()}",
            "portal_rating_tour"
        )

    def test_rating_pagination_portal(self):
        record_rating = self.env["mail.test.rating"].create({"name": "Test rating record"})
        for body, rating_value in [
            ("Five star review", "5"),
            ("Second review", "4"),
            ("Third review", "3"),
            ("Fourth review", "2"),
        ]:
            record_rating.message_post(
                body=body,
                message_type="comment",
                rating_value=rating_value,
                subtype_xmlid="mail.mt_comment",
            )
        self.start_tour(
            f"/my/test_portal_rating_records/{record_rating.id}?display_rating=True&token={record_rating._portal_ensure_token()}",
            "portal_rating_pagination_tour",
        )

    def test_display_rating_portal(self):
        record_rating = self.env["mail.test.rating"].create({"name": "Test rating record"})
        record_rating.message_post(
            body="Message with rating",
            message_type="comment",
            rating_value="5",
            subtype_xmlid="mail.mt_comment",
        )
        self.start_tour(
            f"/my/test_portal_rating_records/{record_rating.id}?display_rating=True&token={record_rating._portal_ensure_token()}",
            "portal_display_rating_tour",
        )
        self.start_tour(
            f"/my/test_portal_rating_records/{record_rating.id}?display_rating=False&token={record_rating._portal_ensure_token()}",
            "portal_not_display_rating_tour",
        )

    def test_composer_actions_portal(self):
        self.start_tour(
            f"/my/test_portal_records/{self.record_portal.id}",
            "portal_composer_actions_tour_internal_user",
            login=self.user_employee.login,
        )
        self.start_tour(
            f"/my/test_portal_records/{self.record_portal.id}?token={self.record_portal._portal_ensure_token()}",
            "portal_composer_actions_tour_portal_user",
        )

    def test_message_highlight(self):
        self.record_portal_no_partner = self.env["mail.test.portal.no.partner"].create({
            "name": "Test Portal Record",
        })
        self.record_portal_message = self.env["mail.message"].create(
            {
                "author_id": self.user_employee.partner_id.id,
                "body": "Test Message",
                "model": self.record_portal_no_partner._name,
                "res_id": self.record_portal_no_partner.id,
                "subtype_id": self.ref("mail.mt_comment"),
            }
        )
        self.user_portal = mail_new_test_user(
            self.env,
            groups="base.group_portal",
            login="user_portal",
        )
        self.record_portal_no_partner.message_subscribe(partner_ids=[self.user_portal.partner_id.id])
        self.start_tour(
            f"/mail/message/{self.record_portal_message.id}",
            "portal_message_highlight_tour",
            login=self.user_portal.login,
        )

    def test_message_link(self):
        record = self.env["mail.test.portal.no.partner"].create({"name": "Linked Record"})
        target_message = record.message_post(
            body="Target message",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        user_portal = self._create_portal_user()
        channel = self.env["discuss.channel"]._create_channel(group_id=None, name="Public channel")
        channel._add_members(users=user_portal)
        link = f"{record.get_base_url()}/mail/message/{target_message.id}"
        channel.message_post(
            body=Markup(
                '<a class="o_message_redirect" data-oe-model="mail.message" data-oe-id="%(id)s" href="%(link)s">%(link)s</a>'
            )
            % {"id": target_message.id, "link": link},
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        self.start_tour(channel.invitation_url, "portal_message_link_tour", login=user_portal.login)

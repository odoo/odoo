from ast import literal_eval
import base64
import json

from odoo.addons.mail.tests.common_controllers import MailControllerThreadCommon
from odoo.tests import JsonRpcException, tagged
from odoo.tools import mute_logger


@tagged("-at_install", "post_install", "mail_controller")
class TestMessageController(MailControllerThreadCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.test_public_record = cls.env["mail.test.access.public"].create({"name": "Public Channel", "email": "john@test.be", "mobile": "+32455001122"})

    def test_attachment_ownership_through_fetch(self):
        """Test an attachment's ownership token is fetched only by the message author."""
        record = self.env["mail.test.access.public"].create({"name": "Test"})
        attachment = self.env["ir.attachment"].create(
            {"name": "File", "res_id": 0, "res_model": "mail.compose.message"}
        )
        record.message_post(
            attachment_ids=attachment.ids,
            author_id=self.user_employee.partner_id.id,
            body="Posted",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )

        def fetched_attachment(pseudo_user):
            self._authenticate_pseudo_user(pseudo_user)
            res = self._message_fetch(record)
            return next((a for a in res.get("ir.attachment", []) if a["id"] == attachment.id), {})

        # the author receives the ownership token of their own attachment
        self.assertIn("ownership_token", fetched_attachment(self.user_employee))
        # no one else does
        for user in (self.guest, self.user_admin, self.user_portal, self.user_public):
            with self.subTest(user=user.name):
                self.assertNotIn("ownership_token", fetched_attachment(user))

    @mute_logger("odoo.http")
    def test_thread_attachment_hijack(self):
        att = self.env["ir.attachment"].create({
            "name": "arguments_for_firing_marc_demo",
            "res_id": 0,
            "res_model": "mail.compose.message",
        })
        self.authenticate(self.user_employee.login, self.user_employee.login)
        record = self.env["mail.test.access.public"].create({"name": "Public Channel"})
        record.with_user(self.user_employee).write({'name': 'updated'})  # can access, update, ...
        # if this test breaks, it might be due to a change in /web/content, or the default rules for accessing an attachment. This is not an issue but it makes this test irrelevant.
        self.assertFalse(self.url_open(f"/web/content/{att.id}").ok)
        response = self.url_open(
            url="/mail/message/post",
            headers={"Content-Type": "application/json"},  # route called as demo
            data=json.dumps(
                {
                    "params": {
                        "post_data": {
                            "attachment_ids": [att.id],  # demo does not have access to this attachment id
                            "body": "",
                            "message_type": "comment",
                            "partner_ids": [],
                            "subtype_xmlid": "mail.mt_comment",
                        },
                        "thread_id": record.id,
                        "thread_model": record._name,
                    }
                },
            ),
        )
        self.assertNotIn(
            "arguments_for_firing_marc_demo", response.text
        )  # demo should not be able to see the name of the document

    def test_thread_partner_from_email_authenticated(self):
        self.authenticate(self.user_employee.login, self.user_employee.login)
        res3 = self.url_open(
            url="/mail/partner/from_email",
            data=json.dumps(
                {
                    "params": {
                        "thread_model": self.test_public_record._name,
                        "thread_id": self.test_public_record.id,
                        "emails": ["john@test.be"],
                    },
                }
            ),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(res3.status_code, 200)
        self.assertEqual(
            1,
            self.env["res.partner"].search_count([('email', '=', "john@test.be"), ('phone', '=', "+32455001122")]),
            "authenticated users can create a partner from an email",
        )
        # should not create another partner with same email
        res4 = self.url_open(
            url="/mail/partner/from_email",
            data=json.dumps(
                {
                    "params": {
                        "thread_model": self.test_public_record._name,
                        "thread_id": self.test_public_record.id,
                        "emails": ["john@test.be"],
                    },
                }
            ),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(res4.status_code, 200)
        self.assertEqual(
            1,
            self.env["res.partner"].search_count([('email', '=', "john@test.be")]),
            "'mail/partner/from_email' does not create another user if there's already a user with matching email",
        )

        self.test_public_record.write({'email': 'john2@test.be'})
        res5 = self.url_open(
            url="/mail/message/post",
            data=json.dumps(
                {
                    "params": {
                        "thread_model": self.test_public_record._name,
                        "thread_id": self.test_public_record.id,
                        "post_data": {
                            "body": "test",
                            "partner_emails": ["john2@test.be"],
                        },
                    },
                }
            ),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(res5.status_code, 200)
        self.assertEqual(
            1,
            self.env["res.partner"].search_count([('email', '=', "john2@test.be"), ('phone', '=', "+32455001122")]),
            "authenticated users can create a partner from an email from message_post",
        )
        # should not create another partner with same email
        res6 = self.url_open(
            url="/mail/message/post",
            data=json.dumps(
                {
                    "params": {
                        "thread_model": self.test_public_record._name,
                        "thread_id": self.test_public_record.id,
                        "post_data": {
                            "body": "test",
                            "partner_emails": ["john2@test.be"],
                        },
                    },
                }
            ),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(res6.status_code, 200)
        self.assertEqual(
            1,
            self.env["res.partner"].search_count([('email', '=', "john2@test.be")]),
            "'mail/message/post' does not create another user if there's already a user with matching email",
        )

    @mute_logger("odoo.http")
    def test_thread_partner_from_email_no_access(self):
        self._authenticate_pseudo_user(self.user_employee)
        self.make_jsonrpc_request("/mail/partner/from_email", {
            "thread_model": self.test_public_record._name,
            "thread_id": self.test_public_record.id,
            "emails": ["readable@test.example.com"],
        })
        self.assertTrue(self.env["res.partner"].search([("email", "=", "readable@test.example.com")]))
        admin_record = self.env["mail.test.access"].create({"name": "Admin only", "access": "admin"})
        with self.assertRaisesRegex(JsonRpcException, "werkzeug.exceptions.NotFound"):
            self.make_jsonrpc_request("/mail/partner/from_email", {
                "thread_model": admin_record._name,
                "thread_id": admin_record.id,
                "emails": ["hidden@test.example.com"],
            })
        self.assertFalse(self.env["res.partner"].search([("email", "=", "hidden@test.example.com")]))

    def test_thread_post_archived_record(self):
        self.authenticate(self.user_employee.login, self.user_employee.login)
        archived_partner = self.env["res.partner"].create({"name": "partner", "active": False})

        # 1. posting a message
        data = self.make_jsonrpc_request("/mail/message/post", {
            "thread_model": "res.partner",
            "thread_id": archived_partner.id,
            "post_data": {
                "body": "A great message",
            }
        })
        message = next(filter(lambda m: m["id"] == data["message_id"], data["store_data"]["mail.message"]))
        self.assertEqual(["markup", "<p>A great message</p>"], message["body"])

        # 2. attach a file
        response = self.url_open(
            "/mail/attachment/upload",
            {
                "csrf_token": self.csrf_token(),
                "thread_id": archived_partner.id,
                "thread_model": "res.partner",
            },
            files={"ufile": b""},
        )
        self.assertEqual(response.status_code, 200)

    def test_thread_messages_non_thread_model(self):
        """ Chatter messages are fetched on mail.thread documents only, other models
        (e.g. channels, using their own routes) are ignored instead of crashing. """
        nothread = self.env["mail.test.nothread"].create({"name": "NoThread"})
        self.authenticate(None, None)
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/mail/thread/messages", {"thread_model": nothread._name, "thread_id": nothread.id}]]},
        )
        self.assertFalse(data.get("mail.message"))

    def test_thread_post_no_access(self):
        """Test the case where the user tries to upload on a record he can't access."""
        self.authenticate(self.user_admin.login, self.user_admin.login)
        partner = self.env["res.partner"].create({"name": "partner"})

        self.env['ir.access'].create({
            'name': 'Access Partner',
            'model_id': self.env.ref('base.model_res_partner').id,
            'operation': 'crud',
            'domain': f"[('id', '!=', {partner.id})]",
        })
        self.authenticate(self.user_employee.login, self.user_employee.login)

        response = self.url_open(
            "/mail/attachment/upload",
            {
                "csrf_token": self.csrf_token(),
                "thread_id": partner.id,
                "thread_model": "res.partner",
            },
            files={"ufile": base64.b64decode(b"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")},
        )
        self.assertEqual(response.status_code, 404)

    def test_mail_message_post(self):
        """Test sending a mail with the controller using "Cc"."""
        self.authenticate(self.user_employee.login, self.user_employee.login)
        test_record = self.env["res.partner"].create({"name": "partner"})
        partner_to1, partner_cc1, partner_to2, partner_cc2 = self.env['res.partner'].create([
            {'name': f'partner{name}', 'email': f'test_mail_message_post_{name}@ex.com'}
            for name in ('to1', 'cc1', 'to2', 'cc2')])
        partner_to = partner_to1 | partner_to2
        partner_cc = partner_cc1 | partner_cc2

        data = self.make_jsonrpc_request("/mail/message/post", {
            "thread_model": "res.partner",
            "thread_id": test_record.id,
            "post_data": {
                "body": "Test message",
                "partner_ids": partner_to.ids,
                "partner_cc_ids": partner_cc.ids,
            }
        })
        message = next(filter(lambda m: m["id"] == data["message_id"], data["store_data"]["mail.message"]))
        self.assertEqual(message['partner_ids'], partner_to.ids)
        self.assertEqual(message['partner_cc_ids'], partner_cc.ids)
        mail = self.env['mail.mail'].search([('mail_message_id', '=', message['id'])], limit=1)
        self.assertEqual(len(mail), 1)
        header = literal_eval(mail.headers)
        self.assertEqual(header.get('X-Msg-Cc-Add'), ','.join(partner_cc.mapped('email_formatted')))

    def test_read_subscription_data_internal_subtypes(self):
        self.authenticate(self.user_employee.login, self.user_employee.login)
        subtype_internal = self.env.ref("mail.mt_note")
        subtype_public = self.env.ref("mail.mt_comment")
        for partner, internal_expected in (
            (self.env["res.partner"].create({"name": "Customer"}), False),
            (self.partner_portal, False),
            (self.partner_employee, True),
        ):
            with self.subTest(partner=partner, internal_expected=internal_expected):
                follower = self.env["mail.followers"].create({
                    "partner_id": partner.id,
                    "res_model": self.test_public_record._name,
                    "res_id": self.test_public_record.id,
                })
                result = self.make_jsonrpc_request("/mail/read_subscription_data", {"follower_id": follower.id})
                self.assertIn(subtype_public.id, result["subtype_ids"])
                self.assertEqual(subtype_internal.id in result["subtype_ids"], internal_expected)

    def test_message_fetch_access(self):
        """Test access to fetch the messages on a record with group_user access."""
        record = self.env["mail.performance.thread"].create({"name": "Test"})
        self._execute_message_fetch_subtests((self.user_admin, self.user_employee), record, allowed="all")
        self._execute_message_fetch_subtests((self.guest, self.user_portal, self.user_public), record, allowed=False)


@tagged("mail_controller")
class TestFollowersController(MailControllerThreadCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.test_public_record = (
            cls.env["mail.test.access.public"]
            .with_context(mail_create_nosubscribe=True)
            .create({"name": "Test Followers"})
        )
        cls.partners = cls.env["res.partner"].create(
            [
                {"name": "Zebra", "email": "zebra@example.com"},
                {"name": "Alpha", "email": "first@example.com"},
                {"name": "Alpha", "email": "second@example.com"},
                {"name": "Bravo", "email": "unique@example.com"},
            ],
        )
        # Reverse the Alpha partners so the tie-break must use follower IDs.
        cls.followers = cls.env["mail.followers"].create(
            [
                {
                    "res_model": cls.test_public_record._name,
                    "res_id": cls.test_public_record.id,
                    "partner_id": partner.id,
                }
                for partner in (
                    cls.partners[0],
                    cls.partners[2],
                    cls.partners[1],
                    cls.partners[3],
                    cls.partner_employee,
                )
            ],
        )
        cls.expected_follower_ids = [
            cls.followers[1].id,
            cls.followers[2].id,
            cls.followers[3].id,
            cls.followers[0].id,
        ]

    def _fetch_followers(self, thread=None, **kwargs):
        thread = self.test_public_record if thread is None else thread
        return self.make_jsonrpc_request(
            "/mail/thread/followers",
            {
                "thread_model": thread._name,
                "thread_id": thread.id,
                **kwargs,
            },
        )

    @mute_logger("odoo.http")
    def test_thread_followers_access(self):
        inaccessible_record = self.env["mail.test.access"].create(
            {"name": "Inaccessible Record", "access": "admin"},
        )
        self.authenticate(self.user_employee.login, self.user_employee.login)
        with self.assertRaises(JsonRpcException) as error_catcher:
            self._fetch_followers(inaccessible_record)
        self.assertEqual(error_catcher.exception.args[0], "werkzeug.exceptions.NotFound")
        missing_thread = self.test_public_record
        missing_thread.unlink()
        with self.assertRaises(JsonRpcException) as error_catcher:
            self._fetch_followers(missing_thread)
        self.assertEqual(error_catcher.exception.args[0], "werkzeug.exceptions.NotFound")

    def test_thread_followers_name_id_order(self):
        self.authenticate(self.user_employee.login, self.user_employee.login)
        self.assertEqual(
            self._fetch_followers()["follower_ids"],
            self.expected_follower_ids,
        )

    def test_thread_followers_exclude_ids(self):
        self.authenticate(self.user_employee.login, self.user_employee.login)
        for loaded_count, expected_ids, has_count in (
            (0, self.expected_follower_ids[:2], True),
            (2, self.expected_follower_ids[2:], False),
            (3, self.expected_follower_ids[3:], True),
            (4, [], True),
        ):
            with self.subTest(loaded_count=loaded_count):
                result = self._fetch_followers(
                    exclude_ids=self.expected_follower_ids[:loaded_count], limit=2,
                )
                self.assertEqual(result["follower_ids"], expected_ids)
                thread_data = result["store_data"].get("mail.thread", [{}])[0]
                if has_count:
                    self.assertEqual(thread_data["followersCount"], 5)
                else:
                    self.assertNotIn("followersCount", thread_data)

    def test_thread_followers_exclude_ids_removed_follower(self):
        """A loaded follower removed meanwhile does not make the next page skip one."""
        self.authenticate(self.user_employee.login, self.user_employee.login)
        first_page_ids = self._fetch_followers(limit=2)["follower_ids"]
        self.env["mail.followers"].browse(first_page_ids[0]).unlink()
        result = self._fetch_followers(exclude_ids=first_page_ids, limit=2)
        self.assertEqual(result["follower_ids"], self.expected_follower_ids[2:])

    def test_thread_followers_excludes_current_user(self):
        self.authenticate(self.user_employee.login, self.user_employee.login)
        result = self._fetch_followers()
        self.assertNotIn(self.followers[4].id, result["follower_ids"])
        result = self._fetch_followers(search_term=self.partner_employee.email)
        self.assertEqual(result["follower_ids"], [])

    def test_thread_followers_search_name_email(self):
        self.authenticate(self.user_employee.login, self.user_employee.login)
        for term, expected_ids in (
            ("aLP", self.expected_follower_ids[:2]),
            ("UNIQUE@", [self.followers[3].id]),
            ("no-match", []),
            ("", self.expected_follower_ids),
        ):
            with self.subTest(search_term=term):
                result = self._fetch_followers(search_term=term)
                self.assertEqual(result["follower_ids"], expected_ids)

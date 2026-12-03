# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestLivechatMessageTranslation(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("fr_FR")
        cls.env["ir.config_parameter"].set_bool("mail.use_google_translate_api", True)
        cls.operator = new_test_user(
            cls.env, "operator", groups="im_livechat.im_livechat_group_user", lang="en_US"
        )
        cls.guest = cls.env["mail.guest"].create({"name": "Visitor"})
        cls.channel = cls.env["discuss.channel"].create(
            {"name": "Visitor", "channel_type": "livechat"}
        )
        cls.channel._add_members(users=cls.operator, guests=cls.guest)
        cls.message = cls.channel.with_user(cls.operator).message_post(
            body="Hola", message_type="comment", subtype_xmlid="mail.mt_comment"
        )
        cls.env["mail.message.translation"].create([
            {
                "body": "<p>Hello</p>",
                "message_id": cls.message.id,
                "source_lang": "es",
                "target_lang": "en",
            },
            {
                "body": "<p>Bonjour</p>",
                "message_id": cls.message.id,
                "source_lang": "es",
                "target_lang": "fr",
            },
        ])

    def _fetch_message_data(self, cookies=None, **params):
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["/discuss/channel/messages", {"channel_id": self.channel.id, **params}]]},
            cookies=cookies,
        )
        return next(vals for vals in data["mail.message"] if vals["id"] == self.message.id)

    def test_fetched_message_has_translation_of_visitor(self):
        message_data = self._fetch_message_data(
            cookies={
                "frontend_lang": "fr_FR",
                self.guest._cookie_name: self.guest._format_auth_cookie(),
            },
        )
        self.assertEqual(message_data["translationValue"], ["markup", "<p>Bonjour</p>"])
        self.assertEqual(message_data["translationSource"], "espagnol")

    def test_fetched_message_has_translation_in_picked_language(self):
        guest_cookie = {self.guest._cookie_name: self.guest._format_auth_cookie()}
        message_data = self._fetch_message_data(
            cookies={"frontend_lang": "en_US", **guest_cookie}, translation_lang="fr",
        )
        self.assertEqual(message_data["translationValue"], ["markup", "<p>Bonjour</p>"])
        self.assertEqual(message_data["translationSource"], "Spanish")
        message_data = self._fetch_message_data(cookies=guest_cookie, translation_lang="fr")
        self.assertEqual(message_data["translationValue"], ["markup", "<p>Bonjour</p>"])
        self.assertEqual(
            message_data["translationSource"], "Spanish", "named in English without language cookie"
        )

    def test_fetched_message_has_translation_of_operator(self):
        self.authenticate("operator", "operator")
        message_data = self._fetch_message_data()
        self.assertEqual(message_data["translationValue"], ["markup", "<p>Hello</p>"])
        self.assertEqual(message_data["translationSource"], "Spanish")

    def test_fetched_message_in_reader_language(self):
        """A message already in the language of the visitor is not shown as translated, although
        the translation route stores it as is."""
        self.env["res.lang"]._activate_lang("es_ES")
        self.env["mail.message.translation"].create(
            {
                "body": self.message.body,
                "message_id": self.message.id,
                "source_lang": "es",
                "target_lang": "es",
            }
        )
        message_data = self._fetch_message_data(
            cookies={
                "frontend_lang": "es_ES",
                self.guest._cookie_name: self.guest._format_auth_cookie(),
            },
        )
        self.assertNotIn("translationValue", message_data)
        self.assertNotIn("translationSource", message_data)

    def test_init_livechat_has_translation_feature(self):
        livechat_channel = self.env["im_livechat.channel"].create({"name": "Support"})
        data = self.make_jsonrpc_request(
            "/mail/store",
            {"fetch_params": [["init_livechat", livechat_channel.id]]},
            cookies={self.guest._cookie_name: self.guest._format_auth_cookie()},
        )
        self.assertTrue(data["Store"]["hasMessageTranslationFeature"])

    def test_fetched_message_without_translation_feature(self):
        self.env["ir.config_parameter"].set_bool("mail.use_google_translate_api", False)
        self.authenticate("operator", "operator")
        message_data = self._fetch_message_data()
        self.assertNotIn("translationValue", message_data)
        self.assertNotIn("translationSource", message_data)

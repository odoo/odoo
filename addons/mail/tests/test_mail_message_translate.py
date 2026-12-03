# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from http import HTTPStatus
from unittest.mock import patch

import requests

from odoo.sql_db import db_connect
from odoo.tests.common import HttpCase, JsonRpcException, new_test_user, tagged
from odoo.tools import SQL, mute_logger

from odoo.addons.bus.tests.common import pop_store_version
from odoo.addons.mail.controllers.google_translate import (
    SUPPORTED_LANGUAGES_CACHE,
    GoogleTranslateController,
)
from odoo.addons.mail.tests.common import mail_new_test_user

SAMPLE = {
    "text": "<p>Al mal tiempo, buena cara.</p>",
    "src": "es",
    "en": "<p>To bad weather, good face.</p>",
    "fr": "<p>Au mauvais temps, bonne tête.</p>",
    "nl": "<script src='xss-min.js'/><p onclick='XSS()'>Bij slecht weer, goed gezicht.</p>",
    "lang": {
        "fr": "espagnol",
        "en": "Spanish",
    },
}
# Languages Google translates into, by display language, with an alias (iw) as Google lists
LANGUAGE_NAMES = {
    "en": {"en": "English", "fr": "French", "fr-CA": "French (Canada)", "he": "Hebrew", "iw": "Hebrew"},
    "fr": {"en": "anglais", "fr": "français", "fr-CA": "Français (Canada)", "he": "hébreu", "iw": "hébreu"},
}


def mock_response(fun):
    def wrapper(self, url, data=False, params=False, timeout=5):
        response = requests.Response()
        response.status_code = HTTPStatus.OK
        content = {"data": fun(self, url=url, data=data, params=params)}
        if not content["data"]:
            response.status_code = HTTPStatus.BAD_REQUEST
            content = {"error": {"message": "Mocked Error"}}
        response._content = json.dumps(content).encode()
        return response

    return wrapper


# Google Cloud Translation Documentation: https://cloud.google.com/translate/docs/reference/api-overview?hl=en
@tagged("mail_message")
class TestTranslationController(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("fr_FR")
        cls.env["res.lang"]._activate_lang("en_US")
        cls.env.ref("base.user_admin").write({"lang": "fr_FR"})
        cls.api_key = "VALIDKEY"
        cls.env["ir.config_parameter"].set_bool("mail.use_google_translate_api", True)
        cls.env["ir.config_parameter"].set_str("mail.google_translate_api_key", cls.api_key)
        cls.message = cls.env["mail.message"].create(
            {
                "body": SAMPLE["text"],
                "model": "res.partner",
                "res_id": cls.env.ref("base.user_admin").partner_id.id,
                "message_type": "comment",
            }
        )
        cls.request_count = 0

    @mock_response
    def _patched_post(self, url, data, params, timeout=5):
        self.request_count += 1
        if f"/v2/languages?key={self.api_key}" in url:
            names = LANGUAGE_NAMES.get(data["target"])
            return names and {"languages": [{"language": code, "name": name} for code, name in names.items()]}
        if f"/v2/?key={self.api_key}" in url:
            # Google returns a text already in the target language as is
            text = SAMPLE["text"] if data["target"] == SAMPLE["src"] else SAMPLE[data["target"]]
            translation = {"translatedText": text, "detectedSourceLanguage": SAMPLE["src"]}
            return {"translations": [translation] * len(data["q"])}

    def _mock_translation_request(self, data, user=None, cookies=None):
        """Return the translation of the message ``data["message_id"]``."""
        message_id = data.pop("message_id")
        with patch.object(requests, "post", self._patched_post):
            user = user or self.env.user
            result = self.make_jsonrpc_request(
                "/mail/message/translate",
                dict(data, message_ids=[message_id]),
                cookies=dict({"frontend_lang": user.lang}, **(cookies or {})),
            )
        return result.get(str(message_id))

    def _fetch_supported_languages(self):
        """Return the store values of the languages Google translates into."""
        data = self.make_jsonrpc_request("/mail/store", {"fetch_params": ["/mail/message/translate/languages"]})
        return pop_store_version(data)["Store"]

    def test_update_message(self):
        self.authenticate("admin", "admin")
        result = self._mock_translation_request({"message_id": self.message.id})
        self.assertFalse(result.get("error"))
        self.assertEqual(self.env["mail.message.translation"].search_count([]), 1)
        # The translation records should not be discarded if the body did not change.
        self.make_jsonrpc_request(
            "/mail/message/update_content",
            {"message_id": self.message.id, "update_data": {"body": None, "attachment_ids": []}},
        )
        self.assertEqual(self.env["mail.message.translation"].search_count([]), 1)
        self.make_jsonrpc_request(
            "/mail/message/update_content",
            {
                "message_id": self.message.id,
                "update_data": {"body": "update", "attachment_ids": []},
            },
        )
        self.assertFalse(self.env["mail.message.translation"].search_count([]))

    def test_translation_detects_source_lang(self):
        """The source language is detected by the translation request itself."""
        self.authenticate("admin", "admin")
        with patch.object(requests, "post", wraps=self._patched_post) as mock_post:
            result = self.make_jsonrpc_request("/mail/message/translate", {"message_id": self.message.id})
        self.assertEqual(
            [call.kwargs["data"] for call in mock_post.call_args_list],
            [{"q": self.message.body, "target": "fr"}],
        )
        self.assertEqual(result["body"], SAMPLE["fr"])
        self.assertEqual(result["lang_name"], SAMPLE["lang"]["fr"])

    def test_translation_multi_users(self):
        user_fr = new_test_user(self.env, "user_test_fr", groups="base.group_user", lang="fr_FR")
        user_en = new_test_user(self.env, "user_test_en", groups="base.group_user", lang="en_US")
        user_admin = self.env.ref("base.user_admin")
        for login, target_lang, user in [
            ("user_test_fr", "fr", user_fr),
            ("user_test_en", "en", user_en),
            ("admin", "fr", user_admin),
        ]:
            self.authenticate(login, login)
            result = self._mock_translation_request({"message_id": self.message.id}, user=user)
            self.assertFalse(result.get("error"))
            self.assertEqual(result["body"], SAMPLE[target_lang])
            self.assertEqual(result["lang_name"], SAMPLE["lang"][target_lang])
        # There is one translation record per target language.
        self.assertEqual(self.env["mail.message.translation"].search_count([]), 2)
        # One API request per new target language, which also detects the source.
        self.assertEqual(self.request_count, 2)

    def test_message_in_reader_language(self):
        """A message already in the reader's language is not translated, and its language is
        detected once, also when several tabs translate new messages automatically."""
        self.env["res.lang"]._activate_lang("es_ES")
        user_es = new_test_user(self.env, "user_test_es", groups="base.group_user", lang="es_ES")
        self.authenticate("user_test_es", "user_test_es")
        result = self._mock_translation_request({"message_id": self.message.id}, user=user_es)
        self.assertIsNone(result)
        self.assertEqual(self.request_count, 1)
        result = self._mock_translation_request({"message_id": self.message.id}, user=user_es)
        self.assertIsNone(result)
        self.assertEqual(self.request_count, 1)
        # The language known from a translation in another language is not detected again.
        message = self.message.copy()
        self.authenticate("admin", "admin")
        self._mock_translation_request({"message_id": message.id}, user=self.env.ref("base.user_admin"))
        self.assertEqual(self.request_count, 2)
        self.authenticate("user_test_es", "user_test_es")
        result = self._mock_translation_request({"message_id": message.id}, user=user_es)
        self.assertIsNone(result)
        self.assertEqual(self.request_count, 2)

    def test_translation_regional_lang(self):
        self.env["res.lang"]._activate_lang("zh_CN")
        self.env["res.lang"]._activate_lang("zh_TW")
        alice_user = mail_new_test_user(self.env, "alice_user", lang="zh_CN")
        user_employee = mail_new_test_user(self.env, "user_employee", lang="zh_TW")
        simplified, traditional = "<p>天气不好，笑脸相迎。</p>", "<p>天氣不好，笑臉相迎。</p>"
        with patch.dict(SAMPLE, {"zh": simplified, "zh-CN": simplified, "zh-TW": traditional}):
            for user, body in [(alice_user, simplified), (user_employee, traditional)]:
                self.authenticate(user.login, user.login)
                result = self._mock_translation_request({"message_id": self.message.id}, user=user)
                self.assertEqual(result["body"], body)
        self.assertEqual(
            self.env["mail.message.translation"].search([]).mapped("target_lang"),
            ["zh-CN", "zh-TW"],
        )

    def test_translation_website_visitor(self):
        user_admin = self.env.ref("base.user_admin")
        user_public = self.env.ref("base.public_user")
        user_public.write({'lang': 'en_US'})

        guest = self.env["mail.guest"].create({"name": "Guest"})
        test_group = self.env["discuss.channel"].create({"name": "Group", "channel_type": "group"})
        test_group._add_members(guests=guest, partners=user_admin.partner_id)
        message = self.env["mail.message"].with_user(user_admin).create(
            {
                "body": SAMPLE["text"],
                "model": "discuss.channel",
                "res_id": test_group.id,
                "message_type": "comment",
                "subtype_id": self.env.ref("mail.mt_comment").id,
            }
        )

        result = self._mock_translation_request(
            {"message_id": message.id},
            user=user_public,
            cookies={
                'frontend_lang': 'fr_FR',
                guest._cookie_name: guest._format_auth_cookie(),
            }
        )
        self.assertFalse(result.get("error"))
        self.assertEqual(result["body"], SAMPLE["fr"])
        self.assertEqual(result["lang_name"], SAMPLE["lang"]["fr"])

    @patch.dict(SUPPORTED_LANGUAGES_CACHE, clear=True)
    def test_translation_target_lang(self):
        self.authenticate("admin", "admin")
        result = self._mock_translation_request({"message_id": self.message.id, "target_lang": "en"})
        self.assertEqual(result["body"], SAMPLE["en"])
        self.assertEqual(
            self.env["mail.message.translation"].search([]).mapped("target_lang"),
            ["en"],
        )
        with self.assertRaisesRegex(JsonRpcException, "werkzeug.exceptions.BadRequest"), mute_logger("odoo.http"):
            self._mock_translation_request({"message_id": self.message.id, "target_lang": "de"})

    @patch.dict(SUPPORTED_LANGUAGES_CACHE, clear=True)
    def test_translation_batch(self):
        channel = self.env["discuss.channel"].create({"name": "Group", "channel_type": "group"})
        channel._add_members(users=self.env.ref("base.user_admin"))
        message = channel.message_post(body=SAMPLE["text"], message_type="comment", subtype_xmlid="mail.mt_comment")
        other_message = message.copy()
        self.authenticate("admin", "admin")
        with patch.object(requests, "post", self._patched_post):
            result = self.make_jsonrpc_request(
                "/mail/message/translate",
                {"message_ids": [self.message.id, message.id, other_message.id], "target_lang": "en"},
            )
        self.assertEqual(
            result,
            {
                str(message.id): {"body": SAMPLE["en"], "lang_name": SAMPLE["lang"]["fr"]},
                str(other_message.id): {"body": SAMPLE["en"], "lang_name": SAMPLE["lang"]["fr"]},
            },
            "only the messages of the channels of the user are translated",
        )
        self.assertEqual(
            self.env["mail.message.translation"].search([]).mapped("message_id"),
            message | other_message,
        )
        self.assertEqual(
            self.request_count,
            3,
            "the languages in English and French, then the messages translated in one call",
        )

    @patch.dict(SUPPORTED_LANGUAGES_CACHE, clear=True)
    def test_translation_batch_only_readable_messages(self):
        portal_user = new_test_user(self.env, "user_test_portal", groups="base.group_portal", lang="fr_FR")
        channel = self.env["discuss.channel"].create({"name": "Group", "channel_type": "group"})
        channel._add_members(users=portal_user)
        readable_message = channel.message_post(
            body=SAMPLE["text"], message_type="comment", subtype_xmlid="mail.mt_comment"
        )
        self.authenticate("user_test_portal", "user_test_portal")
        with patch.object(requests, "post", self._patched_post):
            result = self.make_jsonrpc_request(
                "/mail/message/translate",
                {"message_ids": [self.message.id, readable_message.id]},
                cookies={"frontend_lang": "fr_FR"},
            )
        self.assertEqual(
            result,
            {str(readable_message.id): {"body": SAMPLE["fr"], "lang_name": SAMPLE["lang"]["fr"]}},
        )

    @patch("odoo.addons.mail.controllers.google_translate.GOOGLE_TRANSLATE_BATCH_SIZE", 1)
    def test_translation_batch_service_unavailable(self):
        channel = self.env["discuss.channel"].create({"name": "Group", "channel_type": "group"})
        channel._add_members(users=self.env.ref("base.user_admin"))
        message = channel.message_post(body=SAMPLE["text"], message_type="comment", subtype_xmlid="mail.mt_comment")
        other_message = message.copy()
        last_message = message.copy()
        self.authenticate("admin", "admin")

        def unreachable_post(*args, **kwargs):
            self.request_count += 1
            raise requests.exceptions.ConnectionError()

        with patch.object(requests, "post", unreachable_post):
            result = self.make_jsonrpc_request(
                "/mail/message/translate", {"message_ids": [message.id, other_message.id, last_message.id]}
            )
        self.assertEqual(set(result), {str(message.id), str(other_message.id), str(last_message.id)})
        self.assertTrue(all(translation["error"] for translation in result.values()))
        self.assertEqual(self.request_count, 1, "the service is not called again once it failed")

    @patch.dict(SUPPORTED_LANGUAGES_CACHE, clear=True)
    def test_translation_target_lang_is_unlisted_default_lang(self):
        self.env["res.lang"]._activate_lang("kab_DZ")
        user_kab = new_test_user(self.env, "user_test_kab", groups="base.group_user", lang="kab_DZ")
        self.authenticate("user_test_kab", "user_test_kab")
        with patch.dict(SAMPLE, {"kab": "<p>Akud n diri, udem yelhan.</p>"}):
            result = self._mock_translation_request(
                {"message_id": self.message.id, "target_lang": "kab"}, user=user_kab
            )
        self.assertEqual(result["body"], "<p>Akud n diri, udem yelhan.</p>")

    @patch.dict(SUPPORTED_LANGUAGES_CACHE, clear=True)
    def test_supported_languages(self):
        self.authenticate("admin", "admin")
        with patch.object(requests, "post", self._patched_post):
            for _ in range(2):
                self.assertEqual(
                    self._fetch_supported_languages(),
                    {
                        "translationDefaultLang": "fr",
                        "translationLanguages": [
                            ["en", "anglais"],
                            ["fr", "français"],
                            ["fr-CA", "Français (Canada)"],
                            ["he", "hébreu"],
                        ],
                    },
                    "the languages are named in the language of the user, without aliases",
                )
        self.assertEqual(self.request_count, 2, "the languages are fetched once per display language")

    @patch.dict(SUPPORTED_LANGUAGES_CACHE, clear=True)
    def test_supported_languages_unlisted_display_lang(self):
        self.env["res.lang"]._activate_lang("sr@latin")
        new_test_user(self.env, "user_test_sr", groups="base.group_user", lang="sr@latin")
        self.authenticate("user_test_sr", "user_test_sr")
        with patch.object(requests, "post", self._patched_post):
            for _ in range(2):
                self.assertEqual(
                    self._fetch_supported_languages(),
                    {
                        "translationDefaultLang": "sr@latin",
                        "translationLanguages": [
                            ["en", "English"],
                            ["fr", "French"],
                            ["fr-CA", "French (Canada)"],
                            ["he", "Hebrew"],
                        ],
                    },
                    "the languages are named in English",
                )
        self.assertEqual(self.request_count, 1, "the unlisted display language is not requested")

    def test_invalid_api_key(self):
        self.env["ir.config_parameter"].set_str("mail.google_translate_api_key", "INVALIDKEY")
        test_user = new_test_user(self.env, login="test_user", password="test_user")
        self.authenticate(test_user.login, test_user.password)
        result = self._mock_translation_request({"message_id": self.message.id})
        self.assertNotIn("body", result)
        self.assertNotIn("lang_name", result)
        self.assertTrue(result["error"])

    def test_html_sanitization(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        user_nl = new_test_user(self.env, "user_test_nl", groups="base.group_user", lang="nl_NL")
        self.authenticate("user_test_nl", "user_test_nl")
        result = self._mock_translation_request({"message_id": self.message.id}, user=user_nl)
        self.assertFalse(result.get("error"))
        self.assertHTMLEqual(result["body"], "<p>Bij slecht weer, goed gezicht.</p>")
        translation = self.env["mail.message.translation"].search([])
        self.assertEqual(len(translation), 1)
        self.assertHTMLEqual(translation.body, "<p>Bij slecht weer, goed gezicht.</p>")

    def test_translation_in_progress(self):
        """A message that another request is translating, such as another tab translating new
        messages automatically, is not translated again: the request waits for the translation
        and reads it."""
        self.env["res.lang"]._activate_lang("nl_NL")
        user_nl = new_test_user(self.env, "user_test_nl", groups="base.group_user", lang="nl_NL")
        stored = self.env["mail.message.translation"].create(
            {
                "body": "<p>Bij slecht weer, een goed gezicht.</p>",
                "message_id": self.message.id,
                "source_lang": SAMPLE["src"],
                "target_lang": "nl",
            }
        )
        self.authenticate("user_test_nl", "user_test_nl")
        get_committed_translations = GoogleTranslateController._get_committed_translations
        lock_available = []

        def get_committed_translations_under_lock(controller, messages, target_lang):
            other_cr.execute(
                SQL(
                    "SELECT pg_try_advisory_xact_lock(hashtext(%s))",
                    f"mail.message.translation({self.message.id}, nl)",
                )
            )
            lock_available.append(other_cr.fetchone()[0])
            return get_committed_translations(controller, messages, target_lang)

        with (
            # Searches in the request's transaction miss a translation stored after it started.
            patch.object(
                self.registry["mail.message.translation"],
                "search",
                lambda records, *args, **kwargs: records.browse(),
            ),
            # The new cursor of the request shares the test transaction, which sees the translation
            # with or without the lock: another transaction checks that the request holds it.
            patch.object(
                GoogleTranslateController,
                "_get_committed_translations",
                get_committed_translations_under_lock,
            ),
            db_connect(self.env.cr.dbname).cursor() as other_cr,
            self.assertNoLogs("odoo.sql_db", "ERROR"),
        ):
            result = self._mock_translation_request({"message_id": self.message.id}, user=user_nl)
        self.assertEqual(lock_available, [False])
        self.assertFalse(result.get("error"))
        self.assertEqual(result["body"], stored.body)
        self.assertEqual(self.request_count, 0)
        self.assertEqual(self.env["mail.message.translation"].search_count([]), 1)

    def test_access_right(self):
        """ Public translates messages it can read (public channel comment), not
        internal notes nor messages of documents it cannot read. """
        channel = self.env["discuss.channel"]._create_channel(group_id=None, name="Public Channel")
        comment = channel.message_post(body=SAMPLE["text"], subtype_xmlid="mail.mt_comment")
        note = channel.message_post(body=SAMPLE["text"], subtype_xmlid="mail.mt_note")
        result = self._mock_translation_request({"message_id": comment.id})
        self.assertEqual(result["body"], SAMPLE["en"])
        for message in note + self.message:
            self.assertIsNone(self._mock_translation_request({"message_id": message.id}))
        new_test_user(self.env, "user_test_portal", groups="base.group_portal", lang="fr_FR")
        self.authenticate("user_test_portal", "user_test_portal")
        self.assertIsNone(self._mock_translation_request({"message_id": self.message.id}))
        # user notifications are private to their recipients, even on readable documents
        notification = self.env.ref("base.partner_admin").message_notify(
            body=SAMPLE["text"], partner_ids=self.env.ref("base.partner_admin").ids,
        )
        new_test_user(self.env, "user_test_internal", groups="base.group_user", lang="fr_FR")
        self.authenticate("user_test_internal", "user_test_internal")
        self.assertIsNone(self._mock_translation_request({"message_id": notification.id}))

    def test_unknown_language(self):
        self.authenticate("admin", "admin")
        with patch.dict(SAMPLE, {"src": "unknown_by_babel_but_known_by_google_api"}):
            result = self._mock_translation_request(
                {"message_id": self.message.id}, user=self.env.ref("base.user_admin")
            )
        self.assertEqual(result["body"], "<p>Au mauvais temps, bonne tête.</p>")

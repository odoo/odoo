# Part of Odoo. See LICENSE file for full copyright and licensing details.

import babel
import requests
from werkzeug.exceptions import BadRequest

from odoo import _
from odoo.addons.mail.tools.discuss import mail_route
from odoo.fields import Domain
from odoo.http import request, Controller
from odoo.tools import SQL

# Google Translate lists these languages under another code, and rejects an unlisted region
# instead of falling back to the language.
GOOGLE_LANG_CODES = {
    "fr_CA": "fr-CA",
    "nb_NO": "no",
    "pt_AO": "pt-PT",
    "pt_PT": "pt-PT",
    "zh_CN": "zh-CN",
    "zh_HK": "zh-TW",
    "zh_TW": "zh-TW",
}
# Google lists these codes next to another code of the same language, under the same name.
GOOGLE_LANG_ALIASES = {"iw", "jw", "zh"}
# The supported languages rarely change: they are fetched once per api key and display language.
SUPPORTED_LANGUAGES_CACHE = {}


class GoogleTranslateController(Controller):
    @mail_route("/mail/message/translate", type="jsonrpc", auth="public")
    def translate(self, message_id, target_lang=None):
        # sudo: ir.config_parameter - read keys are hard-coded and values are only used for server requests
        ir_config = request.env["ir.config_parameter"].sudo()
        if not ir_config.get_bool("mail.use_google_translate_api"):
            return
        # sudo message search (for public users), then check actual access
        message_su = request.env["mail.message"].sudo().search(Domain("id", "=", message_id))
        message = message_su._get_with_access()
        if not message:
            raise request.not_found()
        return self._translate_messages(message, target_lang).get(message.id)

    @mail_route("/mail/message/translate/batch", type="jsonrpc", auth="public")
    def translate_batch(self, message_ids, target_lang=None):
        """Return the translation of the given messages that can be translated, by message id."""
        # sudo: ir.config_parameter - read keys are hard-coded and values are only used for server requests
        if not request.env["ir.config_parameter"].sudo().get_bool("mail.use_google_translate_api"):
            return {}
        # sudo message search (for public users), then check actual access
        messages_su = request.env["mail.message"].sudo().search(Domain("id", "in", message_ids))
        return self._translate_messages(messages_su._get_with_access(), target_lang)

    def _translate_messages(self, messages, target_lang):
        default_lang = self._get_default_target_lang()
        if target_lang and target_lang != default_lang:
            try:
                languages = self._get_supported_languages(default_lang)
            except requests.exceptions.RequestException:
                error = _("Translation service unavailable")
                return {message_id: {"error": error} for message_id in messages.ids}
            if target_lang not in dict(languages):
                raise BadRequest()
        target_lang = target_lang or default_lang
        if not target_lang:
            return {}
        # avoid translating messages sent by the current public user/guest author,
        # as the translation would be costly and unnecessary since created by the user himself
        if request.env.user._is_public():
            messages = messages.filtered(
                lambda message: not message.is_current_user_or_guest_author
            )
        domain = [("message_id", "in", messages.ids)]
        # sudo: mail.message.translation - searching translations of messages that can be read with standard ACL
        translations = request.env["mail.message.translation"].sudo().search(domain)
        source_lang_by_message_id = {t.message_id.id: t.source_lang for t in translations}
        translation_by_message_id = {
            t.message_id.id: t for t in translations if t.target_lang == target_lang
        }
        request_lang = self._get_request_lang()
        result = {}
        service_error = None
        for message in messages:
            translation = translation_by_message_id.get(message.id)
            if not translation:
                if service_error:
                    result[message.id] = {"error": service_error}
                    continue
                # Paid API calls: a concurrent request waits for the translation and reads it.
                request.env.cr.execute(SQL(
                    "SELECT pg_advisory_xact_lock(hashtext(%s))",
                    f"mail.message.translation({message.id}, {target_lang})",
                ))
                translation = self._get_committed_translation(message, target_lang)
            if not translation:
                try:
                    if not (source_lang := source_lang_by_message_id.get(message.id)):
                        source_lang = self._detect_source_lang(message)
                    # A message already in the target language is stored as is, so its language is detected once.
                    body = message.body
                    if source_lang != target_lang:
                        body = self._get_translation(str(message.body), source_lang, target_lang)
                    # sudo: mail.message.translation - create translation of a message that can be read with standard ACL
                    vals = {
                        "body": body,
                        "message_id": message.id,
                        "source_lang": source_lang,
                        "target_lang": target_lang,
                    }
                    translation = request.env["mail.message.translation"].sudo().create(vals)
                except requests.exceptions.RequestException:
                    service_error = _("Translation service unavailable")
                    result[message.id] = {"error": service_error}
                    continue
            if translation["source_lang"] == target_lang:
                continue
            try:
                lang_name = babel.Locale(translation["source_lang"]).get_display_name(request_lang)
            except babel.UnknownLocaleError:
                lang_name = translation["source_lang"]
            result[message.id] = {
                "body": translation["body"],
                "lang_name": lang_name,
            }
        return result

    @mail_route("/mail/message/translate/languages", type="jsonrpc", auth="public")
    def translate_languages(self):
        # sudo: ir.config_parameter - read keys are hard-coded and values are only used for server requests
        if not request.env["ir.config_parameter"].sudo().get_bool("mail.use_google_translate_api"):
            return
        default_lang = self._get_default_target_lang()
        try:
            languages = self._get_supported_languages(default_lang)
        except requests.exceptions.RequestException:
            return {"error": _("Translation service unavailable")}
        return {"default_lang": default_lang, "languages": languages}

    def _get_default_target_lang(self):
        request_lang = self._get_request_lang()
        return request_lang and GOOGLE_LANG_CODES.get(request_lang, request_lang.split("_")[0])

    def _get_request_lang(self):
        if request.env.user._is_public():
            return request.cookies.get("frontend_lang")
        return request.env.user.lang

    def _get_supported_languages(self, display_lang):
        """Return the ``[code, name]`` of the languages Google translates into, named in
        ``display_lang`` when it is one of them, in English otherwise."""
        languages = self._fetch_supported_languages("en")
        if display_lang and display_lang != "en" and display_lang in dict(languages):
            languages = self._fetch_supported_languages(display_lang)
        return languages

    def _fetch_supported_languages(self, display_lang):
        # sudo: ir.config_parameter - the key is part of the cache key so that a new key refetches the languages
        api_key = request.env["ir.config_parameter"].sudo().get_str("mail.google_translate_api_key")
        if (api_key, display_lang) not in SUPPORTED_LANGUAGES_CACHE:
            response = self._post(endpoint="languages", data={"target": display_lang})
            SUPPORTED_LANGUAGES_CACHE[api_key, display_lang] = sorted(
                (
                    [lang["language"], lang["name"]]
                    for lang in response.json()["data"]["languages"]
                    if lang["language"] not in GOOGLE_LANG_ALIASES
                ),
                key=lambda lang: (lang[1].casefold(), lang[0]),
            )
        return SUPPORTED_LANGUAGES_CACHE[api_key, display_lang]

    def _get_committed_translation(self, message, target_lang):
        # A new transaction sees the translations stored after the request's transaction started.
        with request.env.registry.cursor() as cr:
            cr.execute(SQL(
                "SELECT body, source_lang FROM mail_message_translation WHERE message_id = %s AND target_lang = %s",
                message.id,
                target_lang,
            ))
            return cr.dictfetchone()

    def _detect_source_lang(self, message):
        # sudo: mail.message.translation - searching translations of a message that can be read with standard ACL
        translation = request.env["mail.message.translation"].sudo().search([("message_id", "=", message.id)], limit=1)
        if translation:
            return translation.source_lang
        response = self._post(endpoint="detect", data={"q": str(message.body)})
        return response.json()["data"]["detections"][0][0]["language"]

    def _get_translation(self, body, source_lang, target_lang):
        response = self._post(data={"q": body, "target": target_lang, "source": source_lang})
        return response.json()["data"]["translations"][0]["translatedText"]

    def _post(self, endpoint="", data=None):
        # sudo: ir.config_parameter - reading google translate api key, using it to make the request
        api_key = request.env["ir.config_parameter"].sudo().get_str("mail.google_translate_api_key")
        url = f"https://translation.googleapis.com/language/translate/v2/{endpoint}?key={api_key}"
        response = requests.post(url, data=data, timeout=3)
        response.raise_for_status()
        return response

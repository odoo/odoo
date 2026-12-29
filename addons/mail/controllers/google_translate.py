# Part of Odoo. See LICENSE file for full copyright and licensing details.

import babel
import requests
from werkzeug.exceptions import BadRequest

from odoo import _
from odoo.fields import Domain
from odoo.http import request
from odoo.tools import SQL, split_every

from odoo.addons.mail.controllers.store import StoreController
from odoo.addons.mail.tools.discuss import Store, mail_route
from odoo.addons.mail.tools.store_handler import store_handler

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
# Google translates at most this many texts per request.
GOOGLE_TRANSLATE_BATCH_SIZE = 128
# The supported languages rarely change: they are fetched once per api key and display language.
SUPPORTED_LANGUAGES_CACHE = {}


def get_google_lang_code(lang):
    """Return the code Google Translate uses for the ``res.lang`` code ``lang``."""
    return GOOGLE_LANG_CODES.get(lang, lang.split("_")[0])


class GoogleTranslateController(StoreController):
    @mail_route("/mail/message/translate", type="jsonrpc", auth="public")
    def translate(self, message_ids, target_lang=None):
        """Return the translation of the given messages by message id."""
        # sudo: ir.config_parameter - read keys are hard-coded and values are only used for server requests
        if not request.env["ir.config_parameter"].sudo().get_bool("mail.use_google_translate_api"):
            return {}
        # sudo message search (for public users), then check actual access
        messages_su = request.env["mail.message"].sudo().search(Domain("id", "in", message_ids))
        if len(messages_su) > 1:
            # Paid API calls: a batch only translates the caller's own conversations, not any readable message.
            messages_su = messages_su.filtered(lambda message: message.model == "discuss.channel")
            channels = request.env["discuss.channel"].search(
                [("id", "in", messages_su.mapped("res_id")), ("is_member", "=", True)]
            )
            messages_su = messages_su.filtered(lambda message: message.res_id in channels.ids)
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
            messages = messages.filtered(lambda message: not message.is_current_user_or_guest_author)
        domain = [("message_id", "in", messages.ids)]
        # sudo: mail.message.translation - searching translations of messages that can be read with standard ACL
        translations = request.env["mail.message.translation"].sudo().search(domain)
        source_lang_by_message_id = {t.message_id.id: t.source_lang for t in translations}
        translation_by_message_id = {t.message_id.id: t for t in translations if t.target_lang == target_lang}
        missing = messages.filtered(lambda message: message.id not in translation_by_message_id)
        service_error = None
        if missing:
            # Paid API calls: a concurrent request waits for the translations and reads them. Locking
            # in id order keeps two batches of the same messages from waiting on each other.
            request.env.cr.execute(
                SQL(
                    """SELECT pg_advisory_xact_lock(hashtext(key))
                     FROM unnest(%s::text[]) WITH ORDINALITY AS t(key, n)
                 ORDER BY n""",
                    [f"mail.message.translation({message_id}, {target_lang})" for message_id in sorted(missing.ids)],
                )
            )
            translation_by_message_id.update(self._get_committed_translations(missing, target_lang))
            missing = missing.filtered(lambda message: message.id not in translation_by_message_id)
            # A message already in the target language is stored as is, so its language is detected once.
            vals_list = [
                {"body": message.body, "message_id": message.id, "source_lang": target_lang, "target_lang": target_lang}
                for message in missing
                if source_lang_by_message_id.get(message.id) == target_lang
            ]
            to_translate = missing.filtered(lambda message: source_lang_by_message_id.get(message.id) != target_lang)
            try:
                for batch in split_every(GOOGLE_TRANSLATE_BATCH_SIZE, to_translate.ids, to_translate.browse):
                    translated = self._get_translations([str(message.body) for message in batch], target_lang)
                    for message, (body, source_lang) in zip(batch, translated):
                        vals_list.append(
                            {
                                "body": message.body if source_lang == target_lang else body,
                                "message_id": message.id,
                                "source_lang": source_lang,
                                "target_lang": target_lang,
                            }
                        )
            except requests.exceptions.RequestException:
                service_error = _("Translation service unavailable")
            # sudo: mail.message.translation - create translations of messages readable with standard ACL
            for translation in request.env["mail.message.translation"].sudo().create(vals_list):
                translation_by_message_id[translation.message_id.id] = translation
        request_lang = self._get_request_lang()
        result = {}
        for message in messages:
            translation = translation_by_message_id.get(message.id)
            if not translation:
                result[message.id] = {"error": service_error}
                continue
            if translation["source_lang"] == target_lang:
                continue
            try:
                lang_name = babel.Locale(translation["source_lang"]).get_display_name(request_lang or "en")
            except babel.UnknownLocaleError:
                lang_name = translation["source_lang"]
            result[message.id] = {
                "body": translation["body"],
                "lang_name": lang_name,
            }
        return result

    @store_handler("/mail/message/translate/languages", audience="everyone")
    def store_translate_languages(self, store: Store):
        # sudo: ir.config_parameter - read keys are hard-coded and values are only used for server requests
        if not request.env["ir.config_parameter"].sudo().get_bool("mail.use_google_translate_api"):
            return
        default_lang = self._get_default_target_lang()
        try:
            languages = self._get_supported_languages(default_lang)
        except requests.exceptions.RequestException:
            # the client requests them again the next time the languages are shown
            return
        store.add_global_values(translationDefaultLang=default_lang, translationLanguages=languages)

    def _get_default_target_lang(self):
        request_lang = self._get_request_lang()
        return request_lang and get_google_lang_code(request_lang)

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
            SUPPORTED_LANGUAGES_CACHE[api_key, display_lang] = [
                [lang["language"], lang["name"]]
                for lang in response.json()["data"]["languages"]
                if lang["language"] not in GOOGLE_LANG_ALIASES
            ]
        return SUPPORTED_LANGUAGES_CACHE[api_key, display_lang]

    def _get_committed_translations(self, messages, target_lang):
        # A new transaction sees the translations stored after the request's transaction started.
        with request.env.registry.cursor() as cr:
            cr.execute(
                SQL(
                    """SELECT message_id, body, source_lang FROM mail_message_translation
                    WHERE message_id = ANY(%s) AND target_lang = %s""",
                    messages.ids,
                    target_lang,
                )
            )
            return {translation["message_id"]: translation for translation in cr.dictfetchall()}

    def _get_translations(self, bodies, target_lang):
        """Return the ``(translation, source language)`` of each of ``bodies``, in one call that
        also detects their language."""
        response = self._post(data={"q": bodies, "target": target_lang})
        return [
            (translation["translatedText"], translation["detectedSourceLanguage"])
            for translation in response.json()["data"]["translations"]
        ]

    def _post(self, endpoint="", data=None):
        # sudo: ir.config_parameter - reading google translate api key, using it to make the request
        api_key = request.env["ir.config_parameter"].sudo().get_str("mail.google_translate_api_key")
        url = f"https://translation.googleapis.com/language/translate/v2/{endpoint}?key={api_key}"
        response = requests.post(url, data=data, timeout=3)
        response.raise_for_status()
        return response

# Part of Odoo. See LICENSE file for full copyright and licensing details.

import babel
import requests

from odoo import _
from odoo.addons.mail.tools.discuss import mail_route
from odoo.fields import Domain
from odoo.http import request, Controller
from odoo.tools import SQL

# Google Translate rejects an unlisted region instead of falling back to the language.
GOOGLE_LANG_CODES = {
    "fr_CA": "fr-CA",
    "pt_AO": "pt-PT",
    "pt_PT": "pt-PT",
    "zh_CN": "zh-CN",
    "zh_HK": "zh-TW",
    "zh_TW": "zh-TW",
}


class GoogleTranslateController(Controller):
    @mail_route("/mail/message/translate", type="jsonrpc", auth="public")
    def translate(self, message_id):
        # sudo: ir.config_parameter - read keys are hard-coded and values are only used for server requests
        ir_config = request.env["ir.config_parameter"].sudo()
        if not ir_config.get_bool("mail.use_google_translate_api"):
            return
        # sudo message search (for public users), then check actual access
        message_su = request.env["mail.message"].sudo().search(Domain("id", "=", message_id))
        message = message_su._get_with_access()
        if not message:
            raise request.not_found()
        if request.env.user._is_public():
            # avoid translating messages sent by the current public user/guest author,
            # as the translation would be costly and unnecessary since created by the user himself
            if message.is_current_user_or_guest_author:
                return
            request_lang = request.cookies.get("frontend_lang")
        else:
            request_lang = request.env.user.lang
        if not request_lang:
            return
        target_lang = GOOGLE_LANG_CODES.get(request_lang, request_lang.split("_")[0])
        domain = [("message_id", "=", message.id), ("target_lang", "=", target_lang)]
        # sudo: mail.message.translation - searching translations of a message that can be read with standard ACL
        translation = request.env["mail.message.translation"].sudo().search_fetch(domain)
        if not translation:
            # Paid API calls: a concurrent request waits for the translation and reads it.
            request.env.cr.execute(SQL(
                "SELECT pg_advisory_xact_lock(hashtext(%s))",
                f"mail.message.translation({message.id}, {target_lang})",
            ))
            translation = self._get_committed_translation(message, target_lang)
        if not translation:
            try:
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
                return {"error": _("Translation service unavailable")}
        if translation["source_lang"] == target_lang:
            return
        try:
            lang_name = babel.Locale(translation["source_lang"]).get_display_name(request_lang)
        except babel.UnknownLocaleError:
            lang_name = translation["source_lang"]
        return {
            "body": translation["body"],
            "lang_name": lang_name,
        }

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
        translation = (
            request.env["mail.message.translation"]
            .sudo()
            .search_fetch([("message_id", "=", message.id)], ["source_lang"], limit=1)
        )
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

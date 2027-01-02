# Part of Odoo. See LICENSE file for full copyright and licensing details.

import babel
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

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


class MailMessageTranslation(models.Model):
    _name = 'mail.message.translation'
    _description = "Message Translation"

    message_id = fields.Many2one("mail.message", "Message", required=True, ondelete="cascade")
    source_lang = fields.Char(
        "Source Language", required=True, help="Result of the language detection based on its content."
    )
    target_lang = fields.Char(
        "Target Language",
        required=True,
        help="Language code used as the target for the translation request.",
    )
    body = fields.Html(
        "Translation Body", required=True, sanitize_style=True, help="String received from the translation request."
    )
    create_date = fields.Datetime(index=True)

    _unique = models.UniqueIndex("(message_id, target_lang)")

    @api.autovacuum
    def _gc_translations(self):
        treshold = fields.Datetime().now() - relativedelta(weeks=2)
        self.search([("create_date", "<", treshold)]).unlink()

    @api.model
    def _get_request_lang(self, frontend_lang):
        """Return the language the current user or guest reads messages in.

        :param str frontend_lang: language of the website the request comes from
        """
        return frontend_lang if self.env.user._is_public() else self.env.user.lang

    @api.model
    def _get_target_lang(self, lang):
        """Return the code Google Translate uses for the ``res.lang`` code ``lang``."""
        return GOOGLE_LANG_CODES.get(lang, lang.split("_")[0])

    @api.model
    def _get_source_lang_name(self, source_lang, request_lang):
        """Return the name of the given source language, in the given language or in English."""
        try:
            return babel.Locale(source_lang).get_display_name(request_lang or "en")
        except babel.UnknownLocaleError:
            return source_lang

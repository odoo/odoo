from odoo.http import route

from odoo.addons.mail.controllers.google_translate import GoogleTranslateController


class GoogleTranslateCorsController(GoogleTranslateController):
    @route(
        "/im_livechat/cors/message/translate",
        methods=["POST"],
        type="jsonrpc",
        auth="force_guest",
        save_session=False,
        cors="*",
    )
    def livechat_message_translate(self, guest_token, message_id, **kwargs):
        return self.translate(message_id, **kwargs)

    @route(
        "/im_livechat/cors/message/translate/batch",
        methods=["POST"],
        type="jsonrpc",
        auth="force_guest",
        save_session=False,
        cors="*",
    )
    def livechat_message_translate_batch(self, guest_token, message_ids, **kwargs):
        return self.translate_batch(message_ids, **kwargs)

    @route(
        "/im_livechat/cors/message/translate/languages",
        methods=["POST"],
        type="jsonrpc",
        auth="force_guest",
        save_session=False,
        cors="*",
    )
    def livechat_message_translate_languages(self, guest_token):
        return self.translate_languages()

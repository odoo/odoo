# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import http
from odoo.http import request
from odoo.addons.mail.tools.discuss import mail_route


class LinkPreviewController(http.Controller):
    @mail_route("/mail/link_preview", methods=["POST"], type="jsonrpc", auth="public")
    def mail_link_preview(self, message_id):
        if not request.env["mail.link.preview"]._is_link_preview_enabled():
            return
        guest = request.env["mail.guest"]._get_guest_from_context()
        # sudo: mail.message - previews are part of the content, access is checked by _get_with_update_access
        message = guest.env["mail.message"].sudo().search([("id", "=", int(message_id))])._get_with_update_access()
        if not message:
            return
        guest.env["mail.link.preview"].sudo()._create_from_message_and_notify(
            message, request_url=request.httprequest.url_root
        )

    @mail_route("/mail/link_preview/hide", methods=["POST"], type="jsonrpc", auth="public")
    def mail_link_preview_hide(self, message_link_preview_ids):
        guest = request.env["mail.guest"]._get_guest_from_context()
        # sudo: mail.message.link.preview - previews are part of message content, access is checked below
        link_preview_sudo = guest.env["mail.message.link.preview"].sudo().search([("id", "in", message_link_preview_ids)])
        messages_su = link_preview_sudo.message_id
        if messages_su != messages_su._get_with_update_access():
            return
        link_preview_sudo._hide_and_notify()

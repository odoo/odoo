# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.http import request

from odoo.addons.mail.controllers.webclient import WebclientController
from odoo.addons.mail.tools.discuss import Store
from odoo.addons.mail.tools.store_handler import store_handler


class MailboxController(WebclientController):
    @classmethod
    def _update_bookmark(cls, store, message_id, bookmarked):
        bookmark_messages = request.env["mail.message"]
        if message := cls._get_message_with_access(message_id, mode="read"):
            command = Command.link if bookmarked else Command.unlink
            # sudo: mail.message - users can bookmark messages they can read
            message.sudo().bookmarked_partner_ids = [command(request.env.user.partner_id.id)]
            bookmark_messages |= message
        cls._send_bookmark_update(store, bookmark_messages, bookmarked=bookmarked)

    @classmethod
    def _send_bookmark_update(cls, store, messages, bookmarked=False):
        if not messages:
            return
        bus_store = Store(bus_channel=request.env.user)
        channels = request.env["discuss.channel"]
        if bookmarked:
            # the bookmark tab shows the name and avatar of a chat, that come from its members
            channel_ids = messages.filtered(lambda m: m.model == "discuss.channel").mapped("res_id")
            if channel_ids:
                channels = channels.search_fetch([("id", "in", channel_ids)])
        for cur_store in [store, bus_store]:
            if bookmarked:
                # the message joins the bookmark tab: it needs the inbox fields (e.g. module icon),
                # that are not loaded with the messages of a chatter
                cur_store.add(
                    messages,
                    "_store_message_fields",
                    fields_params={"inbox_fields": True},
                )
                if channels:
                    cur_store.add(channels, "_store_channel_fields")
            else:
                cur_store.add(messages, lambda res: res.attr("is_bookmarked", version=False))

    @store_handler("add_bookmark", readonly=False)
    def store_add_bookmark(self, store: Store, message_id):
        self._update_bookmark(store, message_id, bookmarked=True)

    @store_handler("remove_bookmark", readonly=False)
    def store_remove_bookmark(self, store: Store, message_id):
        self._update_bookmark(store, message_id, bookmarked=False)

    @store_handler("remove_all_bookmarks", readonly=False)
    def store_remove_all_bookmarks(self, store: Store):
        # sudo: mail.message - users can remove their bookmarks
        messages_su = (
            request.env["mail.message"].sudo().search_fetch([("is_bookmarked", "=", True)])
        )
        messages_su.bookmarked_partner_ids = [Command.unlink(request.env.user.partner_id.id)]
        self._send_bookmark_update(store, messages_su)

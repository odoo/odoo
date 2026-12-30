import { Store } from "@mail/../tests/mock_server/store";
import { registerStoreHandler } from "@mail/../tests/mock_server/store_handler";

import { Command } from "@web/../tests/web_test_helpers";

// Mirrors the store handlers of `mail/controllers/mailbox.py` (MailboxController).

function _send_bookmark_update(store, messageIds, bookmarked = false) {
    /** @type {import("mock_models").BusBus} */
    const BusBus = this.env["bus.bus"];
    /** @type {import("mock_models").DiscussChannel} */
    const DiscussChannel = this.env["discuss.channel"];
    /** @type {import("mock_models").MailMessage} */
    const MailMessage = this.env["mail.message"];
    /** @type {import("mock_models").ResPartner} */
    const ResPartner = this.env["res.partner"];
    if (!messageIds.length) {
        return;
    }
    const bus_store = new Store();
    const channelIds = bookmarked
        ? MailMessage.browse(messageIds)
              .filter((message) => message.model === "discuss.channel")
              .map((message) => message.res_id)
        : [];
    for (const cur_store of [store, bus_store]) {
        if (channelIds.length) {
            cur_store.add(DiscussChannel.browse(channelIds), "_store_channel_fields");
        }
        for (const message_id of messageIds) {
            if (bookmarked) {
                cur_store.add(MailMessage.browse(message_id), "_store_message_fields", {
                    fields_params: { inbox_fields: true },
                });
                continue;
            }
            cur_store.add(MailMessage.browse(message_id), (r) =>
                r.attr("is_bookmarked", (m) =>
                    Boolean(m.bookmarked_partner_ids?.includes(this.env.user?.partner_id))
                )
            );
        }
    }
    const [partner] = ResPartner.read(this.env.user.partner_id);
    BusBus._sendone(partner, "mail.record/insert", bus_store.as_dict());
}

registerStoreHandler(
    "add_bookmark",
    function store_add_bookmark(store, params) {
        /** @type {import("mock_models").MailMessage} */
        const MailMessage = this.env["mail.message"];
        const [message] = MailMessage.browse(params.message_id);
        MailMessage.write(message.id, {
            bookmarked_partner_ids: [Command.link(this.env.user.partner_id)],
        });
        _send_bookmark_update.call(this, store, [message.id], true);
    },
    { readonly: false }
);

registerStoreHandler(
    "remove_bookmark",
    function store_remove_bookmark(store, params) {
        /** @type {import("mock_models").MailMessage} */
        const MailMessage = this.env["mail.message"];
        const [message] = MailMessage.browse(params.message_id);
        MailMessage.write(message.id, {
            bookmarked_partner_ids: [Command.unlink(this.env.user.partner_id)],
        });
        _send_bookmark_update.call(this, store, [message.id]);
    },
    { readonly: false }
);

registerStoreHandler(
    "remove_all_bookmarks",
    function store_remove_all_bookmarks(store) {
        /** @type {import("mock_models").MailMessage} */
        const MailMessage = this.env["mail.message"];
        const messages = MailMessage._filter([
            ["bookmarked_partner_ids", "in", this.env.user.partner_id],
        ]);
        MailMessage.write(
            messages.map((message) => message.id),
            { bookmarked_partner_ids: [Command.unlink(this.env.user.partner_id)] }
        );
        _send_bookmark_update.call(
            this,
            store,
            messages.map((message) => message.id)
        );
    },
    { readonly: false }
);

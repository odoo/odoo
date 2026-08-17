import { DiscussChannel } from "@mail/discuss/core/common/discuss_channel_model";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").DiscussChannel} */
const discussChannelPatch = {
    setup() {
        super.setup(...arguments);
        // Refresh the "in a meeting" status: meetings may have changed since the last fetch
        this.onChange(
            () => [this.channel_type === "chat" && this.isDisplayed && this.correspondentPartner],
            (partner) => {
                if (partner) {
                    this.store.fetchStoreData("res.partner", { id: partner.id });
                }
            }
        );
    },
};
patch(DiscussChannel.prototype, discussChannelPatch);

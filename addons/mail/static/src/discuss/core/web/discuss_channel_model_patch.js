import { DiscussChannel } from "@mail/discuss/core/common/discuss_channel_model";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").DiscussChannel} */
const discussChannelPatch = {
    setup() {
        super.setup(...arguments);
        this.isDisplayedInDiscussAppDesktop = this.computed(() =>
            Boolean(
                this.discussAppAsThread &&
                    this.store.discuss.isActive &&
                    !this.store.env.services.ui.isSmall
            )
        );
    },
    computeIsDisplayed() {
        if (this.store.discuss.isActive && !this.store.env.services.ui.isSmall) {
            return Boolean(this.discussAppAsThread);
        }
        return super.computeIsDisplayed();
    },
};
patch(DiscussChannel.prototype, discussChannelPatch);

import { DiscussChannel } from "@mail/discuss/core/common/discuss_channel_model";
import { patch } from "@web/core/utils/patch";

/** @type {import("models").Thread} */
const DiscussChannelPatch = {
    setup() {
        super.setup(...arguments);
        this.callIndicatorAttClass = this.computed(() =>
            this.isSelfInCall ? this.store.rtc.lastSelfActionAttClass : {}
        );
        this.callIndicatorIcon = this.computed(() =>
            this.isSelfInCall ? this.store.rtc.lastSelfActionIcon : "volume_up_f"
        );
    },
    get isCallDisplayedInChatWindow() {
        return (
            super.isCallDisplayedInChatWindow &&
            (this.store.env.services.ui.isSmall || !this.store.discuss.isActive)
        );
    },
};
patch(DiscussChannel.prototype, DiscussChannelPatch);

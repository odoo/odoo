import { StorePlugin } from "@mail/core/common/store_plugin";
import { openChannelInvitationDialog } from "@mail/discuss/core/common/channel_invitation";

import { Component, usePlugin } from "@odoo/owl";

/**
 * Bottom-left "Your Meeting is Ready" banner shown while the current user is alone in the
 * call. It surfaces the permanent share link and a shortcut to invite people.
 *
 * @extends {Component<{}, Env>}
 */
export class MeetingReadyBanner extends Component {
    static template = "discuss.MeetingReadyBanner";

    setup() {
        super.setup();
        this.openChannelInvitationDialog = openChannelInvitationDialog;
        this.store = usePlugin(StorePlugin);
        this.rtc = this.store.rtc;
    }

    /** @returns {import("models").DiscussChannel|undefined} channel hosting the call. */
    get channel() {
        return this.store.rtc.channel;
    }
}

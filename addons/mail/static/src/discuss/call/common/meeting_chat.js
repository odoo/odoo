import { Composer } from "@mail/core/common/composer";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { Thread } from "@mail/core/common/thread";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";
import { Typing } from "@mail/discuss/typing/common/typing";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { Component, proxy, signal, types, usePlugin, useProps } from "@odoo/owl";

import { isMobileOS } from "@web/core/browser/feature_detection";

export class MeetingChat extends Component {
    static template = "mail.MeetingChat";
    static components = {
        ActionPanel,
        Composer,
        Thread,
        Typing,
    };

    setup() {
        this.props = useProps({ close: types.function([types.instanceOf(MouseEvent)]) });
        this.store = usePlugin(StorePlugin);
        this.rtc = this.store.rtc;
        this.state = proxy({ jumpPresent: 0 });
        this.panelContentRef = signal.ref();
        this.isMobileOS = isMobileOS();
        this.ancestors = useAncestors({ inMeetingChat: true });
    }

    get channel() {
        return this.store.rtc.channel;
    }

    get pinnedMessagesAction() {
        return this.ancestors.threadActions?.get("pinned-messages");
    }
}

import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { LazyComposer } from "@mail/core/common/lazy_composer";
import { Thread } from "@mail/core/common/thread";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";
import { Typing } from "@mail/discuss/typing/common/typing";
import { useEscapeFocus } from "@mail/utils/common/hooks";

import { Component, proxy, signal, t, useProps } from "@odoo/owl";

import { isMobileOS } from "@web/core/browser/feature_detection";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";
import { useService } from "@web/core/utils/hooks";
import { isEventHandled } from "@web/core/utils/misc";

/** Action panel displaying the thread and composer of a channel, within the context of its host. */
export class ChannelPanel extends Component {
    static template = "mail.ChannelPanel";
    static components = { ActionPanel, Composer: LazyComposer, Thread, Typing };

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.props = useProps({
            channel: t.instanceOf(this.store["discuss.channel"]),
            close: t.function(),
            expand: t.function().optional(),
            title: t.string(),
        });
        this.state = proxy({ jumpPresent: 0 });
        this.isMobileOS = isMobileOS();
        this.rootRef = signal.ref(HTMLDivElement);
        this.ancestors = useAncestors({ inChannelPanel: true });
        useEscapeFocus(this.rootRef, () => this.channel.composer.autofocus++);
    }

    get channel() {
        return this.props.channel;
    }

    /** @param {KeyboardEvent} ev */
    onKeydown(ev) {
        if (getActiveHotkey(ev) !== "escape") {
            return;
        }
        const hasOpenDropdown = ev.currentTarget.querySelector(".o-dropdown.show");
        if (hasOpenDropdown) {
            return;
        }
        ev.stopPropagation();
        if (isEventHandled(ev, "Composer.discard")) {
            return;
        }
        if (this.channel.composer.replyToMessage) {
            this.channel.composer.replyToMessage = undefined;
            this.channel.composer.autofocus++;
            return;
        }
        this.props.close();
    }

    get pinnedMessagesAction() {
        return this.ancestors.threadActions?.get("pinned-messages");
    }
}

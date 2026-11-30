import { ActionList } from "./action_list";
import { useMessageActions } from "./message_actions";

import { StorePlugin } from "@mail/core/common/store_plugin";
import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { Component, t, usePlugin } from "@odoo/owl";

import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownState } from "@web/core/dropdown/dropdown_hooks";

export class MessageContextMenu extends Component {
    static template = "mail.MessageContextMenu";
    static components = { ActionList, Dropdown };

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = usePlugin(StorePlugin);
        this.props = usePropsPlus({
            /** Anchor element, owned by the parent and bound here with `t-ref`. */
            anchorRef: propStatic(t.signal(t.instanceOf(HTMLElement))),
            dropdownState: t.instanceOf(DropdownState),
            message: t.instanceOf(this.store["mail.message"]),
            thread: t.instanceOf(this.store["mail.thread"]).optional(),
        });
        this.messageActions = useMessageActions({
            message: () => this.props.message,
            reactionAnchorRef: this.props.anchorRef,
            thread: () => this.props.thread,
        });
    }
}

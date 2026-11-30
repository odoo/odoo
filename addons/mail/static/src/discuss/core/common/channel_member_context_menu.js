import { Action } from "@mail/core/common/action";
import { ActionList } from "@mail/core/common/action_list";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { Component, t, usePlugin } from "@odoo/owl";

import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownState } from "@web/core/dropdown/dropdown_hooks";

export class ChannelMemberContextMenu extends Component {
    static template = "mail.ChannelMemberContextMenu";
    static components = { ActionList, Dropdown };

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = usePlugin(StorePlugin);
        this.props = usePropsPlus({
            actions: propStatic(t.signal(t.array(t.instanceOf(Action)))),
            /** Anchor element, owned by the parent and bound here with `t-ref`. */
            anchorRef: propStatic(t.signal(t.instanceOf(HTMLElement))),
            dropdownState: t.instanceOf(DropdownState),
        });
    }
}

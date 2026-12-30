import { Action } from "@mail/core/common/action";
import { ActionList } from "@mail/core/common/action_list";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { Component, t, useProps } from "@odoo/owl";

import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownState } from "@web/core/dropdown/dropdown_hooks";
import { useService } from "@web/core/utils/hooks";

export class ChannelMemberContextMenu extends Component {
    static template = "mail.ChannelMemberContextMenu";
    static components = { ActionList, Dropdown };

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = useService("mail.store");
        this.props = useProps({
            actions: t.signal(t.array(t.instanceOf(Action))),
            /** Anchor element, owned by the parent and bound here with `t-ref`. */
            anchorRef: t.signal(t.instanceOf(HTMLElement), { settable: true }),
            dropdownState: t.instanceOf(DropdownState),
        });
    }
}

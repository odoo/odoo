import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";
import { useChannelMemberActions } from "@mail/discuss/core/common/channel_member_actions";
import { ChannelMemberContextMenu } from "@mail/discuss/core/common/channel_member_context_menu";
import { propComputed, usePropsPlus, useRightClickMenu } from "@mail/utils/common/hooks";

import { Component, signal, t, usePlugin } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";

import { ActionList } from "@mail/core/common/action_list";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

export class ChannelMember extends Component {
    static components = {
        ActionList,
        ActionPanel,
        ChannelMemberContextMenu,
        DiscussAvatar,
        Dropdown,
    };
    static template = "discuss.ChannelMember";

    displayNameRef = signal.ref();

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = usePlugin(StorePlugin);
        this.props = usePropsPlus({
            member: propComputed(t.instanceOf(this.store["discuss.channel.member"])),
        });
        this.actions = useChannelMemberActions({ member: this.props.member });
        this.showingActions = useDropdownState();
        this.rootRef = signal.ref(HTMLDivElement);
        this.rightClickMenu = useRightClickMenu(this.rootRef, {
            extraMenuProps: () => ({ actions: this.actions.actionsComputed }),
            predicate: () => Boolean(this.actions.actions.length),
        });
    }

    /** @param {import("models").ChannelMember} member */
    isClickable(member) {
        return this.canOpenChat(member);
    }

    get attClass() {
        return {
            "cursor-pointer": this.isClickable(this.props.member()),
            "o-offline": this.props.member().imStatusUI === "offline",
            "o-actions-open": this.showingActions.isOpen,
            "o-mobile": this.store.useMobileView,
        };
    }

    get showAdminIcon() {
        return this.props.member().channel_role === "admin";
    }

    get showOwnerIcon() {
        return this.props.member().channel_role === "owner";
    }

    /** @param {import("models").ChannelMember} member */
    canOpenChat(member) {
        if (this.store.inPublicPage) {
            return false;
        }
        if (member.partner_id?.main_user_id) {
            return true;
        }
        return false;
    }

    /**
     * @param {MouseEvent} ev
     * @param {Object} param1
     * @param {import("models").ChannelMember} param1.memberAtRender
     */
    onClickAvatar(ev, { memberAtRender }) {
        if (!this.isClickable(memberAtRender)) {
            return;
        }
        this.store.openChat({ partnerId: memberAtRender.partner_id.id });
    }
}

import { useSubEnv } from "@web/owl2/utils";
import { ActionList } from "@mail/core/common/action_list";
import { DiscussSearch } from "@mail/core/public_web/discuss_search";

import { Component, onMounted } from "@odoo/owl";

import { registry } from "@web/core/registry";
import { ResizablePanel } from "@web/core/resizable_panel/resizable_panel";
import { useService } from "@web/core/utils/hooks";

export const discussSidebarItemsRegistry = registry.category("mail.discuss_sidebar_items");

/**
 * @typedef {Object} Props
 * @extends {Component<Props, Env>}
 */
export class DiscussSidebar extends Component {
    static template = "mail.DiscussSidebar";
    static props = {};
    static components = { ActionList, DiscussSearch, ResizablePanel };

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.ui = useService("ui");
        useSubEnv({ inDiscussSidebar: true });
        onMounted(() => {
            this.mounted = true;
        });
    }

    get discussSidebarItems() {
        return discussSidebarItemsRegistry.getAll();
    }

    get panelWidth() {
        if (!this.store.discuss.isSidebarCompact) {
            return this.store.discuss.sidebarWidth ?? this.store.discuss.INSPECTOR_WIDTH;
        }
        return this.width <= this.store.discuss.COMPACT_SIDEBAR_THRESHOLD
            ? this.width
            : this.store.discuss.COMPACT_SIDEBAR_WIDTH;
    }

    onClickViewHiddenConversations() {
        this.env.services.action.doAction("mail.discuss_my_conversations_action");
    }

    onResize(width) {
        if (!this.mounted) {
            return; // ignore resize from mount not triggered by user
        }
        this.width = width;
        this.store.discuss.isSidebarCompact = width <= this.store.discuss.COMPACT_SIDEBAR_THRESHOLD;

        // Save sidebar width
        if (!this.store.discuss.isSidebarCompact) {
            this.store.discuss.sidebarWidth = width;
        }
    }
}

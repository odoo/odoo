import { MENU_TABS } from "@mail/core/public_web/messaging_menu/messaging_menu_model";
import { fields, Record } from "@mail/model/export";

import { router } from "@web/core/browser/router";

const SIDEBAR_WIDTH = 400;

export class DiscussApp extends Record {
    setup() {
        super.setup(...arguments);
        this.onChange(
            () => [this.thread],
            function onChangeThread(thread) {
                if (!thread && !this.hasRestoredThread) {
                    // Keep the stored id until the restore reads it.
                    return;
                }
                this.lastActiveId = this.store["mail.thread"].localIdToActiveId(thread?.localId);
            },
            { immediate: true }
        );
    }

    static singleton = true;

    INSPECTOR_WIDTH = 300;
<<<<<<< 98404abb395b4354a0719855d2b9f7765df26c32
    sidebarState = this.computed(
        () =>
            this.store.MessagingMenuUIState.get("discuss.sidebar") ??
            this.store.MessagingMenuUIState.insert({
                id: "discuss.sidebar",
                activeTab: this.store.inPublicPage ? MENU_TABS.CHANNEL : MENU_TABS.CHAT,
            })
    );
||||||| fe880c214b0d6817ea0974b3527d6f0a01db6da9
    COMPACT_SIDEBAR_WIDTH = 60;
    /** @type {'notification'|'channel'|'chat'|'livechat'|'inbox'} */
    activeTab = "notification";
    searchTerm = "";
=======
    COMPACT_SIDEBAR_WIDTH = 60;
    COMPACT_SIDEBAR_THRESHOLD = 100;
    /** @type {'notification'|'channel'|'chat'|'livechat'|'inbox'} */
    activeTab = "notification";
    searchTerm = "";
>>>>>>> 83dbbe893b8d10df7ce1c52b5f980d95f18e2b33
    isActive = false;
    isMemberPanelOpenByDefault = this.localStorage(true);
    lastActiveId = this.localStorage(undefined);
    thread = fields.One("mail.thread", { inverse: "discussAppAsThread" });
    hasRestoredThread = false;
    sidebarWidth = this.localStorage(SIDEBAR_WIDTH);

    /**
     * Write the current discuss selection to the URL and action context so it survives
     * browser history navigation. `activeId` is a thread token (e.g. `discuss.channel_10`)
     * when a conversation is open, or a tab token (e.g. `discuss.tab_notification`) when only a tab
     * is selected.
     *
     * @param {string} activeId
     */
    setActiveURL(activeId) {
        router.pushState({ active_id: activeId });
        const action = this.store.env.services.action;
        if (
            this.store.action_discuss_id &&
            action?.currentController?.action.id === this.store.action_discuss_id
        ) {
            // Keep the action stack up to date (used by breadcrumbs).
            action.currentController.action.context.active_id = activeId;
            // Sync the action service's own state, or a later `action.restore()` (e.g.
            // a `soft_reload`) rebuilds the URL from a stale, frozen `active_id` instead.
            action?.currentController.props.updateActionState?.(action?.currentController, {
                active_id: activeId,
            });
        }
    }

    /** @param {import("@mail/core/common/action").Action} [nextActiveAction] */
    shouldDisableMemberPanelAutoOpenFromClose(nextActiveAction) {
        return true;
    }
}

DiscussApp.register();

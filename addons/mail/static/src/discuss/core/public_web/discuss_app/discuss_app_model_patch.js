import { DiscussApp } from "@mail/core/public_web/discuss_app/discuss_app_model";
import { fields } from "@mail/model/export";

import { patch } from "@web/core/utils/patch";

patch(DiscussApp.prototype, {
    setup() {
        super.setup(...arguments);
        this.sideChannel = fields.One("discuss.channel", { inverse: "discussAppAsSideChannel" });
        /** @type {string|undefined} id of the action whose panel opens once the side channel is expanded */
        this.panelActionIdOnExpand = undefined;
        this.onChange(
            () => [this.thread, this.isActive],
            () => (this.sideChannel = undefined)
        );
    },
    /**
     * Shows the side channel as the main conversation, in place of its parent.
     *
     * @param {import("@mail/core/common/thread_actions").ThreadAction} [panelAction] action whose
     *   panel to show beside the expanded conversation, e.g. its pinned messages
     */
    expandSideChannel(panelAction) {
        this.panelActionIdOnExpand = panelAction?.id;
        this.sideChannel.setAsDiscussThread();
    },
    shouldDisableMemberPanelAutoOpenFromClose(nextActiveAction) {
        // The thread list is used to navigate: opening it keeps the member list opening by default.
        if (nextActiveAction?.id === "show-threads") {
            return false;
        }
        return super.shouldDisableMemberPanelAutoOpenFromClose(...arguments);
    },
});

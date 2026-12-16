import { computed } from "@odoo/owl";

import { DiscussContent } from "@mail/core/public_web/discuss_content";
import { getCallActionComponent } from "@mail/discuss/call/common/call_action_list";
import { CollapsibleCall } from "@mail/discuss/call/common/collapsible_call";
import { PipBanner } from "@mail/discuss/call/common/pip_banner";

import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";

Object.assign(DiscussContent.components, { CollapsibleCall, PipBanner });

patch(DiscussContent.prototype, {
    setup() {
        super.setup(...arguments);
        this.rtc = useService("discuss.rtc");
        this.hasSideChannel = computed(() => Boolean(this.threadActions.get("side-channel")));
        // The side channel has its own drop zone.
        this.composerDropzoneRef = computed(() =>
            this.hasSideChannel() ? this.columnRef() : this.rootRef()
        );
    },
    /** @override The side channel has its own actions where those of the panels are. */
    computeHeaderActionsList() {
        const actions = super.computeHeaderActionsList();
        return this.hasSideChannel() ? [...actions, ...this.headerPanelActions()] : actions;
    },
    autoOpenPanel() {
        const { panelActionIdOnExpand } = this.store.discuss;
        const panelAction = panelActionIdOnExpand && this.threadActions.get(panelActionIdOnExpand);
        this.store.discuss.panelActionIdOnExpand = undefined;
        if (panelAction) {
            panelAction.openPanel();
            return;
        }
        super.autoOpenPanel(...arguments);
    },
    /** @type {import("@mail/core/common/action_list").GetActionComponent} */
    getActionComponent(params) {
        return getCallActionComponent(params) ?? super.getActionComponent(params);
    },
    showsActionPanelSwitcher() {
        return super.showsActionPanelSwitcher() && !this.hasSideChannel();
    },
});

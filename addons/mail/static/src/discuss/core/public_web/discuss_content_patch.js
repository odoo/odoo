import { computed, useEffect, usePlugin } from "@odoo/owl";

import { PANEL_CONTAINER_TYPE } from "@mail/core/common/action";
import { DiscussContent } from "@mail/core/public_web/discuss_content";
import { getCallActionComponent } from "@mail/discuss/call/common/call_action_list";
import { CollapsibleCall } from "@mail/discuss/call/common/collapsible_call";
import { PipBanner } from "@mail/discuss/call/common/pip_banner";

import { HotkeyPlugin } from "@web/core/hotkeys/hotkey_plugin";
import { _t } from "@web/core/l10n/translation";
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
        // The panel actions in the closed "More Actions" dropdown have no button for their hotkey.
        const hotkeyPlugin = usePlugin(HotkeyPlugin);
        useEffect(() => {
            if (!this.hasSideChannel()) {
                return;
            }
            const hotkeyCleanups = this.headerPanelActions()
                .filter((action) => action.hotkey)
                .map((action) =>
                    hotkeyPlugin.add(
                        `${hotkeyPlugin.overlayModifier}+${action.hotkey}`,
                        () => action.onSelected(),
                        { bypassEditableProtection: true }
                    )
                );
            return () => hotkeyCleanups.forEach((cleanup) => cleanup());
        });
    },
    /** @override */
    computeHeaderActionsList() {
        const actions = super.computeHeaderActionsList();
        if (!this.hasSideChannel()) {
            return actions;
        }
        return [
            ...actions,
            this.threadActions.more(
                { thread: () => this.thread },
                {
                    actions: this.headerPanelActions(),
                    icon: "dock_to_left",
                    id: "contracted-header",
                    name: _t("More Actions"),
                }
            ),
        ];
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
    /** @type {import("@mail/core/common/action_list").GetPanelContainer} */
    getPanelContainer({ action }) {
        if (action.id === "more-action:contracted-header") {
            return { type: PANEL_CONTAINER_TYPE.DROPDOWN, position: "bottom-end" };
        }
        return super.getPanelContainer(...arguments);
    },
    showsActionPanelSwitcher() {
        return super.showsActionPanelSwitcher() && !this.hasSideChannel();
    },
});

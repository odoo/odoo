import { ActionList } from "@mail/core/common/action_list";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { UseThreadActions } from "@mail/core/common/thread_actions";
import { getCallControlComponent } from "@mail/discuss/call/common/call_action_list";
import { attClassObjectToString } from "@mail/utils/common/format";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { Component, types, usePlugin, useProps } from "@odoo/owl";

import { computedShallowEqual } from "@mail/utils/common/signal";
import { PANEL_CONTAINER_TYPE } from "@mail/core/common/action";

/** @typedef {"chat"|"invite"} MeetingPanel */

/** Thread actions a meeting has no use for, wherever its actions end up being rendered. */
const HIDDEN_ACTION_IDS = ["advanced-settings", "leave"];
/** Thread actions a bar with room to spare shows as their own button. */
const QUICK_ACTION_IDS = ["member-list", "meeting-chat"];

/**
 * The non-empty thread action groups of a meeting's "More" menu. Exported because a small screen
 * renders no side actions and folds these into the call bar's own "More" instead.
 *
 * @param {import("@mail/core/common/thread_actions").UseThreadActions} threadActions
 * @param {string[]} [shownActionIds] ids already rendered as their own button
 */
export function meetingMoreActionGroups(threadActions, shownActionIds = []) {
    const inMore = (action) =>
        !shownActionIds.includes(action.id) && !HIDDEN_ACTION_IDS.includes(action.id);
    const { quick, other, group } = threadActions.partition;
    return [
        quick.filter(inMore),
        other.filter(inMore),
        ...group.map((actions) => actions.filter(inMore)),
    ].filter((actions) => actions.length);
}

export class MeetingSideActions extends Component {
    static template = "mail.MeetingSideActions";
    static components = { ActionList };

    setup() {
        this.ancestors = useAncestors();
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            threadActions: types.instanceOf(UseThreadActions),
        });
    }

    get actionComponent() {
        return getCallControlComponent;
    }

    /**
     * "More" opens a dropdown with the look of the menus of the meeting, the other actions open
     * their panel in the meeting.
     *
     * @type {import("@mail/core/common/action_list").GetPanelContainer}
     */
    getPanelContainer({ action }) {
        if (action.definition.isMoreAction) {
            return {
                type: PANEL_CONTAINER_TYPE.DROPDOWN,
                menuClass: attClassObjectToString({
                    "o-discuss-CallActionList-menu o-inMeetingView border-0 shadow": Boolean(
                        this.ancestors.inMeetingView
                    ),
                }),
            };
        }
    }

    get callActionsParams() {
        return { channel: () => this.store.rtc.channel };
    }

    actions = computedShallowEqual(() => {
        const threadActions = this.props.threadActions;
        // the channel can already be gone while the meeting view tears down
        if (this.store.rtc.channel?.default_display_mode === "video_full_screen") {
            return threadActions.actions.filter((action) => QUICK_ACTION_IDS.includes(action.id));
        }
        const actions = threadActions.actions.filter((action) =>
            QUICK_ACTION_IDS.includes(action.id)
        );
        actions.push(
            threadActions.more(this.callActionsParams, {
                actions: meetingMoreActionGroups(threadActions, QUICK_ACTION_IDS),
            })
        );
        return actions;
    });
}

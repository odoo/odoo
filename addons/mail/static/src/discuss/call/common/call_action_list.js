<<<<<<< 5c4ffda08e59547830f0428f955ca4dbc139fe2e
import {
    Component,
    computed,
    signal,
    toRaw,
    types,
    useEffect,
    usePlugin,
    useProps,
} from "@odoo/owl";
||||||| 4170fd70b28b669b15ec07164df02a473db6c561
import { Component, computed, signal, toRaw, types, useProps } from "@odoo/owl";
=======
import { Component, computed, signal, toRaw, types, useEffect, useProps } from "@odoo/owl";
>>>>>>> 2ecaa23d74bd4602f26aa2c31041b54f5bfc6d96

import { _t } from "@web/core/l10n/translation";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useService } from "@web/core/utils/hooks";
import { useCallActions } from "@mail/discuss/call/common/call_actions";
import { usePopover } from "@web/core/popover/popover_hook";
import {
    ActionList,
    CircleInlineAction,
    DropdownAction,
    InlineAction,
} from "@mail/core/common/action_list";
import { ACTION_TAGS, PANEL_CONTAINER_TYPE } from "@mail/core/common/action";
import { attClassObjectToString } from "@mail/utils/common/format";
import { computedShallowEqual } from "@mail/utils/common/signal";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { FullscreenHint } from "@mail/discuss/call/common/fullscreen_hint";

/**
 * What a compact bar (small screen or Picture in Picture) keeps visible; everything else
 * goes into "More". "deafen" is there because it swaps places with "mute".
 */
const COMPACT_BAR_ACTION_IDS = [
    "camera-on",
    "deafen",
    "mute",
    "quick-video-settings",
    "quick-voice-settings",
];

<<<<<<< 5c4ffda08e59547830f0428f955ca4dbc139fe2e
/** Button to join or leave a call as a pill, which shows its name next to its icon. */
export class PillCallInlineAction extends InlineAction {
    get classObj() {
        return { ...super.classObj, "text-nowrap pe-2 mx-1": true };
    }

    get roundnessClass() {
        return { "rounded-pill": true };
    }

    get showLabel() {
        return true;
    }
}

/** Button to join the call again, with the camera as last time, which its icon tells. */
export class JoinBackInlineAction extends PillCallInlineAction {
    get label() {
        return _t("Join");
    }
}

/** Button of the voice settings, whose chevron self's talking bars stand in for until hovered. */
export class QuickVoiceSettingsInlineAction extends InlineAction {
    get classObj() {
        return { ...super.classObj, "o-discuss-quickVoiceSettings": true };
    }
}

/**
 * Round button of the call controls. Its size and its neutral grays come from the call bar
 * (call_action_list.scss) rather than a button variant or the call theme.
 */
export class CallControlInlineAction extends InlineAction {
    get classObj() {
        return {
            ...super.classObj,
            "o-discuss-CallControl d-inline-flex align-items-center justify-content-center": true,
        };
    }

    /** None of the looks of the action list's inline buttons, with or without a background. */
    get coreClass() {
        return {
            ...super.coreClass,
            "btn-group-item o-inline": false,
            "btn-group-item": true,
            "o-hasBtnBg": false,
        };
    }

    get colorClass() {
        return {
            "o-discuss-CallControl-neutral": true,
            // Raising a hand and sharing the screen stand out, unlike an open menu or panel.
            "o-discuss-CallControl-selected": this.action.tags.includes(ACTION_TAGS.SUCCESS),
        };
    }

    get iconClass() {
        return { ...super.iconClass, "o-discuss-CallControl-icon": true };
    }

    get borderClass() {
        return { "border-0": true };
    }

    get marginClass() {
        return { "m-0": true };
    }

    get paddingClass() {
        return { "p-0": true };
    }

    get roundnessClass() {
        return { "rounded-pill": true };
    }

    get themeClass() {
        return {};
    }
}

/** Button opening a "More" menu, narrower than the other call controls. */
export class CallMoreInlineAction extends CallControlInlineAction {
    get classObj() {
        return { ...super.classObj, "o-discuss-CallControl-more": true };
    }
}

/** Microphone or camera toggle, sharing a pill with its settings: neutral if on, red if off. */
export class CallToggleInlineAction extends CallControlInlineAction {
    get colorClass() {
        const isOff =
            this.action.tags.includes(ACTION_TAGS.DANGER) ||
            (this.action.id === "camera-on" && !this.action.isActive);
        return { "o-discuss-CallControl-toggle": !isOff, "o-discuss-CallControl-off": isOff };
    }
}

/**
 * Settings chevron of the microphone or the camera, which shares the pill of its toggle. Self's
 * talking bars stand in for the chevron of the microphone until hovered.
 */
export class CallSettingsInlineAction extends CallControlInlineAction {
    get classObj() {
        return {
            ...super.classObj,
            "o-discuss-CallControl-settings": true,
            "o-discuss-quickVoiceSettings": this.action.id === "quick-voice-settings",
        };
    }

    get colorClass() {
        return {};
    }

    get iconClass() {
        return {
            ...super.iconClass,
            "o-discuss-CallControl-icon": false,
            "o-discuss-CallControl-chevron transition-base": true,
        };
    }

    get paddingClass() {
        return { "ps-0 pe-1 py-0": true };
    }
}

/** Button to leave the call, a wider red pill. */
export class LeaveCallInlineAction extends CallControlInlineAction {
    get classObj() {
        return { ...super.classObj, "o-discuss-CallControl-leave": true };
    }

    get colorClass() {
        return { "btn-danger": true };
    }
}

/**
 * Item of the menus of the call controls, without the call theme's look: the menu gives the
 * colors. In a meeting, it matches the meeting's larger bar.
 */
export class CallMenuDropdownAction extends DropdownAction {
    get alignmentClass() {
        if (!this.ancestors.inMeetingView) {
            return super.alignmentClass;
        }
        return { "d-flex align-items-center dropdown-item_active_noarrow text-start gap-2": true };
    }

    get colorClass() {
        return { ...super.colorClass, "btn-secondary": false };
    }

    get iconClass() {
        if (!this.ancestors.inMeetingView) {
            return super.iconClass;
        }
        return { "oi-fw": this.props.fw, "fs-3": true };
    }

    get labelClass() {
        if (!this.ancestors.inMeetingView) {
            return super.labelClass;
        }
        return { ...super.labelClass, "fs-6": true, "mx-1": false };
    }

    get paddingClass() {
        if (!this.ancestors.inMeetingView) {
            return super.paddingClass;
        }
        return { "o-px-2_5 py-2": true };
    }

    get themeClass() {
        return {};
    }
}

/**
 * Picks the component of the inline buttons of a call: the voice settings, and the buttons to join
 * or leave a call, which are circles, except the button to join the call again, and the button to
 * reject next to it, which are pills.
 *
 * @type {import("@mail/core/common/action_list").GetActionComponent}
 */
export function getCallActionComponent({ action, actions, inline }) {
    if (!inline) {
        return undefined;
    }
    if (action.id === "quick-voice-settings") {
        return QuickVoiceSettingsInlineAction;
    }
    if (!action.tags.includes(ACTION_TAGS.JOIN_LEAVE_CALL)) {
        return undefined;
    }
    if (action.id === "join-back") {
        return JoinBackInlineAction;
    }
    if (action.id === "reject" && actions?.actions.some(({ id }) => id === "join-back")) {
        return PillCallInlineAction;
    }
    return CircleInlineAction;
}

/**
 * Picks the component of the call controls. Join and reject keep the look of the buttons to join
 * or leave a call, @see getCallActionComponent, as they may carry a label.
 *
 * @type {import("@mail/core/common/action_list").GetActionComponent}
 */
export function getCallControlComponent(params) {
    const { action, dropdown, inline } = params;
    if (dropdown) {
        return CallMenuDropdownAction;
    }
    if (!inline) {
        return undefined;
    }
    if (action.id === "disconnect") {
        return LeaveCallInlineAction;
    }
    if (action.tags.includes(ACTION_TAGS.JOIN_LEAVE_CALL)) {
        return getCallActionComponent(params);
    }
    if (action.definition?.isMoreAction) {
        return CallMoreInlineAction;
    }
    if (["quick-video-settings", "quick-voice-settings"].includes(action.id)) {
        return CallSettingsInlineAction;
    }
    if (["camera-on", "deafen", "mute"].includes(action.id)) {
        return CallToggleInlineAction;
    }
    return CallControlInlineAction;
}

||||||| 4170fd70b28b669b15ec07164df02a473db6c561
=======
/**
 * Actions that leave the picture-in-picture bar for "More" when its window is too narrow, in order:
 *
 *     wide     [mic ^] [camera ^] [share] [hand] [More] [leave]
 *     step 1   [mic ^] [camera ^] [share] [More] [leave]
 *     step 2   [mic ^] [camera ^] [More] [leave]
 *     step 3   [mic] [camera] [More] [leave]
 *
 * Each entry is one step. The settings (^) are hidden instead: "More" cannot hold their dropdown.
 */
const PIP_FOLDING_ACTION_IDS = [
    ["raise-hand"],
    ["share-screen"],
    ["quick-video-settings", "quick-voice-settings"],
];

>>>>>>> 2ecaa23d74bd4602f26aa2c31041b54f5bfc6d96
export class CallActionList extends Component {
    static components = { ActionList };
    static template = "discuss.CallActionList";

    more = signal(null);
    /** How many steps of PIP_FOLDING_ACTION_IDS are taken out of the bar. */
    pipFoldedCount = signal(0);
    /** @type {number[]} bar width before each step, e.g. [470, 400]: step 1 is undone from 470px */
    pipUnfoldedWidths = [];
    root = signal.ref();

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = useService("mail.store");
        this.props = useProps({
            channel: types.instanceOf(this.store["discuss.channel"]),
            className: types.string().optional(),
            compact: types.boolean().optional(),
            /** Action groups a caller folds into the small-screen "More" instead of rendering. */
            extraMoreActionGroups: types.array().optional(),
            pipExtraActions: types.array().optional(),
        });
        this.rtc = useService("discuss.rtc");
        this.ui = usePlugin(UIPlugin);
        this.callActions = useCallActions(this.callActionsParams);
        this.fullscreenHintPopover = usePopover(FullscreenHint, {
            closeOnClickAway: false,
            closeOnEscape: false,
            position: "top-middle",
        });
        this.layoutActions = computed(() =>
            this.callActions.actions.filter((a) => a.tags.includes(ACTION_TAGS.CALL_LAYOUT))
        );
        this.callLayoutMoreAction = computed(() => {
            const layoutActions = this.layoutActions();
            if (!layoutActions.length) {
                return null;
            }
<<<<<<< 5c4ffda08e59547830f0428f955ca4dbc139fe2e
            return this.callActions.more(
                this.callActionsParams,
                {
                    actions: [layoutActions],
                    id: "call-layout",
                    name: this.MORE,
                },
                "call-layout"
            );
        });
        this.actions = computedShallowEqual(
            () => {
                const partition = toRaw(this.callActions).partition;
                if (this.ui.isSmall() || this.env.pipWindow) {
                    return this.compactActions(partition);
                }
                const other = partition.other.filter(
||||||| 4170fd70b28b669b15ec07164df02a473db6c561
            const other = partition.other.filter((a) => !a.tags.includes(ACTION_TAGS.CALL_LAYOUT));
            const group2 = [];
            let disconnectGroupIndex = -1;
            for (const groupActions of partition.group) {
                const filtered = groupActions.filter(
=======
            if (this.env.pipWindow) {
                const folded = PIP_FOLDING_ACTION_IDS.slice(0, this.pipFoldedCount()).flat();
                return this.smallScreenActions(partition, {
                    isInBar: (action) => !folded.includes(action.id),
                });
            }
            const other = partition.other.filter((a) => !a.tags.includes(ACTION_TAGS.CALL_LAYOUT));
            const group2 = [];
            let disconnectGroupIndex = -1;
            for (const groupActions of partition.group) {
                const filtered = groupActions.filter(
>>>>>>> 2ecaa23d74bd4602f26aa2c31041b54f5bfc6d96
                    (a) => !a.tags.includes(ACTION_TAGS.CALL_LAYOUT)
                );
<<<<<<< 5c4ffda08e59547830f0428f955ca4dbc139fe2e
                const group2 = [];
                let disconnectGroupIndex = -1;
                for (const groupActions of partition.group) {
                    const filtered = groupActions.filter(
                        (a) => !a.tags.includes(ACTION_TAGS.CALL_LAYOUT)
                    );
                    const sequenceGroup = filtered[0].sequenceGroup;
                    const quickActions = filtered.slice(0, 4);
                    const moreActions = filtered.slice(4);
                    const newGroup = moreActions?.length
                        ? [
                              ...quickActions,
                              this.callActions.more(
                                  this.callActionsParams,
                                  {
                                      actions: moreActions,
                                      name: this.MORE,
                                  },
                                  sequenceGroup
                              ),
                          ]
                        : quickActions;
                    if (sequenceGroup >= 300 && disconnectGroupIndex === -1) {
                        disconnectGroupIndex = group2.length;
                    }
                    group2.push(newGroup);
||||||| 4170fd70b28b669b15ec07164df02a473db6c561
                const sequenceGroup = filtered[0].sequenceGroup;
                const hasPipActions = sequenceGroup === 200 && this.props.pipExtraActions;
                const pipActions = hasPipActions ? this.props.pipExtraActions : [];
                const maxQuickActions = pipActions.length > 0 ? 1 : 4;
                const quickActions = filtered.slice(0, maxQuickActions);
                const moreActions = [...pipActions, ...filtered.slice(maxQuickActions)];
                const newGroup = moreActions?.length
                    ? [
                          ...quickActions,
                          this.callActions.more(
                              this.callActionsParams,
                              {
                                  actions: moreActions,
                                  dropdownMenuClass: attClassObjectToString({
                                      "m-0 mb-1 overflow-x-hidden": true,
                                      "o-discuss-CallActionList-menu": Boolean(
                                          this.env.inMeetingView
                                      ),
                                  }),
                                  dropdownPosition: "top-end",
                                  name: this.MORE,
                              },
                              sequenceGroup
                          ),
                      ]
                    : quickActions;
                if (sequenceGroup >= 300 && disconnectGroupIndex === -1) {
                    disconnectGroupIndex = group2.length;
=======
                const sequenceGroup = filtered[0].sequenceGroup;
                const quickActions = filtered.slice(0, 4);
                const moreActions = filtered.slice(4);
                const newGroup = moreActions?.length
                    ? [
                          ...quickActions,
                          this.callActions.more(
                              this.callActionsParams,
                              {
                                  actions: moreActions,
                                  dropdownMenuClass: attClassObjectToString({
                                      "m-0 mb-1 overflow-x-hidden": true,
                                      "o-discuss-CallActionList-menu": Boolean(
                                          this.env.inMeetingView
                                      ),
                                  }),
                                  dropdownPosition: "top-end",
                                  name: this.MORE,
                              },
                              sequenceGroup
                          ),
                      ]
                    : quickActions;
                if (sequenceGroup >= 300 && disconnectGroupIndex === -1) {
                    disconnectGroupIndex = group2.length;
>>>>>>> 2ecaa23d74bd4602f26aa2c31041b54f5bfc6d96
                }
                // Gather the layout actions (Fullscreen, Adjust view, Picture in Picture) into a "More"
                // menu placed between Raise Hand and the end-call button.
                const moreAction = this.callLayoutMoreAction();
                if (moreAction) {
                    const layoutGroup = [moreAction];
                    group2.splice(
                        disconnectGroupIndex === -1 ? group2.length : disconnectGroupIndex,
                        0,
                        layoutGroup
                    );
                }
                return [...group2, other];
            },
            { nested: true }
        );

        useEffect(() => {
            const moreAction = this.callLayoutMoreAction();
            const referenceEl = moreAction?.actionRef();
            const hasFullscreenAction = this.layoutActions().some((a) => a.id === "fullscreen");
            const showHint =
                this.rtc.showFullscreenHint &&
                hasFullscreenAction &&
                !moreAction?.overlayState.isOpen;
            const isOpen = this.fullscreenHintPopover.isOpen;
            if (moreAction && referenceEl && showHint && !isOpen) {
                this.fullscreenHintPopover.open(referenceEl, {});
            } else if (!showHint && isOpen) {
                this.fullscreenHintPopover.close();
            }
        });
        useEffect(() => {
            const el = this.root();
            if (!el || !this.env.pipWindow) {
                return;
            }
            const { ResizeObserver } = el.ownerDocument.defaultView;
            const resizeObserver = new ResizeObserver(() => this.fitPipBar());
            resizeObserver.observe(el);
            resizeObserver.observe(el.parentElement);
            return () => resizeObserver.disconnect();
        });
    }

    /** Keeps as many actions in the bar as its picture-in-picture window has room for. */
    fitPipBar() {
        if (!this.env.pipWindow || this.ui.isSmall) {
            return;
        }
        const barWidth = this.root().offsetWidth;
        const availableWidth = this.root().parentElement.clientWidth;
        const foldedCount = this.pipFoldedCount();
        if (barWidth > availableWidth && foldedCount < PIP_FOLDING_ACTION_IDS.length) {
            this.pipUnfoldedWidths[foldedCount] = barWidth;
            this.pipFoldedCount.set(foldedCount + 1);
        } else if (foldedCount && this.pipUnfoldedWidths[foldedCount - 1] <= availableWidth) {
            this.pipFoldedCount.set(foldedCount - 1);
        }
    }

    /**
<<<<<<< 5c4ffda08e59547830f0428f955ca4dbc139fe2e
     * The groups of a compact bar, in bar order. Used on small screens and in the Picture in
     * Picture window, where the wide bar's one menu per group does not fit. Everything folds
     * into a single "More".
||||||| 4170fd70b28b669b15ec07164df02a473db6c561
     * The groups of a small screen's bar, in bar order. Everything folds into a single "More": the
     * wide bar's one menu per group is more chrome than a phone fits.
=======
     * The groups of a bar with a single "More", in bar order: a small screen or a picture-in-picture
     * window has no room for the wide bar's one menu per group.
>>>>>>> 2ecaa23d74bd4602f26aa2c31041b54f5bfc6d96
     *
     * @param {{ group: Array<Array>, other: Array }} partition
     * @param {Object} [options]
     * @param {(action: import("@mail/discuss/call/common/call_actions").CallAction) => boolean} [options.isInBar]
     *   whether the bar keeps the action, the small screen's ones by default; the others go into
     *   "More", except the ones opening a dropdown of their own, of no use inside another
     */
<<<<<<< 5c4ffda08e59547830f0428f955ca4dbc139fe2e
    compactActions(partition) {
||||||| 4170fd70b28b669b15ec07164df02a473db6c561
    smallScreenActions(partition) {
=======
    smallScreenActions(
        partition,
        { isInBar = (action) => SMALL_SCREEN_BAR_ACTION_IDS.includes(action.id) } = {}
    ) {
>>>>>>> 2ecaa23d74bd4602f26aa2c31041b54f5bfc6d96
        const barGroups = [];
        const moreGroups = [];
        const joinLeave = [];
        for (const groupActions of partition.group) {
            const kept = [];
            const moved = [];
            for (const action of groupActions) {
                if (action.tags.includes(ACTION_TAGS.JOIN_LEAVE_CALL)) {
                    joinLeave.push(action);
<<<<<<< 5c4ffda08e59547830f0428f955ca4dbc139fe2e
                } else if (COMPACT_BAR_ACTION_IDS.includes(action.id)) {
||||||| 4170fd70b28b669b15ec07164df02a473db6c561
                } else if (SMALL_SCREEN_BAR_ACTION_IDS.includes(action.id)) {
=======
                } else if (isInBar(action)) {
>>>>>>> 2ecaa23d74bd4602f26aa2c31041b54f5bfc6d96
                    kept.push(action);
                } else if (!action.dropdownTrigger) {
                    moved.push(action);
                }
            }
            if (kept.length) {
                barGroups.push(kept);
            }
            if (moved.length) {
                moreGroups.push(moved);
            }
        }
        if (this.props.pipExtraActions?.length) {
            moreGroups.push(this.props.pipExtraActions);
        }
        // The layout actions (Fullscreen, Adjust view, Picture in Picture) carry no sequenceGroup.
        if (partition.other.length) {
            moreGroups.push(partition.other);
        }
        // A meeting hands its side actions over rather than opening a second "More" beside this.
        moreGroups.push(...(this.props.extraMoreActionGroups ?? []));
        const moreGroup = moreGroups.length
            ? [
                  this.callActions.more(
                      this.callActionsParams,
                      {
                          actions: moreGroups,
                          id: "compact-more",
                          name: this.MORE,
                      },
                      "compact-more"
                  ),
              ]
            : [];
        return [...barGroups, moreGroup, joinLeave].filter((group) => group.length);
    }

    /** @type {import("@mail/core/common/action_list").GetActionComponent} */
    getActionComponent(params) {
        return getCallControlComponent(params);
    }

    /**
     * The call actions open their panel in a dropdown above the bar; the actions of the meeting
     * that its "More" lists still open theirs in the meeting.
     *
     * @type {import("@mail/core/common/action_list").GetPanelContainer}
     */
    getPanelContainer({ action }) {
        const inMeetingView = Boolean(this.ancestors.inMeetingView);
        if (action.id === "more-action:call-layout") {
            return {
                type: PANEL_CONTAINER_TYPE.DROPDOWN,
                position: "top-end",
                menuClass: attClassObjectToString({
                    "o-discuss-CallActionList-callLayout o-discuss-CallActionList-menu m-0 mb-1 border-0 shadow overflow-x-hidden": true,
                    "o-inMeetingView o-p-1_5": inMeetingView,
                }),
            };
        }
        if (action.definition.isMoreAction) {
            return {
                type: PANEL_CONTAINER_TYPE.DROPDOWN,
                position: "top-end",
                menuClass: attClassObjectToString({
                    "o-discuss-CallActionList-menu m-0 mb-1 border-0 shadow overflow-x-hidden": true,
                    "o-inMeetingView o-p-1_5": inMeetingView,
                }),
            };
        }
        if (["quick-video-settings", "quick-voice-settings"].includes(action.id)) {
            return {
                type: PANEL_CONTAINER_TYPE.DROPDOWN,
                position: "top-end",
                menuClass: inMeetingView
                    ? "o-discuss-CallActionList-menu o-inMeetingView o-p-1_5 border-0 shadow overflow-x-hidden"
                    : "o-discuss-CallActionList-menu p-1 border-0 shadow overflow-x-hidden",
            };
        }
    }

    get callActionsParams() {
        return { channel: () => this.props.channel };
    }

    get MORE() {
        return _t("More");
    }

    get isSmall() {
        return Boolean(this.props.compact && this.rtc.isFullscreen);
    }
}

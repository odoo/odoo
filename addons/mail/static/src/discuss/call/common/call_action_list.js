import { Component, computed, signal, toRaw, types, useEffect, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { useCallActions } from "@mail/discuss/call/common/call_actions";
import { usePopover } from "@web/core/popover/popover_hook";
import { Tooltip } from "@web/core/tooltip/tooltip";
import { ActionList } from "@mail/core/common/action_list";
import { ACTION_TAGS } from "@mail/core/common/action";
import { attClassObjectToString } from "@mail/utils/common/format";

/**
 * What a small screen keeps in its bar; everything else goes into "More". "deafen" is there
 * because it swaps places with "mute": without it the bar loses its audio control once deafened.
 */
const SMALL_SCREEN_BAR_ACTION_IDS = [
    "camera-on",
    "deafen",
    "mute",
    "quick-video-settings",
    "quick-voice-settings",
];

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
        this.ui = useService("ui");
        this.pipService = useService("discuss.pip_service");
        this.callActions = useCallActions(this.callActionsParams);
        this.popover = usePopover(Tooltip, {
            position: "top-middle",
        });
        this.actions = computed(() => {
            const partition = toRaw(this.callActions).partition;
            if (this.ui.isSmall) {
                return this.smallScreenActions(partition);
            }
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
                }
                group2.push(newGroup);
            }
            // Gather the layout actions (Fullscreen, Adjust view, Picture in Picture) into a "More"
            // menu placed between Raise Hand and the end-call button.
            const layoutActions = toRaw(this.callActions).actions.filter((a) =>
                a.tags.includes(ACTION_TAGS.CALL_LAYOUT)
            );
            if (layoutActions.length) {
                const layoutGroup = [
                    this.callActions.more(
                        this.callActionsParams,
                        {
                            actions: [layoutActions],
                            dropdownMenuClass: attClassObjectToString({
                                "o-discuss-CallActionList-callLayout m-0 mb-1 overflow-x-hidden": true,
                                "o-discuss-CallActionList-menu o-inMeetingView": Boolean(
                                    this.env.inMeetingView
                                ),
                            }),
                            dropdownPosition: "top-end",
                            id: "call-layout",
                            name: this.MORE,
                        },
                        "call-layout"
                    ),
                ];
                group2.splice(
                    disconnectGroupIndex === -1 ? group2.length : disconnectGroupIndex,
                    0,
                    layoutGroup
                );
            }
            return [...group2, other];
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
     * The groups of a bar with a single "More", in bar order: a small screen or a picture-in-picture
     * window has no room for the wide bar's one menu per group.
     *
     * @param {{ group: Array<Array>, other: Array }} partition
     * @param {Object} [options]
     * @param {(action: import("@mail/discuss/call/common/call_actions").CallAction) => boolean} [options.isInBar]
     *   whether the bar keeps the action, the small screen's ones by default; the others go into
     *   "More", except the ones opening a dropdown of their own, of no use inside another
     */
    smallScreenActions(
        partition,
        { isInBar = (action) => SMALL_SCREEN_BAR_ACTION_IDS.includes(action.id) } = {}
    ) {
        const barGroups = [];
        const moreGroups = [];
        const joinLeave = [];
        for (const groupActions of partition.group) {
            const kept = [];
            const moved = [];
            for (const action of groupActions) {
                if (action.tags.includes(ACTION_TAGS.JOIN_LEAVE_CALL)) {
                    joinLeave.push(action);
                } else if (isInBar(action)) {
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
                          dropdownMenuClass: attClassObjectToString({
                              "m-0 mb-1 overflow-x-hidden": true,
                              "o-discuss-CallActionList-menu": Boolean(this.env.inMeetingView),
                          }),
                          dropdownPosition: "top-end",
                          id: "small-screen-more",
                          name: this.MORE,
                      },
                      "small-screen-more"
                  ),
              ]
            : [];
        return [...barGroups, moreGroup, joinLeave].filter((group) => group.length);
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

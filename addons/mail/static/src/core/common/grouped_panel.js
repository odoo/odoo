import { ACTION_GROUP_TAGS } from "@mail/core/common/action";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { Component, t, useProps } from "@odoo/owl";

const SUB_PANEL_GROUP_TAGS = [ACTION_GROUP_TAGS.ACTION_PANELS, ACTION_GROUP_TAGS.SETTINGS_PANELS];

/**
 * Whether the panel of the action is reached from the details of the conversation, rather than
 * from an entry or a button of its own, @see ConversationDetails. Owners may exclude more, e.g.
 * the panels they show in a popover.
 *
 * @param {import("@mail/core/common/action").Action} action
 * @param {import("@mail/core/common/action").UseActions} actions
 */
export function isGroupedSubPanel(action, actions) {
    const component = action.definition.panel?.component;
    return Boolean(
        component &&
            !component.compact &&
            !component.menu &&
            !component.isDetailsHub &&
            actions.actionGroupDescriptions
                .get(action.sequenceGroup)
                ?.tags.some((tag) => SUB_PANEL_GROUP_TAGS.includes(tag))
    );
}

/** Whether the panel of the action is shown by @see GroupedPanel: the details or one of their sections. */
export function usesGroupedPanel(action, actions) {
    return Boolean(
        action.definition.panel?.component.isDetailsHub || isGroupedSubPanel(action, actions)
    );
}

/**
 * Shows a panel reached from the details of the conversation: its header goes back to them when
 * it was opened from there.
 */
export class GroupedPanel extends Component {
    static template = "mail.GroupedPanel";

    setup() {
        super.setup();
        this.props = useProps({
            actions: t.object(),
            panel: t.object(),
        });
        useAncestors({
            inGroupedPanel: { canGoBack: () => this.props.actions.panelStack.length > 0 },
        });
    }
}

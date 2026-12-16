import { attClassObjectToString } from "@mail/utils/common/format";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";
import { Component, onMounted, signal, t, usePlugin, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { ResizablePanel } from "@web/core/resizable_panel/resizable_panel";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { uniqueId } from "@web/core/utils/functions";
import { useBackButton, useService } from "@web/core/utils/hooks";
import { isEventHandled } from "@web/core/utils/misc";

/** @see import("@mail/core/common/action").PanelCloseOptions */
const panelCloseOptionsSchema = t.object({ closeAll: t.boolean().optional() });

/** Renders a panel inside an existing ActionPanel. */
export class InlinePanelContent extends Component {
    static template = "mail.InlinePanelContent";
    props = useProps({ component: t.component(), componentProps: t.object() });

    setup() {
        super.setup();
        useAncestors({ inInlineActionPanel: true });
    }
}

export class ActionPanel extends Component {
    static template = "mail.ActionPanel";
    static components = { ResizablePanel };
    setup() {
        super.setup();
        const parentAncestors = useAncestors();
        this.isInline = parentAncestors.inInlineActionPanel;
        this.ancestors = useAncestors({
            inActionPanel: this.isInline
                ? parentAncestors.inActionPanel
                : {
                      /** @param {import("@mail/core/common/action").PanelCloseOptions} [options] */
                      close: (options) => this.props.close?.(options),
                  },
            inDiscussCallTheme: false,
        });
        this.props = usePropsPlus({
            close: t.function([panelCloseOptionsSchema.optional()]).optional(),
            contentPadding: t.boolean().optional(true),
            /** Content element, either owned by the parent (`contentRef` prop) or local. */
            contentRef: propStatic(
                t.signal(t.instanceOf(HTMLDivElement)).optional(() => signal.ref())
            ),
            icon: t.string().optional(),
            iconClass: t.string().optional(),
            initialWidth: t.number().optional(),
            minWidth: t.number().optional(),
            resizable: t.boolean().optional(true),
            scrollable: t.boolean().optional(true),
            title: t.string().optional(),
        });
        this.store = useService("mail.store");
        this.ui = usePlugin(UIPlugin);
        useBackButton(
            () => this.props.close(),
            () => this.props.close
        );
        this.titleId = uniqueId("o-mail-ActionPanel-title-");
        this.titleRef = signal.ref(HTMLElement);
        onMounted(() => {
            // The panel replaced the one where the focus was, e.g. its row in the details: the
            // focus goes on with it rather than back to the start of the page.
            if (this.isConversationPanel && document.activeElement === document.body) {
                this.titleRef()?.focus();
            }
        });
    }

    /** Whether this panel is about the conversation shown beside it or in a chat window. */
    get isConversationPanel() {
        return Boolean(this.ancestors.inDiscussContent || this.ancestors.inChatWindow);
    }

    /**
     * Escape goes back to the previous panel, or closes the panel. A field handling Escape
     * itself, e.g. to cancel an edit, stops it first. A popover opened from the panel, whose button
     * still has the focus, closes first: it handles Escape itself.
     *
     * @param {KeyboardEvent} ev
     */
    onKeydown(ev) {
        if (
            ev.key !== "Escape" ||
            !this.isConversationPanel ||
            !this.props.close ||
            this.ancestors.threadActions?.overlayActions.length ||
            isEventHandled(ev, "NavigableList.close") ||
            isEventHandled(ev, "Composer.discard")
        ) {
            return;
        }
        ev.stopPropagation();
        const action = this.hasPreviousPanel()
            ? null
            : this.ancestors.threadActions?.currentPanelAction;
        this.props.close();
        // Closed for good: the focus returns to its toggle, e.g. in the header of Discuss.
        action?.actionRef()?.focus();
    }

    /** Whether closing this panel goes back to the panel it was opened from. */
    hasPreviousPanel() {
        return Boolean(this.ancestors.threadActions?.previousPanelActions.length);
    }

    get backButtonTitle() {
        return this.hasPreviousPanel() ? _t("Back to previous panel") : _t("Close panel");
    }

    get classNames() {
        return attClassObjectToString({
            "o-mail-ActionPanel rounded-4 d-flex flex-column position-relative py-2 pt-0 h-100 bg-inherit": true,
            "overflow-auto o-scrollbar-thin": this.props.scrollable,
            "overflow-hidden": !this.props.scrollable,
            "flex-shrink-0": !this.env.inDialog,
            "o-mail-ActionPanel-chatter": this.ancestors.inChatter,
            "o-chatWindow": this.ancestors.inChatWindow,
            "px-2": this.ancestors.inDiscussApp || this.ancestors.inChatWindow,
            rounded: !this.props.resizable,
        });
    }

    get minWidth() {
        return this.props.minWidth;
    }

    get initialWidth() {
        return this.ancestors.inDiscussContent?.panelWidth() ?? this.props.initialWidth;
    }

    /** @param {number} width */
    onResize(width) {
        this.ancestors.inDiscussContent?.setPanelWidth(width);
    }
}

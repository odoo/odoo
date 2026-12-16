import { attClassObjectToString } from "@mail/utils/common/format";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";
import { Component, onMounted, signal, t, usePlugin } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { ResizablePanel } from "@web/core/resizable_panel/resizable_panel";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useBackButton, useService } from "@web/core/utils/hooks";

/** @see import("@mail/core/common/action").PanelCloseOptions */
const panelCloseOptionsSchema = t.object({ closeAll: t.boolean().optional() });

export class ActionPanel extends Component {
    static template = "mail.ActionPanel";
    static components = { ResizablePanel };
    setup() {
        super.setup();
        const { inActionPanel } = useAncestors();
        /** A panel shown in another one, e.g. as a tab of the details, is only its content. */
        this.isInline = Boolean(inActionPanel);
        this.ancestors = useAncestors({
            inActionPanel: inActionPanel ?? {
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
            title: t.string().optional(),
        });
        this.store = useService("mail.store");
        this.ui = usePlugin(UIPlugin);
        useBackButton(
            () => this.props.close(),
            () => this.props.close
        );
        this.backButtonRef = signal.ref(HTMLButtonElement);
        onMounted(() => {
            // The panel replaced the one that had the focus, e.g. the details in a chat window.
            if (document.activeElement === document.body) {
                this.backButtonRef()?.focus();
            }
        });
    }

    get backButtonTitle() {
        return this.ancestors.inMeetingView?.hasPreviousActionPanel
            ? _t("Back to previous panel")
            : _t("Close panel");
    }

    get classNames() {
        return attClassObjectToString({
            "o-mail-ActionPanel rounded-4 overflow-auto o-scrollbar-thin d-flex flex-column position-relative py-2 pt-0 h-100 bg-inherit": true,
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

import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";

import { Component, computed, signal, t, useEffect, useProps } from "@odoo/owl";
import { useAutoresize } from "@web/core/utils/autoresize";
import { useService } from "@web/core/utils/hooks";

/** A text area that wraps long text, grows with it, and saves on blur or Enter. */
export class ChannelInformationField extends Component {
    static template = "discuss.ChannelInformationField";
    props = useProps({
        multiline: t.boolean().optional(false),
        onValidate: t.function([t.string()]),
        placeholder: t.string().optional(""),
        value: t.signal(t.string()),
    });
    textareaRef = signal.ref(HTMLTextAreaElement);

    setup() {
        super.setup();
        this.value = signal("");
        useEffect(() => this.value.set(this.props.value()));
        useAutoresize(this.textareaRef);
    }

    /** @param {KeyboardEvent} ev */
    onKeydown(ev) {
        if (ev.key === "Escape") {
            ev.stopPropagation();
            this.value.set(this.props.value());
        } else if (ev.key !== "Enter" || (this.props.multiline && ev.shiftKey)) {
            return;
        }
        ev.preventDefault();
        this.textareaRef().blur();
    }
}

/** Shows the full name and description of a channel, editable for those allowed to. */
export class ChannelInformationPanel extends Component {
    /** @see PanelDefinition: small content, shown in a popover by a place with a large panel */
    static compact = true;
    static components = { ActionPanel, ChannelInformationField };
    static template = "discuss.ChannelInformationPanel";

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.props = useProps({
            channel: t.instanceOf(useService("mail.store")["discuss.channel"]),
            close: t.function([]),
        });
        this.name = computed(() => this.props.channel.thread.displayName || "");
        this.description = computed(() => this.props.channel.description || "");
    }
}

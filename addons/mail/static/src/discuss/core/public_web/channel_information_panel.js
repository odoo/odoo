import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";

import { Component, computed, signal, t, untrack, useEffect, useProps } from "@odoo/owl";
import { useAutoresize } from "@web/core/utils/autoresize";
import { useService } from "@web/core/utils/hooks";

/** A text area that wraps long text, grows with it, and saves on blur or Enter. */
export class ChannelInformationField extends Component {
    static template = "discuss.ChannelInformationField";
    props = useProps({
        focused: t.boolean().optional(false),
        multiline: t.boolean().optional(false),
        onFocused: t.function([]).optional(),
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
        useEffect(() => {
            const el = this.textareaRef();
            if (el && this.props.focused) {
                el.focus();
                el.setSelectionRange(el.value.length, el.value.length);
                untrack(() => this.props.onFocused?.());
            }
        });
    }

    /** @param {KeyboardEvent} ev */
    onKeydown(ev) {
        if (ev.isComposing) {
            return;
        }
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

/**
 * Shows the full name and description of a channel, editable for those allowed to. The field
 * clicked in the header of Discuss to open it gets the focus, @see focusRequest.
 */
export class ChannelInformationPanel extends Component {
    static components = { ActionPanel, ChannelInformationField };
    static template = "discuss.ChannelInformationPanel";

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.props = useProps({
            channel: t.instanceOf(useService("mail.store")["discuss.channel"]),
            close: t.function([]),
            /** "name" or "description": the field to focus, reset once focused. */
            focusRequest: t.signal(t.string()).optional(),
        });
        this.name = computed(() => this.props.channel.displayName || "");
        this.description = computed(() => this.props.channel.description || "");
        /** The read-only field flashed to show where the clicked item is. */
        this.highlighted = signal(null);
        useEffect(() => {
            const field = this.props.focusRequest?.();
            if (field && !this.isEditable(field)) {
                untrack(() => {
                    this.highlighted.set(field);
                    this.clearFocusRequest();
                });
            }
        });
    }

    /** @param {"name"|"description"} field */
    isEditable(field) {
        return field === "name"
            ? this.props.channel.isAllowedToRename
            : this.props.channel.allowEditDescription;
    }

    /** @param {"name"|"description"} field */
    isFocusRequested(field) {
        return this.props.focusRequest?.() === field;
    }

    clearFocusRequest() {
        this.props.focusRequest?.set(null);
    }
}

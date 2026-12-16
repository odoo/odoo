import { Component, signal, t, useEffect, useProps } from "@odoo/owl";
import { useAutoresize } from "@web/core/utils/autoresize";

/** A text area that wraps long text and grows with it. Enter or leaving it saves, Escape cancels. */
export class ConversationDetailsField extends Component {
    static template = "mail.ConversationDetailsField";

    setup() {
        super.setup();
        this.props = useProps({
            autofocus: t.boolean().optional(false),
            className: t.string().optional(""),
            label: t.string(),
            multiline: t.boolean().optional(false),
            /** Called once the field is left, whether its value was saved or not. */
            onDone: t.function([]).optional(),
            onValidate: t.function([t.string()]),
            value: t.signal(t.string()),
        });
        this.textareaRef = signal.ref(HTMLTextAreaElement);
        this.value = signal("");
        useEffect(() => this.value.set(this.props.value()));
        useAutoresize(this.textareaRef, {
            onResize: (el) => {
                if (this.props.multiline) {
                    // Let the wrapper follow the capped textarea height, not its full content.
                    el.parentElement.style.removeProperty("height");
                }
            },
        });
        useEffect(() => {
            const el = this.textareaRef();
            if (this.props.autofocus && el) {
                el.focus({ preventScroll: true });
                el.setSelectionRange(0, 0);
                el.scrollTop = 0;
            }
        });
    }

    async onBlur() {
        await this.props.onValidate(this.value());
        // Shows the saved value, e.g. trimmed, or the previous one when it was refused.
        this.value.set(this.props.value());
        this.props.onDone?.();
    }

    /** @param {KeyboardEvent} ev */
    onKeydown(ev) {
        const isEscape = ev.key === "Escape";
        const isEnter = ev.key === "Enter" && !(this.props.multiline && ev.shiftKey);
        if (ev.isComposing || !(isEscape || isEnter)) {
            return;
        }
        if (isEscape) {
            ev.stopPropagation(); // it cancels the edit, and does not close the panel
            this.value.set(this.props.value());
        }
        ev.preventDefault();
        this.textareaRef().blur();
    }
}

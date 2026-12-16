import { Component, signal, t, useEffect, useProps } from "@odoo/owl";
import { useAutoresize } from "@web/core/utils/autoresize";
import { uniqueId } from "@web/core/utils/functions";

/**
 * A text area that wraps long text and grows with it. Enter or leaving it saves, Escape cancels,
 * and a refused value is explained.
 */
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
            placeholder: t.string().optional(""),
            /** @type {(value: string) => string|undefined} the reason a value is refused */
            validate: t.function([t.string()]).optional(),
            value: t.signal(t.string()),
        });
        this.textareaRef = signal.ref(HTMLTextAreaElement);
        this.errorId = uniqueId("o-mail-ConversationDetailsField-error-");
        this.value = signal("");
        this.error = signal("");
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

    /** @returns {boolean} whether the value can be saved, otherwise the reason is shown */
    check() {
        this.error.set(this.props.validate?.(this.value()) ?? "");
        return !this.error();
    }

    async onBlur() {
        try {
            if (this.value().trim() !== this.props.value().trim() && this.check()) {
                await this.props.onValidate(this.value());
            }
        } finally {
            // Shows the saved value, e.g. trimmed, or the previous one when it was refused.
            this.value.set(this.props.value());
            this.props.onDone?.();
        }
    }

    onInput() {
        this.error.set("");
    }

    /** @param {KeyboardEvent} ev */
    onKeydown(ev) {
        if (ev.isComposing) {
            return;
        }
        if (ev.key === "Escape") {
            // Cancels: the field is left with its saved value.
            ev.stopPropagation();
            this.error.set("");
            this.value.set(this.props.value());
        } else if (ev.key !== "Enter" || (this.props.multiline && ev.shiftKey)) {
            return;
        } else if (!this.check()) {
            // Kept to be corrected: leaving the field instead restores the saved value.
            ev.preventDefault();
            return;
        }
        ev.preventDefault();
        this.textareaRef().blur();
    }
}

import { t, useEffect, useListener, useProps } from "@odoo/owl";
import { AutoComplete, autoCompleteProps } from "@web/core/autocomplete/autocomplete";

export class AutoCompleteWithPages extends AutoComplete {
    props = useProps({
        ...autoCompleteProps,
        dropdownTarget: t.instanceOf(HTMLElement),
    });
    static template = "website.AutoCompleteWithPages";

    setup() {
        super.setup();
        // Both reads are tracked, so this re-seeds the input when the ref signal
        // is populated on mount and whenever the `dropdownTarget` prop changes.
        useEffect(() => {
            const inputEl = this.inputRef();
            if (inputEl) {
                inputEl.value = this.dropdownTarget.value;
            }
        });
        useEffect(() => {
            const targetEl = this.dropdownTarget;
            targetEl.setAttribute("aria-controls", this.listId);
            return () => targetEl.removeAttribute("aria-controls");
        });
        // dropdownTarget outlives this component; a trailing event on teardown
        // can fire when the input ref is already null.
        const whenMounted = (handler) => (ev) => {
            if (this.inputRef()) {
                handler.call(this, ev);
            }
        };
        useListener(() => this.dropdownTarget, "blur", whenMounted(this.onInputBlur));
        useListener(() => this.dropdownTarget, "click", whenMounted(this._syncInputClick));
        useListener(() => this.dropdownTarget, "change", whenMounted(this.onInputChange));
        useListener(() => this.dropdownTarget, "input", whenMounted(this._syncInputValue));
        useListener(() => this.dropdownTarget, "keydown", whenMounted(this.onInputKeydown));
        useListener(() => this.dropdownTarget, "focus", whenMounted(this.onInputFocus));
    }

    get dropdownTarget() {
        return this.props.dropdownTarget;
    }

    _syncInputClick(ev) {
        ev.stopPropagation();
        this.onInputClick(ev);
    }

    async _syncInputValue() {
        if (this.inputRef()) {
            this.inputRef().value = this.dropdownTarget.value;
            this.onInput();
        }
    }

    /**
     * @override
     */
    onInputFocus(ev) {
        this.restoreActiveItem();
        this.dropdownTarget.setSelectionRange(0, this.dropdownTarget.value.length);
        this.props.onFocus(ev);
    }
}

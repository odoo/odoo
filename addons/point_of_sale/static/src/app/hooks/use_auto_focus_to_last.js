import { onMounted, onPatched } from "@odoo/owl";

/**
 * Focuses the last input inside the given root element.
 *
 * @param {() => HTMLElement | null} rootRef an Owl 3 signal ref to the root
 *  element containing the inputs.
 */
export function useAutoFocusToLast(rootRef) {
    let target = null;
    function autofocus() {
        const prevTarget = target;
        const allInputs = rootRef().querySelectorAll("input");
        target = allInputs[allInputs.length - 1];
        if (target && target !== prevTarget) {
            target.focus();
            target.selectionStart = target.selectionEnd = target.value.length;
        }
    }
    onMounted(autofocus);
    onPatched(autofocus);
}

import { onMounted, onPatched, signal, useListener } from "@odoo/owl";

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

export function useIsChildLarger(containerRef) {
    const isLarger = signal(false);
    const maxItems = signal(0);

    const computeSize = () => {
        const el = containerRef();
        if (!el || !el.children.length) {
            return;
        }

        let acc = 0;
        let nbrItems = 0;
        let anyChildLarger = false;
        const containerWidth = el.clientWidth - 10;

        for (const child of el.children) {
            acc += child.clientWidth;
            if (acc < containerWidth) {
                nbrItems++;
            } else {
                anyChildLarger = true;
                break;
            }
        }

        isLarger.set(anyChildLarger);
        maxItems.set(nbrItems);
        if (isLarger()) {
            maxItems.set(Math.max(0, maxItems() - 1));
        }
    };

    useListener(window, "resize", () => {
        computeSize();
    });

    return {
        get isLarger() {
            return isLarger();
        },
        get maxItems() {
            return maxItems();
        },
        reload: () => {
            computeSize();
        },
    };
}

import { onMounted, onPatched, proxy, signal, useListener } from "@odoo/owl";
import { ConnectionLostError } from "@web/core/network/rpc";
import { KeepLast } from "@web/core/utils/concurrency";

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

export function useAsyncLockedMethod(method) {
    let called = false;
    return async (...args) => {
        if (called) {
            return;
        }
        try {
            called = true;
            return await method(...args);
        } finally {
            called = false;
        }
    };
}

/**
 * Wrapper for an async function that exposes the status of the function call.
 *
 * Sample use case:
 * ```js
 * {
 *   // inside in a component
 *   this.doPrint = useTrackedAsync(() => this.printOrderReceipt())
 *   this.doPrint.status === 'idle'
 *   this.doPrint.call() // triggers the given async function
 *   this.doPrint.status === 'loading'
 *   ['success', 'error].includes(this.doPrint.status) && this.doPrint.result
 * }
 * ```
 * @param {(...args: any[]) => Promise<any>} asyncFn
 * @param {{ keepLast?: boolean }} [options] - Options for managing concurrency.
 */
export function useTrackedAsync(asyncFn, options = {}) {
    /**
     * @type {{
     *  status: 'idle' | 'loading' | 'error' | 'success',
     * result: any,
     * lastArgs: any[]
     * }}
     */
    const state = proxy({
        status: "idle",
        result: null,
        lastArgs: null,
    });

    const { keepLast = false } = options;

    const baseMethod = async (...args) => {
        state.status = "loading";
        state.result = null;
        state.lastArgs = args;
        try {
            const result = await asyncFn(...args);
            state.status = "success";
            state.result = result;
        } catch (error) {
            state.status = "error";
            state.result = error;
            if (error instanceof ConnectionLostError) {
                throw error;
            }
        }
    };

    let call;
    if (keepLast) {
        const keepLastInstance = new KeepLast();
        call = (...args) => keepLastInstance.add(baseMethod(...args));
    } else {
        call = useAsyncLockedMethod(baseMethod);
    }

    return {
        get status() {
            return state.status;
        },
        get result() {
            return state.result;
        },
        get lastArgs() {
            return state.lastArgs;
        },
        call,
    };
}

export function useIsChildLarger(containerRef, moreButtonRef) {
    const isLarger = signal(false);
    const maxItems = signal(0);

    const computeSize = () => {
        const el = containerRef();
        if (!el) {
            return;
        }

        const gap = parseFloat(getComputedStyle(el).columnGap) || 0;
        const outerWidth = (node) => node.getBoundingClientRect().width + gap;
        const moreButton = moreButtonRef();
        const itemWidths = [...el.children].filter((c) => c !== moreButton).map(outerWidth);
        const countFitting = (available) => {
            let used = 0;
            const overflowIndex = itemWidths.findIndex((width) => (used += width) > available);
            return overflowIndex === -1 ? itemWidths.length : overflowIndex;
        };

        const containerWidth = outerWidth(el);
        const larger = countFitting(containerWidth) < itemWidths.length;
        const reserved = larger && moreButton ? outerWidth(moreButton) : 0;
        isLarger.set(larger);
        maxItems.set(countFitting(containerWidth - reserved));
    };

    useListener(window, "resize", computeSize);

    return {
        get isLarger() {
            return isLarger();
        },
        get maxItems() {
            return maxItems();
        },
        reload: computeSize,
    };
}

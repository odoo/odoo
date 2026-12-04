import { EventBus, onMounted, onPatched, onWillDestroy, onWillUnmount } from "@odoo/owl";
import { reposition } from "@web/core/position/utils";
import { omit } from "@web/core/utils/objects";
import { useThrottleForAnimation } from "@web/core/utils/timing";
import { useEnv, useSubEnv } from "@web/owl2/utils";

/**
 * @typedef {import("@web/core/position/utils").ComputePositionOptions} ComputePositionOptions
 * @typedef {import("@web/core/position/utils").PositioningSolution} PositioningSolution
 *
 * @typedef {Object} UsePositionOptionsExtensionType
 * @property {(popperElement: HTMLElement, solution: PositioningSolution) => void} [onPositioned]
 *  callback called when the positioning is done.
 * @typedef {ComputePositionOptions & UsePositionOptionsExtensionType} UsePositionOptions
 * @property {boolean} [rememberPosition=true]
 *  keep the last position as the preferred one
 *
 * @typedef PositioningControl
 * @property {() => void} lock prevents further positioning updates
 * @property {() => void} unlock allows further positioning updates (triggers an update right away)
 */

export const POSITION_BUS = Symbol("position-bus");

/**
 * Like `container.contains(node)`, but also looks through the shadow roots
 * and the same-origin iframes between `container` and `node`.
 *
 * @param {Node} container
 * @param {Node} [node]
 * @returns {boolean}
 */
function containsComposed(container, node) {
    while (node) {
        if (container.contains(node)) {
            return true;
        }
        const root = node.getRootNode();
        node =
            root.nodeType === Node.DOCUMENT_FRAGMENT_NODE
                ? root.host
                : root.defaultView?.frameElement;
    }
    return false;
}

/**
 * Makes sure that the `popper` element is always
 * placed at `position` from the `target` element.
 * If doing so the `popper` element is clipped off `container`,
 * sensible fallback positions are tried.
 * If all of fallback positions are also clipped off `container`,
 * the original position is used.
 *
 * Note: The popper element should be bound to the given ref with t-ref.
 *
 * @param {import("@web/core/utils/hooks").Ref} popperRef ref on the popper element
 * @param {() => HTMLElement} getTarget
 * @param {UsePositionOptions} [options={}] the options to be used for positioning
 * @returns {PositioningControl}
 *  control object to lock/unlock the positioning.
 */
export function usePosition(popperRef, getTarget, options = {}) {
    const rememberPosition = options.rememberPosition ?? true;
    const getPopperEl = popperRef;
    let lock = false;
    const update = () => {
        const popperEl = getPopperEl();
        const targetEl = getTarget();
        if (!popperEl || !targetEl?.isConnected || lock) {
            // No compute needed
            return false;
        }
        const repositionOptions = omit(options, "onPositioned");
        const solution = reposition(popperEl, targetEl, repositionOptions);
        // Don't memorize center position because it's a fallback that we don't want to keep if possible
        if (rememberPosition && solution.direction !== "center") {
            options.position = `${solution.direction}-${solution.variant}`; // memorize last position
        }
        options.onPositioned?.(popperEl, solution);
        return true;
    };

    const env = useEnv();
    const bus = env[POSITION_BUS] || new EventBus();

    let executingUpdate = false;
    const batchedUpdate = async () => {
        // not same as batch, here we're executing once and then awaiting.
        // Only open the batching window when a reposition actually happened:
        // update() may run before the popper ref is set (its subtree commits
        // later in the same task), and consuming the window then would drop
        // the "update" trigger that follows the ref assignment, leaving the
        // popper unpositioned until an unrelated event repositions it.
        if (!executingUpdate && update()) {
            executingUpdate = true;
            await Promise.resolve();
            executingUpdate = false;
        }
    };
    bus.addEventListener("update", batchedUpdate);
    onWillDestroy(() => bus.removeEventListener("update", batchedUpdate));

    const isTopmost = !(POSITION_BUS in env);
    if (isTopmost) {
        useSubEnv({ [POSITION_BUS]: bus });
    }

    const throttledUpdate = useThrottleForAnimation(() => bus.trigger("update"));
    let stopListening;
    const updatePosition = () => {
        stopListening?.();
        stopListening = null;
        // Reposition
        bus.trigger("update");

        if (isTopmost) {
            // Attach listeners to keep the positioning up to date
            const scrollListener = (e) => {
                if (getPopperEl()?.contains(e.target)) {
                    // In case the scroll event occurs inside the popper, do not reposition
                    return;
                }
                if (!containsComposed(e.target, getTarget())) {
                    // the position target isn't inside the scrolled area, no need to reposition
                    return;
                }
                throttledUpdate();
            };
            // Scroll events are not composed: from inside a shadow root, they
            // never reach the document. So listen on every shadow root between
            // the target and its document, on that document, and on the top
            // document when the target is in a same-origin iframe
            // (c.f. html_builder, livechat embed).
            const listenRoots = new Set();
            const target = getTarget();
            if (target?.ownerDocument) {
                listenRoots.add(target.ownerDocument);
            }
            let rootNode = target?.getRootNode();
            while (rootNode?.nodeType === Node.DOCUMENT_FRAGMENT_NODE) {
                listenRoots.add(rootNode);
                rootNode = rootNode.host.getRootNode();
            }
            const targetWindow = target?.ownerDocument?.defaultView;
            if (targetWindow && targetWindow.top !== targetWindow) {
                try {
                    listenRoots.add(targetWindow.top.document);
                } catch {
                    // Don't access the top document if it is not allowed.
                    // (i.e. iframe origin or sandbox restriction)
                }
            }
            for (const root of listenRoots) {
                root.addEventListener("scroll", scrollListener, { capture: true });
                root.addEventListener("load", throttledUpdate, { capture: true });
            }
            window.addEventListener("resize", throttledUpdate);
            stopListening = () => {
                for (const root of listenRoots) {
                    root.removeEventListener("scroll", scrollListener, { capture: true });
                    root.removeEventListener("load", throttledUpdate, { capture: true });
                }
                window.removeEventListener("resize", throttledUpdate);
            };
        }
    };
    onMounted(updatePosition);
    onPatched(updatePosition);
    onWillUnmount(() => stopListening?.());

    return {
        lock: () => {
            lock = true;
        },
        unlock: () => {
            lock = false;
            bus.trigger("update");
        },
    };
}

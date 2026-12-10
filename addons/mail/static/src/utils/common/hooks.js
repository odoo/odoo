import {
    computed,
    onMounted,
    onPatched,
    onWillDestroy,
    onWillUnmount,
    proxy,
    shallowEqual,
    signal,
    untrack,
    useEffect,
    useListener,
    useOnChange,
    usePlugin,
    useProps,
    useScope,
} from "@odoo/owl";

import { CallPermissionDeniedDialog } from "@mail/discuss/call/common/call_permission_denied_dialog";
import { monitorAudio } from "@mail/utils/common/media_monitoring";
import { OVERLAY_SYMBOL } from "@web/core/overlay/overlay_container";
import { useEnv } from "@web/owl2/utils";
import { makeDraggableHook } from "@web/core/utils/draggable_hook_builder_owl";
import { useService } from "@web/core/utils/hooks";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { localization } from "@web/core/l10n/localization";
import { clamp } from "@web/core/utils/numbers";
import { useDebounced } from "@web/core/utils/timing";

/**
 * Version of usePlugin() where the plugin is allowed to not be provided by any parented component.
 *
 * @template T
 * @param {T extends import("@odoo/owl").PluginConstructor} pluginType
 * @returns {import("@odoo/owl").PluginInstance<T>|undefined}
 */
export function useMaybePlugin(pluginType) {
    if (useScope().pluginManager?.getPluginById(pluginType.id)) {
        return usePlugin(pluginType);
    }
    return undefined;
}

export function onExternalClick(ref, cb) {
    let downTarget, upTarget;
    let targetDocument = document;
    function onClick(ev) {
        const el = ref();
        if (el && !el.contains(ev.composedPath()[0])) {
            cb(ev, { downTarget, upTarget });
            upTarget = downTarget = null;
        }
    }
    function onMousedown(ev) {
        downTarget = ev.target;
    }
    function onMouseup(ev) {
        upTarget = ev.target;
    }
    onMounted(() => {
        targetDocument = ref()?.ownerDocument || document;
        targetDocument.body.addEventListener("mousedown", onMousedown, true);
        targetDocument.body.addEventListener("mouseup", onMouseup, true);
        targetDocument.body.addEventListener("click", onClick, true);
    });
    onWillUnmount(() => {
        targetDocument.body.removeEventListener("mousedown", onMousedown, true);
        targetDocument.body.removeEventListener("mouseup", onMouseup, true);
        targetDocument.body.removeEventListener("click", onClick, true);
    });
}

/**
 * Hook that allows to determine precisely when refs are (mouse-)hovered.
 * Should provide a list of refs, and can add callbacks when elements are
 * hovered-in (onHover), hovered-out (onAway).
 *
 * @param {import("@odoo/owl").Signal<HTMLElement> | import("@odoo/owl").Signal<HTMLElement>[]} refs signal refs that determine whether this is in state "hovering".
 * @param {Object} param1
 * @param {() => void} [param1.onHover] callback when hovering the refs.
 * @param {() => void} [param1.onAway] callback when stop hovering the refs.
 * @param {() => Array} [param1.stateObserver] when provided, function that, when called, returns list of
 *   reactive state related to presence of targets' el. This is used to help the hook detect when the targets
 *   are removed from DOM, to properly mark the hovered target as non-hovered.
 */
export function useHover(refs, { onHover, onAway, stateObserver } = {}) {
    refs = Array.isArray(refs) ? refs : [refs];
    let wasHovering = false;
    let awayTimeout;
    let lastHoveredRef;
    const state = proxy({
        set isHover(newIsHover) {
            if (this._isHover !== newIsHover) {
                this._isHover = newIsHover;
                this._count++;
            }
        },
        get isHover() {
            void this._count;
            return this._isHover;
        },
        _count: 0,
        _isHover: false,
        refs,
    });
    /** @param {boolean} hovering */
    function setHover(hovering) {
        if (hovering && !wasHovering) {
            state.isHover = true;
            clearTimeout(awayTimeout);
            if (typeof onHover === "function") {
                onHover();
            }
        } else if (!hovering) {
            state.isHover = false;
            clearTimeout(awayTimeout);
            if (typeof onAway === "function") {
                awayTimeout = setTimeout(() => {
                    onAway();
                }, 100);
            }
        }
        wasHovering = hovering;
    }
    /** @param {MouseEvent} ev */
    function onmouseenter(ev) {
        if (state.isHover) {
            return;
        }
        for (const ref of state.refs) {
            const el = ref();
            if (!el) {
                continue;
            }
            if (el.contains(ev.target)) {
                setHover(true);
                lastHoveredRef = ref;
                return;
            }
        }
    }
    /** @param {MouseEvent} ev */
    function onmouseleave(ev) {
        if (!state.isHover) {
            return;
        }
        for (const ref of state.refs) {
            const el = ref();
            if (!el) {
                continue;
            }
            if (el.contains(ev.relatedTarget)) {
                return;
            }
        }
        setHover(false);
        lastHoveredRef = null;
    }

    for (const ref of refs) {
        useListener(ref, "mouseenter", (ev) => onmouseenter(ev), true);
        useListener(ref, "mouseleave", (ev) => onmouseleave(ev), true);
    }

    if (stateObserver) {
        useOnChange(stateObserver, (open) => {
            // Note: stateObserver is essentially used with useDropdownState()?.isOpen.
            // While isOpen can become false, the ref() can still be there for a short period of time.
            // Relying on isOpen becoming false forces good syncing of isHover state on dropdown close.
            if ((lastHoveredRef && !lastHoveredRef()) || !open) {
                setHover(false);
                lastHoveredRef = null;
            }
        });
    }
    return state;
}

export const PEEK_DELAY = 150;

/**
 * Calls `onIntent` when the element is about to be left clicked, on pointer down. Useful
 * to start loading what the click opens.
 *
 * @param {import("@odoo/owl").Signal<Element>} ref
 * @param {(ev: PointerEvent) => void} onIntent
 * @param {Object} [options]
 * @param {string} [options.ignoreSelector] events from matching targets are ignored
 */
export function onClickIntent(ref, onIntent, { ignoreSelector } = {}) {
    useListener(ref, "pointerdown", (ev) => {
        if (ev.button === 0 && !(ignoreSelector && ev.target.closest?.(ignoreSelector))) {
            onIntent(ev);
        }
    });
}

/**
 * Calls `onEnter` when a mouse starts moving on the element (after `delay`, if the mouse is
 * still on it), and `onLeave` when the pointer leaves it. Reacts to a mouse move rather than
 * to the enter events: a tap, or content moving under a still pointer, fire the enter events
 * too, but no mouse `pointermove`. `onEnter` is called again only once the pointer left.
 *
 * @param {import("@odoo/owl").Signal<Element>} ref
 * @param {Object} options
 * @param {() => void} options.onEnter
 * @param {() => void} [options.onLeave]
 * @param {number} [options.delay=0] in ms
 * @returns {{ cancel: () => void }} `cancel` drops a delayed `onEnter` that is not called yet
 */
export function useMouseHover(ref, { delay = 0, onEnter, onLeave }) {
    const enter = useDebounced(onEnter, delay);
    let hasMouseMoved = false;
    useListener(ref, "pointermove", (ev) => {
        if (ev.pointerType === "mouse" && !hasMouseMoved) {
            hasMouseMoved = true;
            enter();
        }
    });
    useListener(ref, "pointerleave", () => {
        hasMouseMoved = false;
        enter.cancel();
        onLeave?.();
    });
    return { cancel: enter.cancel };
}

/**
 * Hook returning reactive scroll state for a given scrollable element.
 *
 * @param {import("@odoo/owl").Signal<Element>} ref - The ref of the scrollable element.
 * @returns {{
 *   hasScrollbar: boolean,
 *   canScrollBefore: boolean,
 *   canScrollAfter: boolean
 * }}
 */
export function useScrollState(ref) {
    const state = proxy({
        hasScrollbar: false,
        canScrollBefore: false,
        canScrollAfter: false,
    });
    function computeState() {
        const el = ref();
        if (!el) {
            return;
        }
        const hasVScroll = el.scrollHeight > el.clientHeight + 1;
        const hasHScroll = el.scrollWidth > el.clientWidth + 1;
        state.hasScrollbar = hasVScroll || hasHScroll;
        if (hasVScroll) {
            const scrollTop = el.scrollTop;
            state.canScrollBefore = scrollTop > 0;
            state.canScrollAfter = scrollTop + el.clientHeight < el.scrollHeight - 1;
        } else if (hasHScroll) {
            const scrollLeft = el.scrollLeft;
            state.canScrollBefore = scrollLeft > 0;
            state.canScrollAfter = scrollLeft + el.clientWidth < el.scrollWidth - 1;
        } else {
            state.canScrollBefore = false;
            state.canScrollAfter = false;
        }
    }
    useListener(ref, "scroll", computeState);
    useEffect(() => {
        const el = ref();
        if (!el) {
            return;
        }
        computeState();
        const resizeObserver = new ResizeObserver(computeState);
        resizeObserver.observe(el);
        return () => resizeObserver.disconnect();
    });
    return state;
}

/**
 * Hook that execute the callback function each time the scrollable element hit
 * the bottom minus the threshold.
 *
 * @param {import("@odoo/owl").Signal<HTMLElement|null>} ref signal ref of the scrollable element
 * @param {function} callback function to execute when scroll hit the bottom minus the threshold
 * @param {number} threshold number of threshold pixel to trigger the callback
 */
export function useOnBottomScrolled(ref, callback, threshold = 1) {
    useListener(ref, "scroll", () => {
        const el = ref();
        if (Math.abs(el.scrollTop + el.clientHeight - el.scrollHeight) < threshold) {
            callback();
        }
    });
}

/**
 * Observes the visibility of the element of `ref` while `ready`. The element is
 * observed from the mount/patch following a change of `ref`, or of `ready` to
 * true, i.e. once the patched DOM is scrolled in place: observed from the
 * change itself, it could be reported visible before the patch scrolls it away
 * (e.g. to a highlighted message). The rendering of the component must read
 * `ready` so that a patch follows its change. A change of `ref` is also
 * followed when the element is patched by another component (e.g. in a slot).
 * The observation stops as soon as `ready` turns false.
 *
 * @param {import("@odoo/owl").Signal<HTMLElement>} ref
 * @param {function} [cb] called with the visibility on each change
 * @param {Object} [options]
 * @param {boolean} [options.ready=true] whether the element can be observed
 */
export function useVisible(ref, cb, { ready = true } = {}) {
    const state = proxy({
        isVisible: undefined,
        ready,
    });
    function setValue(value) {
        state.isVisible = value;
        cb?.(state.isVisible);
    }
    const observer = new IntersectionObserver((entries) => {
        setValue(entries.at(-1).isIntersecting);
    });
    let observedEl;
    const unobserve = () => {
        if (observedEl) {
            setValue(undefined);
            observer.unobserve(observedEl);
            observedEl = undefined;
        }
    };
    const observe = () => {
        const el = state.ready ? ref() : undefined;
        if (el === observedEl) {
            return;
        }
        unobserve();
        if (el) {
            observer.observe(el);
            observedEl = el;
        }
    };
    /**
     * Reads the current layout, as the observer can report a scroll after its "scrollend".
     *
     * @returns {Promise<boolean|undefined>} undefined when not observed
     */
    state.readVisibility = () => {
        const el = observedEl;
        if (!el) {
            return Promise.resolve(undefined);
        }
        const { promise, resolve } = Promise.withResolvers();
        const readObserver = new IntersectionObserver((entries) => {
            readObserver.disconnect();
            resolve(el === observedEl ? entries.at(-1).isIntersecting : undefined);
        });
        readObserver.observe(el);
        return promise;
    };
    onMounted(observe);
    onPatched(observe);
    // the ref can be patched by another component (e.g. in a slot)
    useOnChange(() => [ref()], observe);
    useOnChange(
        () => [state.ready],
        (ready) => {
            if (!ready) {
                unobserve();
            }
        },
        { initialRun: false }
    );
    onWillUnmount(unobserve);
    return state;
}

export function useMicrophoneVolume() {
    let isClosed = false;
    let audioTrack = null;
    let disconnectAudioMonitor;
    let audioMonitorPromise;
    const store = useService("mail.store");
    const state = proxy({
        isReady: true,
        isActive: false,
        value: 0,
        toggle: async () => {
            if (!state.isReady) {
                return;
            }
            state.isReady = false;
            disconnectAudioMonitor?.();
            disconnectAudioMonitor = undefined;
            if (audioTrack) {
                audioTrack.stop();
                audioTrack = null;
                state.isReady = true;
                state.isActive = false;
                state.value = 0;
                return;
            }
            let track;
            try {
                const audioStream = await window.navigator.mediaDevices.getUserMedia({
                    audio: store.settings.audioConstraints,
                });
                track = audioStream.getAudioTracks()[0];
            } catch {
                store.dialog.add(CallPermissionDeniedDialog, {
                    permissionType: "microphone",
                });
                return;
            }
            if (isClosed) {
                track.stop();
                return;
            }
            audioMonitorPromise = monitorAudio(track, {
                onTic: (value) => {
                    state.value = value;
                },
                processInterval: 100,
            });
            disconnectAudioMonitor = await audioMonitorPromise;
            audioTrack = track;
            state.isActive = true;
            state.isReady = true;
        },
    });
    onWillUnmount(async () => {
        isClosed = true;
        await audioMonitorPromise;
        audioTrack?.stop();
        disconnectAudioMonitor?.();
    });
    return state;
}

export function useSelection({ ref, model, preserveOnClickAwayPredicate = () => false }) {
    const ui = usePlugin(UIPlugin);
    const elRef = ref;
    const getEl = () => untrack(elRef);
    function onSelectionChange() {
        const el = getEl();
        const activeElement = el?.getRootNode().activeElement;
        if (activeElement && activeElement === el) {
            Object.assign(model, {
                start: el.selectionStart,
                end: el.selectionEnd,
                direction: el.selectionDirection,
            });
        }
    }
    onExternalClick(elRef, async (ev) => {
        if (await preserveOnClickAwayPredicate(ev)) {
            return;
        }
        const el = getEl();
        if (!el) {
            return;
        }
        Object.assign(model, {
            start: el.value.length,
            end: el.value.length,
            direction: el.selectionDirection,
        });
    });
    onMounted(() => document.addEventListener("selectionchange", onSelectionChange));
    onWillUnmount(() => document.removeEventListener("selectionchange", onSelectionChange));
    // on the element, like `t-model`: the selection is synced with the text, even from an
    // `input` event that does not bubble (`selectionchange` only follows asynchronously)
    useListener(elRef, "input", onSelectionChange);
    return {
        restore() {
            getEl()?.setSelectionRange(model.start, model.end, model.direction);
        },
        moveCursor(position) {
            model.start = model.end = position;
            const el = getEl();
            if (el && !ui.isSmall()) {
                // In mobile, selection seems to adjust correctly.
                // Don't programmatically adjust, otherwise it shows soft keyboard!
                el.selectionStart = el.selectionEnd = position;
            }
        },
    };
}

/**
 * Runs the calls one after the other, skipping the queued call a newer one replaces. The
 * signal given to a call is aborted as soon as a newer call is made.
 */
export function useSequential() {
    /** @type {AbortController|undefined} */
    let abortController;
    let inProgress = false;
    let nextFunction;
    let nextResolve;
    let nextReject;
    async function call() {
        const resolve = nextResolve;
        const reject = nextReject;
        const func = nextFunction;
        nextResolve = undefined;
        nextReject = undefined;
        nextFunction = undefined;
        inProgress = true;
        abortController = new AbortController();
        try {
            const data = await func(abortController.signal);
            resolve(data);
        } catch (e) {
            reject(e);
        }
        inProgress = false;
        if (nextFunction && nextResolve) {
            call();
        }
    }
    /** @param {(abortSignal: AbortSignal) => Promise<any>} func */
    return (func) => {
        abortController?.abort();
        nextResolve?.();
        const prom = new Promise((resolve, reject) => {
            nextResolve = resolve;
            nextReject = reject;
        });
        nextFunction = func;
        if (!inProgress) {
            call();
        }
        return prom;
    };
}

/** @param {import("@web/core/dropdown/dropdown_hooks").DropdownState} [dropdownState] */
export function useDiscussSystray(dropdownState) {
    const ui = usePlugin(UIPlugin);
    if (dropdownState) {
        useEffect(() => {
            if (dropdownState.isOpen) {
                document.body.classList.add("o-mail-discuss-systray-menu-open");
            } else {
                document.body.classList.remove("o-mail-discuss-systray-menu-open");
            }
        });
    }
    return {
        class: "o-mail-DiscussSystray-class",
        get contentClass() {
            return `d-flex flex-column flex-grow-1 ${
                ui.isSmall() ? "overflow-auto o-scrollbar-thin w-100 mh-100" : ""
            }`;
        },
        get menuClass() {
            return `p-0 o-mail-DiscussSystray ${
                ui.isSmall()
                    ? "o-mail-systrayFullscreenDropdownMenu start-0 w-100 mh-100 d-flex flex-column mt-0 border-0 shadow-lg"
                    : ""
            }`;
        },
    };
}

export const useMovable = makeDraggableHook({
    name: "useMovable",
    onWillStartDrag({ ctx, addCleanup, addStyle, getRect }) {
        ctx.current.container = document.createElement("div");
        addStyle(ctx.current.container, {
            position: "fixed",
            top: 0,
            bottom: 0,
            left: 0,
            right: 0,
        });
        ctx.current.element.after(ctx.current.container);
        addCleanup(() => ctx.current.container.remove());
    },
    onDragStart: () => true,
    onDragEnd: () => true,
    onDrop({ ctx, getRect }) {
        const { top, left } = getRect(ctx.current.element);
        return { top, left };
    },
});

export const LONG_PRESS_DELAY = 400;

/**
 * Subscribes to long press events on the element matching the given ref name.
 * It internally prevents false positives caused by scroll gestures.
 *
 * @param {import("@odoo/owl").Signal<Element>} ref The ref of the element to listen for long presses on.
 * @param {Object} options
 * @param {() => void} [options.action] Function called when a long press is detected.
 * @param {() => boolean} [options.predicate] Optional function to enable long press detection.
 */
export function useLongPress(ref, { action, predicate = () => true } = {}) {
    const MOVE_TRESHOLD = 10;
    let timer = null;
    let startX = 0;
    let startY = 0;

    function reset() {
        clearTimeout(timer);
        timer = null;
    }
    /** @param {TouchEvent} ev */
    function isTouchTargetInside(ev) {
        return ref()?.contains(ev.target);
    }
    useListener(
        window,
        "touchstart",
        (ev) => {
            if (!isTouchTargetInside(ev) || !predicate()) {
                return;
            }
            const touch = ev.touches[0];
            startX = touch.clientX;
            startY = touch.clientY;
            timer = setTimeout(() => {
                action();
                reset();
            }, LONG_PRESS_DELAY);
        },
        true
    );
    useListener(
        window,
        "touchmove",
        (ev) => {
            if (!isTouchTargetInside(ev) || !timer) {
                return;
            }
            const touch = ev.touches[0];
            const dx = touch.screenX - startX;
            const dy = touch.screenY - startY;
            if (Math.hypot(dx, dy) > MOVE_TRESHOLD) {
                reset();
            }
        },
        true
    );
    useListener(
        window,
        "touchend",
        (ev) => {
            if (isTouchTargetInside(ev)) {
                reset();
            }
        },
        true
    );
    useListener(
        window,
        "touchcancel",
        (ev) => {
            if (isTouchTargetInside(ev)) {
                reset();
            }
        },
        true
    );
}

const SWIPE_THRESHOLD = 64;
const SWIPE_AXIS_THRESHOLD = 10;
const SWIPE_RESISTANCE = 24;

/**
 * Lets the user swipe the element of the given ref with a touch, toward the end of the reading
 * direction.
 *
 * @param {import("@odoo/owl").Signal<HTMLElement>} ref The ref of the element to swipe on.
 * @param {Object} options
 * @param {() => void} options.action Function called when a swipe is detected.
 * @param {() => boolean} [options.predicate] Optional function to enable swipe detection.
 */
export function useSwipe(ref, { action, predicate = () => true }) {
    let start;
    let offset = 0;
    const sign = localization.direction === "rtl" ? -1 : 1;
    function setOffset(value) {
        offset = value;
        ref().style.transform = value ? `translateX(${sign * value}px)` : "";
        // the icon shows after a quarter of the threshold, easing out
        const progress = clamp((value / SWIPE_THRESHOLD - 0.25) / 0.75, 0, 1);
        ref().style.setProperty("--o-mail-swipeProgress", 1 - (1 - progress) ** 2);
        ref().classList.toggle("o-mail-swipeArmed", value >= SWIPE_THRESHOLD);
    }
    const listenerOptions = { passive: true };
    useListener(
        ref,
        "touchstart",
        (ev) => {
            ref().classList.remove("o-mail-swipeReleasing", "o-mail-swipeFired");
            const { clientX: x, clientY: y } = ev.touches[0];
            const path = ev.composedPath();
            // a block scrolled away from its start scrolls back instead
            const isInScrolledBlock = path
                .slice(0, path.indexOf(ref()))
                .some((el) => el.scrollLeft);
            start = predicate() && !isInScrolledBlock ? { x, y } : undefined;
        },
        listenerOptions
    );
    useListener(
        ref,
        "touchmove",
        (ev) => {
            if (!start) {
                return;
            }
            const dx = sign * (ev.touches[0].clientX - start.x);
            const dy = ev.touches[0].clientY - start.y;
            if (!offset) {
                if (Math.max(Math.abs(dx), Math.abs(dy)) < SWIPE_AXIS_THRESHOLD) {
                    return;
                }
                if (Math.abs(dy) > Math.abs(dx)) {
                    start = undefined;
                    return;
                }
            }
            setOffset(
                dx > SWIPE_THRESHOLD
                    ? SWIPE_THRESHOLD +
                          SWIPE_RESISTANCE * Math.log1p((dx - SWIPE_THRESHOLD) / SWIPE_RESISTANCE)
                    : Math.max(dx, 0)
            );
        },
        listenerOptions
    );
    const onTouchEnd = (ev) => {
        const fired = ev.type === "touchend" && offset >= SWIPE_THRESHOLD;
        if (fired) {
            action();
        }
        if (offset) {
            ref().classList.add("o-mail-swipeReleasing");
            ref().classList.toggle("o-mail-swipeFired", fired);
            setOffset(0);
        }
        start = undefined;
    };
    useListener(ref, "touchend", onTouchEnd, listenerOptions);
    useListener(ref, "touchcancel", onTouchEnd, listenerOptions);
}

/**
 * Hook that gathers the signal refs of many children, each child saving its own
 * ref under an id of its choice.
 * @see useForwardRefsToParent
 */
export function useChildRefs() {
    /** @type {Map<any, import("@odoo/owl").Signal<Element>>} */
    const map = new Map();
    return proxy(map);
}

export class UseForwardRefsToParent {
    /**
     * @param {string} propName
     * @param {(any) => any} getRefIdFn
     * @param {import("@odoo/owl").Signal<Element>} ref
     */
    constructor(propName, getRefIdFn, ref) {
        const compProps = useProps();
        this.ref = ref;
        // Note: The `useChildRefs()` Map is shared with all children, using mounted/patched/willUnmount to ensure proper on/off life cycle hook calls for given child.
        // If we use setup/willDestroy we can have 2 fiber nodes of same child component with one finalizing with willDestroy from cancelling duplicated fiber node.
        let registered;
        const unregister = () => {
            registered?.map.delete(registered.key);
            registered = undefined;
        };
        const register = () => {
            const current = { map: compProps[propName], key: getRefIdFn(compProps) };
            if (shallowEqual(current, registered)) {
                return;
            }
            unregister();
            if (current.map) {
                this.registerRef(current.map, current.key);
                registered = current;
            }
        };
        onMounted(register);
        onPatched(register);
        onWillUnmount(unregister);
    }

    registerRef(map, key) {
        map.set(key, this.ref);
    }
}

/**
 * Hook that saves the `ref` of a child in the `useChildRefs()` map of its parent,
 * under an id of the child's choice.
 *
 * @param {string} propName name of prop that contains a `useChildRefs()` object
 * @param {(Props) => any} getRefIdFn function whose evaluation returns the key in `useChildRefs()` object to save the `ref`, with props passed as param.
 * @param {import("@odoo/owl").Signal<Element>} ref the `ref` that is saved in `useChildRefs()` at key from `getRefIdFn` function evaluation
 */
export function useForwardRefsToParent(propName, getRefIdFn, ref) {
    new UseForwardRefsToParent(propName, getRefIdFn, ref);
}

const PROP_COMPUTED_SYM = Symbol("propComputed");
const PROP_STATIC_SYM = Symbol("propStatic");

/**
 * Plain-value prop of a `usePropsPlus({...})` shape, read as a read-only signal that always exists,
 * even when the prop is optional. A prop change still renders the parent: prefer a signal prop.
 *
 * @template S
 * @param {S} shape shape of the plain value (e.g. `t.number()`)
 * @returns {import("@odoo/owl").Type<import("@odoo/owl").ReactiveValue<import("@odoo/owl").StripBrands<S>>>}
 */
export function propComputed(shape) {
    return /** @type {any} */ ({ [PROP_COMPUTED_SYM]: true, shape });
}

/**
 * Static prop of a `usePropsPlus({...})` shape, read with `useProps.static`: the parent must pass
 * the same value on every render (checked in dev mode), e.g. a signal whose inner value may change.
 *
 * @template S
 * @param {S} shape shape of the prop (e.g. `t.signal(t.number())`)
 * @returns {S}
 */
export function propStatic(shape) {
    return /** @type {S} */ ({ [PROP_STATIC_SYM]: true, shape });
}

/** @type {import("@odoo/owl").PropsFunction} */
export const usePropsPlus = (shape) => {
    const usePropsShape = {};
    const computedShape = {};
    const staticShape = {};
    for (const [key, shapeItem] of Object.entries(shape)) {
        if (shapeItem?.[PROP_COMPUTED_SYM]) {
            computedShape[key] = shapeItem.shape;
        } else if (shapeItem?.[PROP_STATIC_SYM]) {
            staticShape[key] = shapeItem.shape;
        } else {
            usePropsShape[key] = shapeItem;
        }
    }
    const result = useProps(usePropsShape);
    if (Object.keys(computedShape).length) {
        // separate call: the computed keys are not getters of `result`, so they can be assigned on it
        const computedProps = useProps(computedShape);
        for (const key of Object.keys(computedShape)) {
            result[key] = computed(() => computedProps[key]);
        }
    }
    for (const [key, shapeItem] of Object.entries(staticShape)) {
        result[key] = useProps.static(key, shapeItem);
    }
    return result;
};

/**
 * Copies the getters of the props, which `Object.assign` would read once.
 *
 * @param {Object} props
 * @param {Object} otherProps
 */
export function mergeProps(props, otherProps) {
    Object.defineProperties(props, Object.getOwnPropertyDescriptors(otherProps));
}

/**
 * This hook makes it easier to enable right-click to open a dropdown at position of cursor
 *
 * @param {import("@odoo/owl").Signal<Element>} rootRef - The root ref of the element that has right-click.
 *   This rootRef defines the node where the right-click should work.
 * @param {Object} param1
 * @param {() => Object} [param1.extraMenuProps={}] - Optional object of extra props provided to the context menu component.
 * @param {() => void} [param1.onClose] - Optional function invoked when the dropdown closes.
 * @param {() => void} [param1.onContextMenu] when set, provides a custom handler when right-clicking.
 * @param {() => boolean} [param1.predicate] - Optional guard to decide whether right-click should
 *   proceed at all, whether that opens the menu or calls `onContextMenu`.
 */
export function useRightClickMenu(
    rootRef,
    {
        extraMenuProps = () => ({}),
        onClose: onCloseParam,
        onContextMenu,
        predicate = () => true,
    } = {}
) {
    /**
     * @type {boolean} Whether the right-click dropdown is being closed.
     * Useful to detect when close comes from another right-click on the same element,
     * in order to show the browser right-click instead.
     */
    let isOngoingClose = false;
    const anchor = signal.ref();
    const dropdownState = useDropdownState({
        onClose: async () => {
            if (isOngoingClose) {
                return; // onClose can be called more than once. Limiting to a single onClose to prevent race-condition in tests.
            }
            onCloseParam?.();
            pendingPosition = undefined;
            isOngoingClose = true;
            await new Promise((resolve) => setTimeout(() => requestAnimationFrame(resolve)));
            isOngoingClose = false;
            delete rootRef()?.dataset.rightClicking;
        },
    });
    const shouldRender = signal(false);
    let pendingPosition;
    const openAt = (el, { left, top }) => {
        Object.assign(el.style, { left, top });
        dropdownState.open();
    };
    useOnChange(
        () => [anchor()],
        (el) => {
            if (el && pendingPosition) {
                const position = pendingPosition;
                pendingPosition = undefined;
                openAt(el, position);
            }
        }
    );
    const res = {
        get shouldRender() {
            return shouldRender();
        },
        get menuProps() {
            return {
                anchorRef: anchor,
                dropdownState,
                ...extraMenuProps(),
            };
        },
        /**
         * @param {Event} ev
         * @returns {Boolean} whether the open of right-click menu happens or not.
         */
        open(ev) {
            if (
                !rootRef() ||
                dropdownState.isOpen ||
                isOngoingClose ||
                !document.getSelection()?.isCollapsed // some text selected
            ) {
                return false;
            }
            rootRef().dataset.rightClicking = true;
            const position = { left: ev.clientX + "px", top: ev.clientY + "px" };
            if (anchor()) {
                openAt(anchor(), position);
            } else {
                pendingPosition = position;
                shouldRender.set(true);
            }
            ev.preventDefault();
            return true;
        },
    };
    useListener(rootRef, "contextmenu", (ev) => {
        if (!predicate()) {
            return;
        }
        if (onContextMenu) {
            onContextMenu(ev);
        } else {
            res.open(ev);
        }
    });
    return res;
}

/**
 * Hook to add a click away feature on a custom Dialog.
 *
 * @param {import("@odoo/owl").Signal<HTMLElement>} modalRef the signal passed to Dialog.props.modalRef.
 * @param {() => void} closeFn a function that triggers the close of the dialog.
 */
export function useDialogCloseOnClickAway(modalRef, closeFn) {
    const env = useEnv();
    useListener(
        window,
        "mousedown",
        (ev) => {
            if (!env.dialogData.isActive) {
                return;
            }
            const modalContent = modalRef()?.querySelector(".modal-content");
            if (!modalContent) {
                return;
            }
            const target = ev.composedPath()[0];
            if (
                target &&
                !modalContent.contains(target) &&
                (!env[OVERLAY_SYMBOL]?.contains(target) || modalRef() === target)
            ) {
                closeFn();
            }
        },
        true
    );
}

/** Areas of useEscapeFocus, the last one interacted with on top. */
const escapeFocusAreas = [];

/**
 * Calls `onEscape` when ESC is pressed and no element handler stopped the event, if this area is the
 * last one interacted with (the innermost one wins).
 *
 * @param {() => HTMLElement} rootRef
 * @param {() => void} [onEscape] none to only claim interactions
 */
export function useEscapeFocus(rootRef, onEscape) {
    const area = {};
    const removeArea = () => {
        const index = escapeFocusAreas.indexOf(area);
        if (index !== -1) {
            escapeFocusAreas.splice(index, 1);
        }
    };
    const onInteraction = () => {
        removeArea();
        escapeFocusAreas.push(area);
    };
    useListener(rootRef, "focusin", onInteraction, { capture: true });
    useListener(rootRef, "pointerdown", onInteraction, { capture: true });
    useListener(
        () => rootRef()?.ownerDocument,
        "keydown",
        (ev) => {
            if (getActiveHotkey(ev) === "escape" && escapeFocusAreas.at(-1) === area) {
                onEscape?.();
            }
        }
    );
    onWillDestroy(removeArea);
}

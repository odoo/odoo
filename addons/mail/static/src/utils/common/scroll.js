import { onMounted, onPatched, onWillPatch, onWillUnmount, signal, useOnChange } from "@odoo/owl";
import { clamp } from "@web/core/utils/numbers";
import { closestScrollableY } from "@web/core/utils/scrolling";

/**
 * Stored scroll position: the end of the list (reached smoothly with
 * `"bottom-smooth"`), pixels from its start, or the item with `key` at
 * `offset` pixels from the top of the view.
 *
 * @typedef {number|"bottom"|"bottom-smooth"|{ key: any, offset: number }|undefined} ScrollPosition
 */

/**
 * Overrides any other scroll: centers the item with `key`, or goes to the end.
 *
 * @typedef {{ key: any }|{ end: true }} ScrollTarget
 */

/**
 * @param {ScrollPosition} position
 */
function isEndPosition(position) {
    return typeof position === "string" && position.includes("bottom");
}

/**
 * Delay in ms without scroll after which a scroll is considered ended when no
 * "scrollend" event is dispatched.
 */
export const SCROLL_IDLE_DELAY = 250;

/** Idle delays in a row after which a scroll is considered ended even if not done. */
const MAX_SCROLL_IDLE_DELAYS = 4;

/** Events by which the user scrolls, or stops a scroll. */
const USER_SCROLL_EVENTS = ["wheel", "touchstart", "pointerdown", "keydown"];

/**
 * @param {HTMLElement} el the element with the scrollbar.
 * @param {Object} [options]
 * @param {() => boolean} [options.isDone] whether the awaited scroll is done:
 *  until then, the end of another scroll is ignored and idle waits longer.
 * @returns {Promise<void>} resolved once the ongoing scroll of `el` ends.
 */
export function waitForScrollEnd(el, { isDone = () => true } = {}) {
    const { promise, resolve } = Promise.withResolvers();
    if ("onscrollend" in window) {
        // also wait for the ancestors of `el`, which can scroll instead of it
        /** @type {Set<EventTarget>} */
        const scrolling = new Set();
        const isRelevant = (target) => target.contains?.(el);
        /** Whether the last scroll ended before done, until scrolling again. */
        let interrupted = false;
        // Some scrolls never emit "scrollend" (no move, element removed, cut
        // short): also resolve once idle, later while awaiting delayed frames.
        let timeout;
        let idleCount = 0;
        const onIdle = () => {
            if (
                !el.isConnected ||
                interrupted ||
                (!scrolling.size && isDone()) ||
                ++idleCount >= MAX_SCROLL_IDLE_DELAYS
            ) {
                resolve();
            } else {
                timeout = window.setTimeout(onIdle, SCROLL_IDLE_DELAY);
            }
        };
        const onScroll = (ev) => {
            if (ev) {
                if (!isRelevant(ev.target)) {
                    return;
                }
                scrolling.add(ev.target);
                interrupted = false;
                idleCount = 0;
            }
            window.clearTimeout(timeout);
            timeout = window.setTimeout(onIdle, SCROLL_IDLE_DELAY);
        };
        const onScrollEnd = (ev) => {
            // ignore scrolls that started before waiting
            if (!scrolling.delete(ev.target) || scrolling.size) {
                return;
            }
            if (isDone()) {
                resolve();
            } else {
                interrupted = true;
            }
        };
        onScroll();
        document.addEventListener("scroll", onScroll, { capture: true });
        document.addEventListener("scrollend", onScrollEnd, { capture: true });
        promise.then(() => {
            window.clearTimeout(timeout);
            document.removeEventListener("scroll", onScroll, { capture: true });
            document.removeEventListener("scrollend", onScrollEnd, { capture: true });
        });
    } else {
        // To remove when safari will support the "scrollend" event. A smooth
        // scroll can last longer than the delay: resolve once the position
        // stops changing.
        let lastScrollTop = el.scrollTop;
        const onIdle = () => {
            if (!el.isConnected || el.scrollTop === lastScrollTop) {
                resolve();
                return;
            }
            lastScrollTop = el.scrollTop;
            window.setTimeout(onIdle, SCROLL_IDLE_DELAY);
        };
        window.setTimeout(onIdle, SCROLL_IDLE_DELAY);
    }
    return promise;
}

/**
 * Whether centering `el` in its scrollable ancestor needs a scroll. The check
 * allows 2 pixels, screen or CSS, as Chrome leaves up to 1.33 CSS pixel between
 * that position and its own at a zoom below 100%.
 *
 * @param {HTMLElement} el
 */
function needsScrollToCenter(el) {
    const scrollable = closestScrollableY(el.parentElement);
    if (!scrollable) {
        return false;
    }
    const { height, top } = el.getBoundingClientRect();
    const center =
        scrollable.getBoundingClientRect().top + scrollable.clientTop + scrollable.clientHeight / 2;
    const target = clamp(
        scrollable.scrollTop + top + height / 2 - center,
        0,
        scrollable.scrollHeight - scrollable.clientHeight
    );
    return Math.abs(target - scrollable.scrollTop) >= Math.max(2, 2 / window.devicePixelRatio);
}

/**
 * Item to smoothly scroll to: `fromEnd` tells whether to jump to the end of the
 * list before scrolling to the item.
 *
 * @typedef {{ key: any, fromEnd?: boolean }} RevealedItem
 */

/**
 * @typedef {Object} ScrollManagerParams
 * @property {import("@odoo/owl").ReactiveValue<HTMLElement>} ref the element
 *  with the scrollbar.
 * @property {() => boolean} [reversed] whether the end of the list is displayed
 *  at the top.
 * @property {() => boolean} ready whether the items are displayed. The scroll
 *  is only applied when ready.
 * @property {() => { start: number, end: number }} bounds keys of the first
 *  and last items, increasing from start to end (e.g. record ids). Used to
 *  detect items added at either end of the list. The items must be rendered
 *  by the template of the owner component: the scroll is only applied after
 *  a mount or a patch of the owner with the current bounds.
 * @property {() => boolean} [hasMoreAfterEnd] whether more items can be loaded
 *  after the last one, in which case the list is never considered at its end.
 * @property {() => ScrollPosition} getPosition
 * @property {(position: ScrollPosition) => void} setPosition
 * @property {(key: any) => HTMLElement|undefined} getItemEl element of the item
 *  with the given key, if rendered.
 * @property {() => any} [getVisibleItemKey] key of an item in view, to store
 *  the position relative to it: for lists that do not render all their items,
 *  whose height changes when they render again.
 * @property {(key: any) => boolean} [requestRender] for lists that do not
 *  render all their items: false when no item has the key.
 * @property {(itemEl: HTMLElement) => HTMLElement} [getItemScrollTarget] element
 *  to scroll into view to reveal the given item element.
 * @property {(end: number) => any} [getFirstItemAfter] key of the item to
 *  scroll to, rather than scrolling to the end, when items are added after
 *  `end` while at the end of the list.
 * @property {() => ScrollTarget|undefined} [getTarget]
 * @property {(target: ScrollTarget) => void} [onTargetReached]
 * @property {() => RevealedItem|undefined} [getRevealedItem] item to smoothly
 *  scroll to, as soon as it is rendered and the scroll is applied. Restoring
 *  the stored position is paused while there is one, and until the scroll to
 *  it ends.
 * @property {() => void} onNotReady called when the scroll cannot be applied
 *  because the items are not displayed. The owner is expected to reset its
 *  state, including this scroll with `reset()`.
 * @property {() => void} [onFirstApply] called when the scroll is applied for
 *  the first time since the last reset.
 * @property {() => void} [onScroll] called when the scrollable element scrolls.
 * @property {() => void} [onSmoothScrollEnd] called once a smooth scroll ends,
 *  also when the user cut it short or the scroll was reset meanwhile.
 */

/**
 * Manages the scroll of a list whose items can be added at both ends: keeps
 * the items on screen in place when items are added, sticks to the end and
 * restores the stored position, unless a target or a revealed item prevails.
 */
export class ScrollManager {
    /** Last value set, not set again so as not to override an outside scroll. */
    lastSetValue = undefined;
    /** @type {ScrollPosition} Not applied again, as the item heights can change after the save. */
    savedPosition = undefined;
    /** Whether the items were displayed once, before which there is no snapshot. */
    initialized = false;
    /** Scroll before the patch, to keep the items on screen in place. */
    snapshot = undefined;
    /**
     * Bounds at the last apply, to detect added items.
     *
     * @type {{ start: number, end: number }|undefined}
     */
    bounds = undefined;
    /**
     * Bounds at the last render.
     *
     * @type {{ start: number, end: number }|undefined}
     */
    renderedBounds = undefined;
    /** `hasMoreAfterEnd` at the last apply. */
    hadMoreAfterEnd = false;
    /** @type {Promise|undefined} */
    smoothScrollingPromise;
    /** @type {Promise|undefined} */
    revealPromise;
    /** @type {PromiseWithResolvers<void>} */
    nextApply = Promise.withResolvers();

    /**
     * @param {ScrollManagerParams} params
     */
    constructor(params) {
        this.params = params;
        this.ref = params.ref;
        this.revealRequest = signal(null);
        /** Key of the item that `apply` waits for to be rendered, if any. */
        this.pendingItemKey = signal(null);
        this.apply = this.apply.bind(this);
        this.onScroll = this.onScroll.bind(this);
        useOnChange(
            () => {
                const item = this.params.getRevealedItem?.();
                return [item?.key, item?.fromEnd ?? false];
            },
            (key, fromEnd) => {
                // when cleared, the item may not be rendered yet: don't reveal
                // it later, but let an ongoing scroll to it end
                this.revealRequest.set(key === undefined ? null : { key, fromEnd });
                if (key !== undefined) {
                    this.params.requestRender?.(key);
                }
            }
        );
        useOnChange(
            () => [this.params.getTarget?.()?.key],
            (key) => key !== undefined && this.params.requestRender?.(key)
        );
        useOnChange(
            () => {
                const request = this.revealRequest();
                return [request, request && this.params.getItemEl(request.key)];
            },
            (request, itemEl) => {
                if (request && itemEl) {
                    this.apply();
                }
            }
        );
        useOnChange(
            () => {
                const key = this.pendingItemKey();
                return [key !== null && this.params.getItemEl(key)];
            },
            (itemEl) => {
                if (itemEl) {
                    this.apply();
                }
            }
        );
        onWillPatch(() => {
            if (!this.initialized) {
                return;
            }
            this.snapshot = {
                scrollHeight: this.ref().scrollHeight,
                scrollTop: this.ref().scrollTop,
            };
        });
        const saveRenderedBounds = () => (this.renderedBounds = this.params.bounds());
        onMounted(saveRenderedBounds);
        onPatched(saveRenderedBounds);
        onMounted(this.apply);
        onPatched(this.apply);
        /** Size when observed or last changed: only a change applies the scroll. */
        let size;
        const getSize = (el) => ({ width: el.clientWidth, height: el.clientHeight });
        const observer = new ResizeObserver(([entry]) => {
            const { width, height } = getSize(entry.target);
            if (size.width !== width || size.height !== height) {
                size = { width, height };
                this.apply();
            }
        });
        // listened after `apply` of the patch rendering the ready items, not on
        // `ready` changes: a reset toggles it, and its scroll must not be saved
        let listenedEl;
        const stopListening = () => {
            if (listenedEl) {
                observer.unobserve(listenedEl);
                listenedEl.removeEventListener("scroll", this.onScroll);
                listenedEl = undefined;
            }
        };
        const listen = () => {
            const el = this.params.ready() ? this.ref() : undefined;
            if (el === listenedEl) {
                return;
            }
            stopListening();
            if (el) {
                el.addEventListener("scroll", this.onScroll);
                observer.observe(el);
                size = getSize(el);
                listenedEl = el;
            }
        };
        onMounted(listen);
        onPatched(listen);
        onWillUnmount(() => {
            stopListening();
            // the reveal saves the position once it ends, too late once unmounted
            if (this.revealPromise) {
                this.cancelReveal();
                this.save();
            } else if (typeof this.params.getPosition() === "number" && this.params.ready()) {
                // saved while the visible item was not rendered yet (e.g. after a long jump)
                this.save();
            }
        });
    }

    isReversed() {
        return this.params.reversed?.() ?? false;
    }

    isAtEnd() {
        if (this.hadMoreAfterEnd) {
            return false;
        }
        const el = this.ref();
        return this.isReversed()
            ? el.scrollTop < 30
            : el.scrollHeight - el.scrollTop - el.clientHeight < 30;
    }

    /** Also true when a scroll is about to run (e.g. once its item is rendered). */
    isScrollingProgrammatically() {
        const { start, end } = this.params.bounds();
        const isApplyPending =
            Boolean(this.bounds) && (start !== this.bounds.start || end !== this.bounds.end);
        return Boolean(
            this.pendingItemKey() !== null ||
                this.revealRequest() ||
                this.revealPromise ||
                isApplyPending
        );
    }

    /**
     * Scroll top value of the end of the list.
     */
    getEndScrollTop() {
        return this.isReversed() ? 0 : this.ref().scrollHeight - this.ref().clientHeight;
    }

    apply() {
        if (!this.params.ready()) {
            this.params.onNotReady();
            return;
        }
        const bounds = this.params.bounds();
        if (
            bounds.start !== this.renderedBounds?.start ||
            bounds.end !== this.renderedBounds?.end
        ) {
            // the new items are not rendered yet: the patch that renders them applies the scroll
            return;
        }
        if (!this.applyContextually()) {
            return;
        }
        this.pendingItemKey.set(null);
        this.snapshot = undefined;
        this.bounds = this.params.bounds();
        this.hadMoreAfterEnd = this.params.hasMoreAfterEnd?.() ?? false;
        this.nextApply.resolve();
        this.nextApply = Promise.withResolvers();
        if (!this.initialized) {
            this.initialized = true;
            this.params.onFirstApply?.();
        }
        // After the scroll is applied, so that it doesn't override the reveal.
        const request = this.revealRequest();
        const itemEl = request && this.params.getItemEl(request.key);
        if (itemEl) {
            this.revealItem(itemEl, request);
        }
    }

    /**
     * @returns {Boolean} true when the scroll is applied, false when the items
     *  to scroll to are not rendered yet.
     */
    applyContextually() {
        const target = this.params.getTarget?.();
        if (target) {
            return this.applyTarget(target);
        }
        const el = this.ref();
        const bounds = this.params.bounds();
        const position = this.params.getPosition();
        const addedBefore = bounds.start < this.bounds?.start;
        const addedAfter = bounds.end > this.bounds?.end;
        const addedAtTop = this.isReversed() ? addedAfter : addedBefore;
        const addedAtBottom = this.isReversed()
            ? addedBefore
            : addedAfter && (this.hadMoreAfterEnd || !isEndPosition(position));
        // keeping the items in place would stop the ongoing smooth scroll
        const snapshot = !this.smoothScrollingPromise && this.snapshot;
        if (snapshot && addedAtTop) {
            this.set(snapshot.scrollTop + el.scrollHeight - snapshot.scrollHeight);
        } else if (snapshot && addedAtBottom) {
            this.set(snapshot.scrollTop);
        } else if (!this.params.getRevealedItem?.() && position !== undefined) {
            let value;
            if (isEndPosition(position)) {
                const key = addedAfter
                    ? this.params.getFirstItemAfter?.(this.bounds.end)
                    : undefined;
                if (key !== undefined) {
                    const itemEl = this.params.getItemEl(key);
                    if (!itemEl) {
                        this.pendingItemKey.set(key);
                        this.params.requestRender?.(key);
                        return false;
                    }
                    this.getItemScrollTarget(itemEl).scrollIntoView({
                        behavior: "instant",
                        block: this.isReversed() ? "end" : "start",
                    });
                    this.save();
                    return true;
                }
                value = this.getEndScrollTop();
            } else if (position === this.savedPosition && this.lastSetValue !== undefined) {
                return true;
            } else if (typeof position === "object") {
                const itemEl = this.params.getItemEl(position.key);
                if (!itemEl && this.params.requestRender?.(position.key)) {
                    this.pendingItemKey.set(position.key);
                    return false;
                }
                value = itemEl
                    ? el.scrollTop + this.getOffset(itemEl) - position.offset
                    : this.getEndScrollTop();
            } else {
                value = this.isReversed() ? el.scrollHeight - position - el.clientHeight : position;
            }
            if (
                (this.lastSetValue === undefined || Math.abs(this.lastSetValue - value) > 1) &&
                !this.smoothScrollingPromise &&
                !this.revealPromise
            ) {
                this.set(value, {
                    smooth: typeof position === "string" && position.includes("smooth"),
                });
            }
        }
        return true;
    }

    /**
     * @param {ScrollTarget} target
     * @returns {Boolean} true when the scroll is applied, false when the item
     *  to scroll to is not rendered yet.
     */
    applyTarget(target) {
        if (target.end) {
            this.set(this.getEndScrollTop());
        } else {
            const itemEl = this.params.getItemEl(target.key);
            if (!itemEl) {
                this.pendingItemKey.set(target.key);
                this.params.requestRender?.(target.key);
                return false;
            }
            this.set(itemEl.offsetTop - this.ref().offsetHeight / 2 + itemEl.offsetHeight / 2);
        }
        this.params.onTargetReached?.(target);
        return true;
    }

    /**
     * @param {HTMLElement} itemEl
     */
    getItemScrollTarget(itemEl) {
        return this.params.getItemScrollTarget?.(itemEl) ?? itemEl;
    }

    onScroll() {
        this.params.onScroll?.();
        if (
            !this.revealPromise &&
            !this.smoothScrollingPromise &&
            this.params.getPosition() !== "bottom-smooth"
        ) {
            // not during a reveal or smooth scroll, which restoring would stop,
            // nor over a pending smooth scroll request
            this.save();
        }
    }

    /**
     * Stops tracking the ongoing reveal, if any: the stored position no longer
     * waits for it, and is not overridden once its scroll ends.
     */
    cancelReveal() {
        this.revealPromise = undefined;
    }

    reset() {
        this.cancelReveal();
        this.smoothScrollingPromise = undefined;
        this.pendingItemKey.set(null);
        this.lastSetValue = undefined;
        this.snapshot = undefined;
        this.bounds = undefined;
        this.initialized = false;
        this.hadMoreAfterEnd = false;
    }

    /**
     * Smoothly scrolls to center the item. The reveal lasts as long as the
     * scroll moves the item, as its end can be detected too early when its
     * frames stall. A scroll that stops short of the item (e.g. the list grew
     * meanwhile) is started again once, and again each time a resize moves
     * the item, unless the user scrolled meanwhile.
     *
     * @param {HTMLElement} itemEl
     * @param {{ key: any, fromEnd: boolean }} request
     */
    async revealItem(itemEl, { key, fromEnd }) {
        this.revealRequest.set(null);
        const { promise, resolve } = Promise.withResolvers();
        this.revealPromise = promise;
        promise.then((revealed) => {
            if (this.revealPromise === promise) {
                this.revealPromise = undefined;
                if (revealed && this.ref()) {
                    this.save();
                }
            }
        });
        const el = this.ref();
        const { top, height } = this.getItemScrollTarget(itemEl).getBoundingClientRect();
        const distance =
            top + height / 2 - el.getBoundingClientRect().top - el.clientTop - el.clientHeight / 2;
        if (fromEnd || Math.abs(distance) > el.clientHeight) {
            const side = fromEnd ? (this.isReversed() ? 1 : -1) : Math.sign(distance);
            this.set(el.scrollTop + distance - side * el.clientHeight);
            // Let the jump complete, so that its "scrollend" event is not
            // mistaken for the end of the reveal.
            await new Promise((resolve) => window.requestAnimationFrame(resolve));
            // may have been re-rendered or withdrawn (e.g. jump to the end)
            itemEl =
                this.ref() &&
                this.params.getRevealedItem?.()?.key === key &&
                this.params.getItemEl(key);
            if (!itemEl) {
                // list closed, item removed or reveal withdrawn: keep the
                // stored position, which may have been set in the meantime
                resolve(false);
                return;
            }
        }
        // the stored position is outdated by the reveal
        this.params.setPosition(undefined);
        const scrollTargetEl = this.getItemScrollTarget(itemEl);
        let scrolledByUser = false;
        const onUserScroll = () => (scrolledByUser = true);
        for (const type of USER_SCROLL_EVENTS) {
            el.addEventListener(type, onUserScroll, { passive: true });
        }
        const getOffset = () => scrollTargetEl.getBoundingClientRect().top + el.scrollTop;
        let offset = getOffset();
        const resizeObserver = new ResizeObserver(() => {
            if (Math.abs(getOffset() - offset) >= 1 && !scrolledByUser) {
                offset = getOffset();
                scrollTargetEl.scrollIntoView({ behavior: "smooth", block: "center" });
            }
        });
        for (const child of el.children) {
            resizeObserver.observe(child);
        }
        promise.then(() => {
            resizeObserver.disconnect();
            for (const type of USER_SCROLL_EVENTS) {
                el.removeEventListener(type, onUserScroll);
            }
        });
        /**
         * @param {boolean} restarted whether the scroll was started again
         *  after it stopped short of the item.
         */
        const waitForReveal = (restarted) => {
            const { top } = scrollTargetEl.getBoundingClientRect();
            const hasMoved = () => scrollTargetEl.getBoundingClientRect().top !== top;
            // the "scrollend" of an earlier instant scroll can come after the
            // reveal started, but before the item moved
            waitForScrollEnd(el, { isDone: hasMoved }).then(() => {
                if (
                    this.revealPromise !== promise ||
                    !scrollTargetEl.isConnected ||
                    scrolledByUser ||
                    !needsScrollToCenter(scrollTargetEl)
                ) {
                    resolve(true);
                } else if (hasMoved()) {
                    waitForReveal(false);
                } else if (!restarted) {
                    waitForReveal(true);
                    scrollTargetEl.scrollIntoView({ behavior: "smooth", block: "center" });
                } else {
                    resolve(true);
                }
            });
        };
        if (needsScrollToCenter(scrollTargetEl)) {
            waitForReveal(false);
        } else {
            // no scroll, hence no "scrollend"
            resolve(true);
        }
        scrollTargetEl.scrollIntoView({ behavior: "smooth", block: "center" });
    }

    /**
     * Current position in pixels from the start of the list.
     */
    getPixelPosition() {
        const el = this.ref();
        return this.isReversed() ? el.scrollHeight - el.scrollTop - el.clientHeight : el.scrollTop;
    }

    /** @param {HTMLElement} itemEl */
    getOffset(itemEl) {
        return itemEl.getBoundingClientRect().top - this.ref().getBoundingClientRect().top;
    }

    save() {
        const key = this.params.getVisibleItemKey?.();
        const itemEl = key !== undefined && this.params.getItemEl(key);
        this.savedPosition = this.isAtEnd()
            ? "bottom"
            : itemEl
            ? { key, offset: this.getOffset(itemEl) }
            : this.getPixelPosition();
        this.params.setPosition(this.savedPosition);
    }

    /** Keeps the items on screen in place through the next change, even at the end. */
    keepPosition() {
        this.params.setPosition(this.getPixelPosition());
        this.lastSetValue = undefined;
    }

    set(value, { smooth = false } = {}) {
        if (smooth) {
            this.smoothScroll(value);
            return;
        }
        this.ref().scrollTo({ top: value });
        this.lastSetValue = value;
        this.save();
    }

    /**
     * Smoothly scrolls to the given value. The stored position is kept during
     * the scroll and applied again once it ends, so that the scroll lands on
     * it even when cut short (e.g. the list grew meanwhile, or its frames were
     * delayed, or stalled), unless the user scrolled in the meantime, or a
     * scroll moved away from the value.
     *
     * @param {number} value
     */
    smoothScroll(value) {
        const el = this.ref();
        const isAtValue = () =>
            Math.abs(el.scrollTop - Math.min(value, el.scrollHeight - el.clientHeight)) <= 1;
        if (isAtValue()) {
            // already there: no scroll event would end the scroll
            if (this.params.getPosition() === "bottom-smooth") {
                this.params.setPosition("bottom");
            }
            this.lastSetValue = value;
            this.params.onSmoothScrollEnd?.();
            return;
        }
        let scrolledByUser = false;
        const onUserScroll = () => (scrolledByUser = true);
        for (const type of USER_SCROLL_EVENTS) {
            el.addEventListener(type, onUserScroll, { passive: true });
        }
        let previousScrollTop = el.scrollTop;
        const onScroll = () => {
            scrolledByUser ||= Math.abs(value - el.scrollTop) > Math.abs(value - previousScrollTop);
            previousScrollTop = el.scrollTop;
        };
        el.addEventListener("scroll", onScroll, { passive: true });
        const promise = waitForScrollEnd(el, { isDone: isAtValue });
        this.smoothScrollingPromise = promise;
        promise.then(() => {
            for (const type of USER_SCROLL_EVENTS) {
                el.removeEventListener(type, onUserScroll);
            }
            el.removeEventListener("scroll", onScroll);
            if (this.smoothScrollingPromise === promise) {
                this.smoothScrollingPromise = undefined;
                if (this.ref() && this.params.ready()) {
                    if (scrolledByUser) {
                        this.save();
                    } else {
                        if (this.params.getPosition() === "bottom-smooth") {
                            this.params.setPosition("bottom");
                        }
                        this.lastSetValue = undefined;
                        this.apply();
                    }
                }
            }
            // also after a reset, as the scroll is over all the same
            this.params.onSmoothScrollEnd?.();
        });
        el.scrollTo({ behavior: "smooth", top: value });
        this.lastSetValue = value;
    }

    /**
     * @returns {Promise} resolved once the ongoing reveal and smooth scroll, if
     *  any, are done.
     */
    waitForIdle() {
        return Promise.all([this.revealPromise, this.smoothScrollingPromise]);
    }

    /**
     * Whether the last apply was made on the current items, i.e. they are rendered in place.
     *
     * @returns {boolean}
     */
    isApplied() {
        const bounds = this.params.bounds();
        return bounds.start === this.bounds?.start && bounds.end === this.bounds?.end;
    }

    /**
     * @returns {Promise<void>} resolved at the next apply.
     */
    waitForApply() {
        return this.nextApply.promise;
    }
}

/**
 * @param {ScrollManagerParams} params
 * @returns {ScrollManager}
 */
export function useScrollManager(params) {
    return new ScrollManager(params);
}

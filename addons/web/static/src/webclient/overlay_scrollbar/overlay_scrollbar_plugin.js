import { onWillDestroy, Plugin, useListener } from "@odoo/owl";
import { isMacOS } from "@web/core/browser/feature_detection";
import { services } from "@web/core/services";
import { clamp } from "@web/core/utils/numbers";

const THUMB_INSET = 4;
const MIN_THUMB_SIZE = 24;
const HIDE_DELAY = 1000;
const FADE_DURATION = 200;
const WHEEL_LINE_HEIGHT = 16;
const COVER_STEP = 16;
const COVER_CHECK_INTERVAL = 100;
const PAGE_RATIO = 0.875;
const PAGE_REPEAT_DELAY = 250;
const PAGE_REPEAT_INTERVAL = 50;
const SCROLL_TIMELINES = "ScrollTimeline" in window;
const CUSTOM_PROPERTIES = [
    "--o-scrollbar-size",
    "--o-scrollbar-thumb-width",
    "--o-scrollbar-thumb-width-active",
    "--o-scrollbar-thumb-color",
    "--o-scrollbar-thumb-color-active",
    "--o-scrollbar-track-color-active",
];
const FIXED_CONTAINER_PROPERTIES = [
    "transform",
    "translate",
    "rotate",
    "scale",
    "perspective",
    "filter",
    "backdropFilter",
];

const BAR_PRESS_EVENTS = [
    "pointerdown",
    "pointerup",
    "mousedown",
    "mouseup",
    "click",
    "dblclick",
    "contextmenu",
];
const FORWARDED_PRESS_EVENTS = ["pointerdown", "pointerup", "mousedown", "mouseup"];
const PAINTING_ELEMENTS = [
    HTMLImageElement,
    HTMLVideoElement,
    HTMLCanvasElement,
    HTMLIFrameElement,
    HTMLEmbedElement,
    HTMLObjectElement,
    SVGGraphicsElement,
];

const AXES = {
    x: {
        overflow: "overflowX",
        scroll: "scrollLeft",
        scrollSize: "scrollWidth",
        clientSize: "clientWidth",
        pointer: "clientX",
        start: "left",
        end: "right",
        size: "width",
        translate: "translateX",
    },
    y: {
        overflow: "overflowY",
        scroll: "scrollTop",
        scrollSize: "scrollHeight",
        clientSize: "clientHeight",
        pointer: "clientY",
        start: "top",
        end: "bottom",
        size: "height",
        translate: "translateY",
    },
};

function getScrollableAxes(el, style) {
    const axes = {};
    for (const [axis, { overflow, scrollSize, clientSize }] of Object.entries(AXES)) {
        axes[axis] =
            ["auto", "scroll"].includes(style[overflow]) && el[scrollSize] > el[clientSize];
    }
    return axes;
}

/** Where the thumb is along its track: from 0 at the left or top, to 1 at the right or bottom. */
function getThumbRatio(el, axis, direction) {
    const { scroll, scrollSize, clientSize } = AXES[axis];
    const maxScroll = el[scrollSize] - el[clientSize];
    // In RTL, scrollLeft goes from -maxScroll (end) to 0 (start).
    const scrolled = axis === "x" && direction === "rtl" ? maxScroll + el[scroll] : el[scroll];
    return clamp(scrolled / maxScroll, 0, 1);
}

function isOverlayScrollable(el) {
    if (el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight) {
        return false;
    }
    const style = getComputedStyle(el);
    const { x, y } = getScrollableAxes(el, style);
    return (x || y) && style.getPropertyValue("--o-scrollbar").trim() === "overlay";
}

function getPaddingBox(el) {
    const rect = el.getBoundingClientRect();
    const left = rect.left + el.clientLeft;
    const top = rect.top + el.clientTop;
    return { left, top, right: left + el.clientWidth, bottom: top + el.clientHeight };
}

/** Whether the element lays out its descendants positioned with `position: fixed`. */
function holdsFixed(style) {
    return (
        FIXED_CONTAINER_PROPERTIES.some((property) => style[property] !== "none") ||
        /size/.test(style.containerType) ||
        /layout|paint|strict|content/.test(style.contain) ||
        /transform|translate|rotate|scale|perspective|filter/.test(style.willChange)
    );
}

/**
 * The ancestors clipping the element. One out of the flow is only clipped from its containing
 * block up: a fixed menu sticks out of the scrolled area it is opened from.
 */
function getClipAncestors(el) {
    const clipAncestors = [];
    let { position } = getComputedStyle(el);
    for (let parent = el.parentElement; parent; parent = parent.parentElement) {
        const style = getComputedStyle(parent);
        const isContainingBlock =
            !["absolute", "fixed"].includes(position) ||
            (position === "absolute" && style.position !== "static") ||
            holdsFixed(style);
        if (!isContainingBlock) {
            continue;
        }
        if (style.overflowX !== "visible" || style.overflowY !== "visible") {
            clipAncestors.push(parent);
        }
        position = style.position;
    }
    return clipAncestors;
}

function getInnerRadii(style) {
    const corners = [
        ["borderTopLeftRadius", "borderTopWidth", "borderLeftWidth"],
        ["borderTopRightRadius", "borderTopWidth", "borderRightWidth"],
        ["borderBottomRightRadius", "borderBottomWidth", "borderRightWidth"],
        ["borderBottomLeftRadius", "borderBottomWidth", "borderLeftWidth"],
    ];
    return corners.map(([radius, borderA, borderB]) =>
        Math.max(
            parseFloat(style[radius]) -
                Math.max(parseFloat(style[borderA]), parseFloat(style[borderB])),
            0
        )
    );
}

/**
 * Whether the element hides what is under it, where it is: with a background, or as an image or
 * the like. Its text and borders are left aside, too thin to hide anything.
 */
function paintsOver(el) {
    if (
        PAINTING_ELEMENTS.some((Painting) => el instanceof Painting) &&
        !(el instanceof SVGSVGElement)
    ) {
        return true;
    }
    const { opacity, backgroundImage, backgroundColor } = getComputedStyle(el);
    const alpha = backgroundColor.match(/(?:^rgba\(.*,|\/)\s*([\d.]+)%?\s*\)$/);
    return opacity !== "0" && (backgroundImage !== "none" || !alpha || parseFloat(alpha[1]) > 0);
}

/**
 * The ranges from `from` to `to` where `isShown` holds, to the pixel: it is checked by steps, then
 * by halves between two steps where it changes. Something narrower than a step can go unnoticed.
 */
function getShownRanges(from, to, isShown) {
    const ranges = [];
    const last = to - 1;
    let shownFrom = isShown(from) ? from : null;
    for (let position = from; position < last; ) {
        const next = Math.min(position + COVER_STEP, last);
        const shown = isShown(next);
        if (shown !== (shownFrom !== null)) {
            let [low, high] = [position, next];
            while (high - low > 1) {
                const middle = (low + high) / 2;
                if (isShown(middle) === shown) {
                    high = middle;
                } else {
                    low = middle;
                }
            }
            if (shown) {
                shownFrom = high;
            } else {
                ranges.push([shownFrom, high]);
                shownFrom = null;
            }
        }
        position = next;
    }
    if (shownFrom !== null) {
        ranges.push([shownFrom, to]);
    }
    return ranges;
}

/** @type {WeakMap<HTMLElement, Object<string, string>>} */
const writtenStyles = new WeakMap();

/** Only writes what changed, so that an unchanged frame invalidates nothing. */
function setStyles(el, styles) {
    let written = writtenStyles.get(el);
    if (!written) {
        written = {};
        writtenStyles.set(el, written);
    }
    for (const [property, value] of Object.entries(styles)) {
        if (written[property] !== value) {
            el.style.setProperty(property, value);
            written[property] = value;
        }
    }
}

/**
 * The bars of one element, in a box laid over its padding box. `measure` only reads the DOM and
 * `apply` only writes it: with every bar measured before any is applied, a frame costs at most
 * one layout.
 */
class OverlayScrollbars {
    #layer;
    #style;
    #clipAncestors;
    #axes = {};
    #visibleUntil = 0;
    /** @type {(() => void) | null} ends the press on a bar, if any */
    #press = null;
    #visible = false;
    #layout = null;
    #coverGeometry = "";
    #coverCheckedAt = -Infinity;

    constructor(el, layer) {
        this.el = el;
        this.#layer = layer;
        this.#style = getComputedStyle(el);
        this.#clipAncestors = getClipAncestors(el);
        this.root = document.createElement("div");
        this.root.className = "o_overlay_scrollbars";
        for (const axis of Object.keys(AXES)) {
            const track = document.createElement("div");
            track.className = `o_overlay_scrollbar_track o_overlay_scrollbar_${axis}`;
            const thumb = document.createElement("div");
            thumb.className = "o_overlay_scrollbar_thumb";
            track.append(thumb);
            this.root.append(track);
            this.#axes[axis] = {
                track,
                thumb,
                scrollable: false,
                thumbSize: 0,
                thumbRange: 0,
                thumbOffset: 0,
                clipPath: "none",
                animation: null,
                animatedRange: "",
            };
        }
        this.root.addEventListener("wheel", (ev) => this.#onWheel(ev), { passive: false });
    }

    wake(now) {
        this.#visibleUntil = now + HIDE_DELAY;
    }

    endPress() {
        this.#press?.();
    }

    /** The animations of the thumbs follow the scroll of the element, which outlives them. */
    remove() {
        this.endPress();
        this.root.remove();
        for (const { animation } of Object.values(this.#axes)) {
            animation?.cancel();
        }
    }

    /** @returns {boolean} false once the bars are to be removed */
    measure(now) {
        const el = this.el;
        if (this.#press || this.root.matches(":hover")) {
            this.wake(now);
        }
        if (!el.isConnected || now > this.#visibleUntil + FADE_DURATION) {
            return false;
        }
        this.#visible = now < this.#visibleUntil;

        const style = this.#style;
        const box = getPaddingBox(el);
        const clip = { ...box };
        for (const ancestor of this.#clipAncestors) {
            const ancestorBox = getPaddingBox(ancestor);
            clip.left = Math.max(clip.left, ancestorBox.left);
            clip.top = Math.max(clip.top, ancestorBox.top);
            clip.right = Math.min(clip.right, ancestorBox.right);
            clip.bottom = Math.min(clip.bottom, ancestorBox.bottom);
        }
        this.#layout = {
            box,
            clip,
            radii: getInnerRadii(style),
            direction: style.direction,
            color: style.color,
            customProperties: Object.fromEntries(
                CUSTOM_PROPERTIES.map((property) => [
                    property,
                    style.getPropertyValue(property).trim(),
                ])
            ),
        };

        const scrollable = getScrollableAxes(el, style);
        const trackSize = parseFloat(this.#layout.customProperties["--o-scrollbar-size"]);
        const corner = scrollable.x && scrollable.y ? trackSize : 0;
        this.#layout.corner = corner;
        for (const [axis, state] of Object.entries(this.#axes)) {
            state.scrollable = scrollable[axis];
            if (!state.scrollable) {
                continue;
            }
            const { scrollSize, clientSize } = AXES[axis];
            const visibleSize = el[clientSize];
            const trackRange = visibleSize - corner - 2 * THUMB_INSET;
            state.thumbSize = Math.min(
                trackRange,
                Math.max(MIN_THUMB_SIZE, (trackRange * visibleSize) / el[scrollSize])
            );
            state.thumbRange = trackRange - state.thumbSize;
            state.thumbOffset =
                THUMB_INSET + getThumbRatio(el, axis, style.direction) * state.thumbRange;
        }

        // What covers the element can show up at any time, but looking for it costs too much to
        // do at every frame: only when the bars move, or every now and then, and not while they
        // fade out.
        const geometry = JSON.stringify([box, clip, trackSize, scrollable, style.direction]);
        if (
            this.#visible &&
            (geometry !== this.#coverGeometry || now > this.#coverCheckedAt + COVER_CHECK_INTERVAL)
        ) {
            this.#coverGeometry = geometry;
            this.#coverCheckedAt = now;
            for (const [axis, state] of Object.entries(this.#axes)) {
                if (state.scrollable) {
                    state.clipPath = this.#getTrackClipPath(axis, trackSize, corner);
                }
            }
        }
        return scrollable.x || scrollable.y;
    }

    /**
     * The bars are in a layer above everything: what covers the element, such as a popover or a
     * chat window, has to cover its bars as well. As for a native scrollbar, only what paints
     * there does: the bars show through what is transparent, such as a resize grip.
     */
    #getTrackClipPath(axis, trackSize, corner) {
        const { box, clip, direction } = this.#layout;
        const { start, end } = AXES[axis];
        const cross = AXES[axis === "x" ? "y" : "x"];
        const rtl = direction === "rtl";
        // The corner is at the end of the inline axis, so on the left in RTL.
        const trackStart = box[start] + (axis === "x" && rtl ? corner : 0);
        const trackEnd = box[end] - (axis === "x" && rtl ? 0 : corner);
        const crossPosition =
            axis === "y" && rtl ? box.left + trackSize / 2 : box[cross.end] - trackSize / 2;
        const from = Math.max(trackStart, clip[start]) - trackStart;
        const to = Math.min(trackEnd, clip[end]) - trackStart;
        if (to <= from || crossPosition < clip[cross.start] || crossPosition >= clip[cross.end]) {
            return "none";
        }
        const ranges = getShownRanges(from, to, (offset) => {
            const position = trackStart + offset;
            const [x, y] = axis === "x" ? [position, crossPosition] : [crossPosition, position];
            for (const hit of document.elementsFromPoint(x, y)) {
                if (hit.contains(this.el) || this.el.contains(hit)) {
                    return true;
                }
                if (!this.#layer.contains(hit) && paintsOver(hit)) {
                    return false;
                }
            }
            return false;
        });
        if (!ranges.length) {
            return "inset(50%)";
        }
        if (ranges.length === 1 && ranges[0][0] === from && ranges[0][1] === to) {
            return "none";
        }
        const rects = ranges.map(([rangeStart, rangeEnd]) =>
            axis === "x"
                ? `M${rangeStart} 0V${trackSize}H${rangeEnd}V0Z`
                : `M0 ${rangeStart}H${trackSize}V${rangeEnd}H0Z`
        );
        return `path("${rects.join("")}")`;
    }

    apply() {
        const { box, clip, radii, direction, color, corner, customProperties } = this.#layout;
        if (!this.root.isConnected) {
            this.#layer.append(this.root);
        }
        const insets = [
            clip.top - box.top,
            box.right - clip.right,
            box.bottom - clip.bottom,
            clip.left - box.left,
        ];
        const round = radii.some(Boolean) ? ` round ${radii.map((r) => `${r}px`).join(" ")}` : "";
        setStyles(this.root, {
            transform: `translate(${box.left}px, ${box.top}px)`,
            width: `${box.right - box.left}px`,
            height: `${box.bottom - box.top}px`,
            "clip-path": `inset(${insets.map((inset) => `${inset}px`).join(" ")}${round})`,
            direction,
            "--o-overlay-scrollbar-color": color,
            "--o-overlay-scrollbar-corner": `${corner}px`,
            ...customProperties,
        });
        this.root.classList.toggle("o_visible", this.#visible);
        for (const [axis, state] of Object.entries(this.#axes)) {
            state.track.toggleAttribute("hidden", !state.scrollable);
            if (state.scrollable) {
                setStyles(state.track, { "clip-path": state.clipPath });
                setStyles(state.thumb, { [AXES[axis].size]: `${state.thumbSize}px` });
                this.#moveThumb(axis, state);
            }
        }
    }

    /**
     * Moving the thumb at every frame from here costs a lot more than the bars themselves: where
     * the browser supports it, a scroll-driven animation moves it, off the main thread.
     */
    #moveThumb(axis, state) {
        const { translate } = AXES[axis];
        if (!SCROLL_TIMELINES) {
            setStyles(state.thumb, { transform: `${translate}(${state.thumbOffset}px)` });
            return;
        }
        let [from, to] = [THUMB_INSET, THUMB_INSET + state.thumbRange];
        // The timeline starts from the scroll origin, which is on the right in RTL.
        if (axis === "x" && this.#layout.direction === "rtl") {
            [from, to] = [to, from];
        }
        const range = `${from} ${to}`;
        if (state.animatedRange === range) {
            return;
        }
        state.animatedRange = range;
        const keyframes = [
            { transform: `${translate}(${from}px)` },
            { transform: `${translate}(${to}px)` },
        ];
        if (state.animation) {
            state.animation.effect.setKeyframes(keyframes);
        } else {
            state.animation = state.thumb.animate(keyframes, {
                timeline: new ScrollTimeline({ source: this.el, axis }),
                fill: "both",
            });
        }
    }

    /**
     * As in browsers, a press on the track pages toward the pointer, and a press with Shift (Alt
     * on macOS) jumps there, then drags the thumb.
     */
    onPointerDown(ev) {
        if (ev.button !== 0) {
            return;
        }
        ev.preventDefault();
        const axis = this.#axes.x.track.contains(ev.target) ? "x" : "y";
        const { track, thumb } = this.#axes[axis];
        const jump = isMacOS() ? ev.altKey : ev.shiftKey;
        const press =
            ev.target === thumb || jump ? this.#dragThumb(ev, axis) : this.#pageTrack(ev, axis);
        track.setPointerCapture(ev.pointerId);
        track.classList.add("o_dragging");
        track.addEventListener("pointermove", press.move);
        this.#press = () => {
            this.#press = null;
            press.end?.();
            track.removeEventListener("pointermove", press.move);
            track.classList.remove("o_dragging");
        };
        track.addEventListener("lostpointercapture", () => this.endPress(), { once: true });
    }

    #dragThumb(ev, axis) {
        const el = this.el;
        const { scroll, scrollSize, clientSize, pointer, start } = AXES[axis];
        const { track, thumb, thumbSize } = this.#axes[axis];
        const maxScroll = el[scrollSize] - el[clientSize];
        const thumbRange = Math.max(this.#axes[axis].thumbRange, 1);
        if (ev.target !== thumb) {
            const trackStart = track.getBoundingClientRect()[start];
            const thumbStart = ev[pointer] - trackStart - THUMB_INSET - thumbSize / 2;
            const ratio = clamp(thumbStart / thumbRange, 0, 1);
            const rtl = axis === "x" && this.#style.direction === "rtl";
            el[scroll] = (rtl ? ratio - 1 : ratio) * maxScroll;
        }
        const startPointer = ev[pointer];
        const startScroll = el[scroll];
        return {
            move: (moveEv) => {
                el[scroll] =
                    startScroll + ((moveEv[pointer] - startPointer) * maxScroll) / thumbRange;
            },
        };
    }

    /**
     * Pages once, then again and again while held, toward the pointer, which it follows, until
     * the thumb is under it. Each page keeps a bit of the previous one in view.
     */
    #pageTrack(ev, axis) {
        const el = this.el;
        const { scrollSize, clientSize, pointer, start } = AXES[axis];
        const state = this.#axes[axis];
        const getThumbStart = () =>
            state.track.getBoundingClientRect()[start] +
            THUMB_INSET +
            getThumbRatio(el, axis, this.#style.direction) * state.thumbRange;
        let target = ev[pointer];
        const direction = target < getThumbStart() ? -1 : 1;
        const page = (towardPointer) => {
            let distance = el[clientSize] * PAGE_RATIO;
            if (towardPointer) {
                const thumbStart = getThumbStart();
                const thumbEnd = thumbStart + state.thumbSize;
                if (direction < 0 ? thumbStart < target : thumbEnd > target) {
                    return;
                }
                const maxScroll = el[scrollSize] - el[clientSize];
                const thumbCenter = thumbStart + state.thumbSize / 2;
                const toPointer = (Math.abs(target - thumbCenter) * maxScroll) / state.thumbRange;
                distance = Math.min(distance, toPointer);
            }
            el.scrollBy({ [start]: direction * distance });
        };
        page(false);
        let interval;
        const timeout = setTimeout(() => {
            page(true);
            interval = setInterval(() => page(true), PAGE_REPEAT_INTERVAL);
        }, PAGE_REPEAT_DELAY);
        return {
            move: (moveEv) => {
                target = moveEv[pointer];
            },
            end: () => {
                clearTimeout(timeout);
                clearInterval(interval);
            },
        };
    }

    /** The bars are above the element, so they forward the wheel to it, but for a zoom. */
    #onWheel(ev) {
        if (ev.ctrlKey) {
            return;
        }
        ev.preventDefault();
        const el = this.el;
        let [unitX, unitY] = [1, 1];
        if (ev.deltaMode === WheelEvent.DOM_DELTA_LINE) {
            [unitX, unitY] = [WHEEL_LINE_HEIGHT, WHEEL_LINE_HEIGHT];
        } else if (ev.deltaMode === WheelEvent.DOM_DELTA_PAGE) {
            [unitX, unitY] = [el.clientWidth, el.clientHeight];
        }
        el.scrollBy({ left: ev.deltaX * unitX, top: ev.deltaY * unitY });
    }
}

/**
 * Draws its own scrollbars, above the content, on every element that scrolls where
 * `--o-scrollbar: overlay` is set: they show while the element is scrolled or hovered, by a mouse or
 * a pen, then fade out. A device without a mouse has overlay scrollbars of its own, and a contrast
 * theme its own colors: both keep their native scrollbars. They take the color of
 * the text of the element. `--o-scrollbar: none` on the element itself, as the
 * `scrollbar-width-none` class sets, leaves it without any bar. They follow custom properties set
 * on the element or any of its ancestors:
 * - `--o-scrollbar-size`: the thickness of the track, which can be grabbed;
 * - `--o-scrollbar-thumb-width`, `--o-scrollbar-thumb-width-active`: the thickness of the thumb,
 *   along the outer edge of the track, when idle and when its track is hovered or dragged;
 * - `--o-scrollbar-thumb-color`, `--o-scrollbar-thumb-color-active`,
 *   `--o-scrollbar-track-color-active`: their colors.
 */
export class OverlayScrollbarPlugin extends Plugin {
    /** Followed live, like the media query of the stylesheet: a mouse can come and go. */
    #mouseQuery = matchMedia("(hover: hover) and (pointer: fine)");
    /** A contrast theme draws native scrollbars in its own colors, which these cannot follow. */
    #forcedColorsQuery = matchMedia("(forced-colors: active)");
    #layer = document.createElement("div");
    /** @type {Map<HTMLElement, OverlayScrollbars>} */
    #scrollbars = new Map();
    #frame = null;
    #pointerMoved = false;
    #hoveredTarget = null;
    /** @type {HTMLElement[] | null} */
    #hoveredScrollables = null;
    /** @type {Set<HTMLElement>} */
    #scrolled = new Set();

    setup() {
        this.#layer.className = "o_overlay_scrollbar_layer d-print-none";
        this.#layer.ariaHidden = "true";
        this.#layer.style.setProperty("--o-overlay-scrollbar-fade", `${FADE_DURATION}ms`);
        for (const type of BAR_PRESS_EVENTS) {
            useListener(window, type, this.#onBarPress.bind(this), { capture: true });
        }
        useListener(document, "pointermove", this.#onPointerMove.bind(this), { passive: true });
        useListener(document, "scroll", this.#onScroll.bind(this), {
            capture: true,
            passive: true,
        });
        onWillDestroy(() => {
            cancelAnimationFrame(this.#frame);
            for (const bars of this.#scrollbars.values()) {
                bars.remove();
            }
            this.#layer.remove();
        });
    }

    #getScrollables(target) {
        const scrollables = [];
        for (let el = target; el && el !== document.body; el = el.parentElement) {
            if (el === this.#layer) {
                return [];
            }
            if (isOverlayScrollable(el)) {
                scrollables.push(el);
            }
        }
        return scrollables;
    }

    #requestFrame() {
        this.#frame ??= requestAnimationFrame(this.#onFrame);
    }

    /** Each frame while there are bars: their element may move, resize or go away at any time. */
    #onFrame = (now) => {
        this.#frame = null;
        const woken = [];
        if (this.#pointerMoved) {
            this.#pointerMoved = false;
            this.#hoveredScrollables ??= this.#getScrollables(this.#hoveredTarget);
            woken.push(...this.#hoveredScrollables);
        }
        for (const el of this.#scrolled) {
            if (this.#scrollbars.has(el) || isOverlayScrollable(el)) {
                woken.push(el);
            }
        }
        this.#scrolled.clear();
        for (const el of woken) {
            if (!this.#scrollbars.has(el)) {
                this.#scrollbars.set(el, new OverlayScrollbars(el, this.#layer));
            }
            this.#scrollbars.get(el).wake(now);
        }

        const gone = [...this.#scrollbars.values()].filter((bars) => !bars.measure(now));
        for (const bars of gone) {
            bars.remove();
            this.#scrollbars.delete(bars.el);
        }
        if (gone.length) {
            this.#hoveredScrollables = null;
        }
        // Out of a fullscreen element, nothing shows, but the top layer it is in.
        const host = document.fullscreenElement ?? document.body;
        if (this.#scrollbars.size && this.#layer.parentElement !== host) {
            host.append(this.#layer);
        }
        for (const bars of this.#scrollbars.values()) {
            bars.apply();
        }
        if (this.#scrollbars.size) {
            this.#requestFrame();
        }
    };

    /**
     * A press on a native scrollbar targets its element. These bars are elsewhere in the DOM: the
     * press stops here, before any component's own window listener, and is sent again from their
     * element, so that a popover's click-away, for one, takes it as on the element. Clicks are not:
     * a press on a scrollbar is not one on its element.
     */
    #onBarPress(ev) {
        if (!this.#layer.contains(ev.target)) {
            return;
        }
        ev.stopImmediatePropagation();
        const bars = [...this.#scrollbars.values()].find((bars) => bars.root.contains(ev.target));
        if (ev.type === "pointerdown") {
            bars.onPointerDown(ev);
        } else if (ev.type === "pointerup") {
            bars.endPress();
        }
        if (FORWARDED_PRESS_EVENTS.includes(ev.type)) {
            bars.el.dispatchEvent(new ev.constructor(ev.type, ev));
        }
    }

    #isActive() {
        return this.#mouseQuery.matches && !this.#forcedColorsQuery.matches;
    }

    #onPointerMove(ev) {
        if (!["mouse", "pen"].includes(ev.pointerType) || !this.#isActive()) {
            return;
        }
        if (ev.target !== this.#hoveredTarget) {
            this.#hoveredTarget = ev.target;
            this.#hoveredScrollables = null;
        }
        this.#pointerMoved = true;
        this.#requestFrame();
    }

    #onScroll(ev) {
        if (this.#isActive() && ev.target instanceof HTMLElement) {
            this.#scrolled.add(ev.target);
            this.#requestFrame();
        }
    }
}

services.add(OverlayScrollbarPlugin);

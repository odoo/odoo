import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";

import {
    Component,
    computed,
    onMounted,
    onPatched,
    onWillUnmount,
    signal,
    t,
    toRaw,
    useListener,
} from "@odoo/owl";
import { closestScrollableY } from "@web/core/utils/scrolling";

/** @type {WeakMap<Object, number>} kept across mounts, to restore a scroll position */
const heights = new WeakMap();

/**
 * Renders only the items within two viewport heights of the item at the center of the scrolled
 * ancestor. Two elements, not paddings (whose change disables scroll anchoring), stand for the
 * other items at their last measured height.
 */
export class VirtualList extends Component {
    static template = "mail.VirtualList";

    estimatedHeight = 50;

    setup() {
        this.props = usePropsPlus({
            anchorId: propStatic(t.signal(t.or([t.number(), t.literal(undefined)]))),
            getItemEl: t.function([t.number()], t.instanceOf(HTMLElement).optional()),
            isAnchorLocked: t.function([], t.boolean()).optional(),
            items: t.array(),
            startAtEnd: t.boolean().optional(false),
            slots: t.object(),
        });
        this.startRef = signal.ref(HTMLDivElement);
        this.endRef = signal.ref(HTMLDivElement);
        this.viewHeight = signal(innerHeight);
        // a render for a new range only, not for each new anchor
        this.nextRange = computed(() => this.getRange(), {
            equals: (a, b) =>
                a.start === b.start &&
                a.isAtEnd === b.isAtEnd &&
                a.items.length === b.items.length &&
                a.items.every((item, i) => item === b.items[i]),
        });
        // after the layout, before the paint
        this.resizeObserver = new ResizeObserver(() => {
            const el = this.scrollEl ?? closestScrollableY(this.startRef());
            return el ? this.updateAnchor(el) : this.keepVisible();
        });
        onMounted(() => this.resizeObserver.observe(this.startRef().parentElement));
        onWillUnmount(() => this.resizeObserver.disconnect());
        const onRender = () => {
            this.range = this.nextRange();
            // set after the patch: the height of an item can change until then (e.g. a loaded image)
            const { start, items } = this.range;
            const sum = (list) => list.reduce((total, item) => total + this.getHeight(item), 0);
            this.startRef().style.height = `${sum(this.props.items.slice(0, start))}px`;
            this.endRef().style.height = `${sum(this.props.items.slice(start + items.length))}px`;
            // measured once laid out: reading the layout now would compute it twice
            this.resizeObserver.unobserve(this.startRef());
            this.resizeObserver.observe(this.startRef());
        };
        onMounted(onRender);
        onPatched(onRender);
        // the scrolled ancestor depends on the layout (e.g. the chatter scrolls with its form)
        useListener(
            document,
            "scroll",
            (ev) => this.updateAnchor(ev.target.scrollingElement ?? ev.target),
            { capture: true, passive: true }
        );
        // a scroll in a shadow root or in another window does not reach this document
        useListener(
            () => {
                const root = this.startRef()?.getRootNode();
                return root !== document ? root : undefined;
            },
            "scroll",
            (ev) => this.updateAnchor(ev.target.scrollingElement ?? ev.target),
            { capture: true, passive: true }
        );
    }

    /** Keeps the first visible item in place without scroll anchoring (chatter below a form). */
    keepVisible() {
        const { el, bottom } = this.visible ?? {};
        const shift = el?.isConnected
            ? el.getBoundingClientRect().bottom + this.scrollEl.scrollTop - bottom
            : 0;
        // a scroll, even of 0, would stop a smooth scroll
        if (
            Math.abs(shift) >= 1 &&
            getComputedStyle(this.scrollEl).overflowAnchor !== "auto" &&
            !this.props.isAnchorLocked?.()
        ) {
            this.scrollEl.scrollTop += shift;
        }
        this.measure();
    }

    getHeight(item) {
        const record = toRaw(item);
        if (!heights.has(record)) {
            heights.set(record, this.estimatedHeight);
        }
        return heights.get(record);
    }

    getRadius() {
        return 2 * this.viewHeight();
    }

    getRange() {
        const items = this.props.items;
        const anchorId = this.props.anchorId();
        // by identity: reading the id of each record costs much on long lists
        let index = this.anchor?.id === anchorId ? items.indexOf(this.anchor) : -1;
        if (index === -1 && anchorId !== undefined) {
            index = items.findIndex((item) => item.id === anchorId);
        }
        if (index === -1) {
            index = this.props.startAtEnd ? items.length - 1 : 0;
        }
        const radius = this.getRadius();
        let [start, end] = this.getRenderedBounds();
        const sum = (from, to) =>
            items.slice(from, to).reduce((total, item) => total + this.getHeight(item), 0);
        const isWide = (distance, isEdge) =>
            distance <= 2 * radius && (isEdge || distance >= radius / 2);
        // a new range costs a patch: keep the rendered items while the anchor stays well inside
        if (
            start === -1 ||
            index < start ||
            index > end ||
            !isWide(sum(start, index), start === 0) ||
            !isWide(sum(index + 1, end + 1), end === items.length - 1)
        ) {
            let [above, below] = [0, 0];
            [start, end] = [index, index];
            while (start > 0 && above < radius) {
                above += this.getHeight(items[--start]);
            }
            while (end < items.length - 1 && below < radius) {
                below += this.getHeight(items[++end]);
            }
        }
        return { start, items: items.slice(start, end + 1), isAtEnd: end === items.length - 1 };
    }

    /** Indexes of the first and last rendered items, extended to the items added at the edges. */
    getRenderedBounds() {
        const items = this.props.items;
        const rendered = this.range?.items ?? [];
        return [
            this.range?.start === 0 ? 0 : items.indexOf(rendered[0]),
            this.range?.isAtEnd ? items.length - 1 : items.indexOf(rendered.at(-1)),
        ];
    }

    getViewTop() {
        const el = this.scrollEl;
        return el === document.scrollingElement ? 0 : el.getBoundingClientRect().top;
    }

    measure() {
        const startEl = this.startRef();
        // hidden: all heights are 0
        if (!startEl.getClientRects().length) {
            return;
        }
        const viewTop = this.scrollEl && this.getViewTop();
        const start = startEl.getBoundingClientRect().bottom;
        let top = start;
        this.visible = undefined;
        for (const item of this.range.items) {
            const el = this.props.getItemEl(item.id);
            const bottom = el?.getBoundingClientRect().bottom ?? top;
            heights.set(toRaw(item), bottom - top);
            if (!this.visible && el && bottom > viewTop) {
                this.visible = { el, bottom: bottom + this.scrollEl.scrollTop };
            }
            top = bottom;
        }
        this.estimatedHeight = (top - start) / this.range.items.length || this.estimatedHeight;
    }

    updateAnchor(el) {
        // the list can be in a shadow root (e.g. the portal chatter)
        let node = this.startRef();
        while (node && node !== el) {
            node = node.parentNode ?? node.host;
        }
        if (!el || !node) {
            return;
        }
        if (el !== this.scrollEl) {
            if (this.scrollEl) {
                this.resizeObserver.unobserve(this.scrollEl);
            }
            this.resizeObserver.observe(el);
            this.scrollEl = el;
        }
        this.viewHeight.set(Math.min(el.clientHeight, innerHeight));
        this.keepVisible();
        if (this.props.isAnchorLocked?.()) {
            return;
        }
        let offset =
            this.getViewTop() + el.clientHeight / 2 - this.startRef().getBoundingClientRect().top;
        const items = this.props.items;
        this.anchor = items.find((item) => (offset -= this.getHeight(item)) < 0) ?? items.at(-1);
        this.props.anchorId.set(this.anchor?.id);
    }
}

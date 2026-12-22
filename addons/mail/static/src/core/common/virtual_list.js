import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";
import { computedShallowEqual } from "@mail/utils/common/signal";

import {
    Component,
    computed,
    onMounted,
    onPatched,
    Resource,
    signal,
    t,
    toRaw,
    useEffect,
    useListener,
    useOnChange,
    useProps,
} from "@odoo/owl";
import { closestScrollableY } from "@web/core/utils/scrolling";

/**
 * @param {Object} params
 * @param {number} [params.anchor] id of the initial anchor, i.e. the item around which the
 *  list renders at first. By default, the first item (or the last one with `startAtEnd`).
 * @param {() => boolean} [params.isScrollingProgrammatically]
 */
export function useVirtualList({ anchor, isScrollingProgrammatically } = {}) {
    const itemEls = new Resource();
    const itemElById = computed(
        () => new Map(itemEls.items().map((el) => [Number(el.dataset.itemId), el]))
    );
    const handle = {
        anchor: signal(anchor),
        idToRender: signal(undefined, { type: t.number().optional() }),
        /** Item rendered even far from the view (e.g. a playing voice message). */
        keptId: signal(undefined, { type: t.number().optional() }),
        itemEls,
        renderedIds: signal(new Set(), { type: t.instanceOf(Set) }),
        /** @returns {HTMLElement|undefined} wrapper of the item, if rendered */
        getItemEl: (id) => (handle.renderedIds().has(id) ? itemElById().get(id) : undefined),
        isScrollingProgrammatically,
        requestRender(id) {
            handle.idToRender.set(id);
            handle.anchor.set(id);
        },
    };
    return handle;
}

/** Height rendered ahead on each side of the view, in number of views. */
const PRELOADED_VIEWS = 5;
/** Items added at once ahead of the view, few enough to fit in a frame. */
const PRELOAD_STEP = 2;

/** Content of a row: a component, so that a change of the range only renders the new rows. */
class VirtualListItem extends Component {
    static template = "mail.VirtualListItem";

    props = useProps({
        isLast: t.boolean(),
        item: t.any(),
        previous: t.any().optional(),
        slots: t.object(),
    });
}

export class VirtualList extends Component {
    static components = { VirtualListItem };
    static template = "mail.VirtualList";

    setup() {
        this.props = usePropsPlus({
            handle: propStatic(t.object()),
            items: t.array(),
            startAtEnd: t.boolean().optional(false),
            slots: t.object(),
        });
        /** @type {ReturnType<typeof useVirtualList>} */
        this.handle = this.props.handle;
        this.startSpacerRef = signal.ref(HTMLDivElement);
        this.endSpacerRef = signal.ref(HTMLDivElement);
        this.viewHeight = signal(innerHeight);
        this.renderedRange = signal(undefined, {
            type: t
                .object({ start: t.number(), items: t.array(), isAtEnd: t.boolean() })
                .optional(),
        });
        /** Range that `getRange` starts from: the rendered one, or the next one to preload. */
        this.baseRange = signal(undefined, { type: t.any() });
        /** Height that each spacer has in addition to its items. */
        this.spacerOffsets = { start: 0, end: 0 };
        this.spacerHeights = { start: 0, end: 0 };
        this.heightSum = { total: 0, count: 0 };
        this.countedHeightByItem = new WeakMap();
        this.heightByItem = new WeakMap();
        this.rangeToRender = computedShallowEqual(() => this.getRange(), { nested: true });
        this.resizeObserver = new ResizeObserver(() => {
            const el = this.scrollableEl ?? closestScrollableY(this.startSpacerRef());
            return el ? this.updateAnchor(el) : this.measureRenderedItems();
        });
        useEffect(() => {
            const startEl = this.startSpacerRef();
            if (startEl) {
                this.resizeObserver.observe(startEl.parentElement);
                return () => this.resizeObserver.disconnect();
            }
        });
        const onRender = () => {
            const range = this.rangeToRender();
            this.renderedRange.set(range);
            this.baseRange.set(range);
            this.handle.renderedIds.set(new Set(range.items.map((item) => item.id)));
            if (!this.heightSum.count) {
                this.measureRenderedItems();
            }
            const sum = (list) =>
                list.reduce((total, item) => total + this.getEstimatedHeight(item), 0);
            const items = this.props.items;
            this.setSpacerHeights(
                sum(items.slice(0, range.start)),
                sum(items.slice(range.start + range.items.length))
            );
        };
        onMounted(onRender);
        onPatched(onRender);
        useOnChange(
            () => [this.renderedRange(), this.startSpacerRef()],
            (range, startEl) => {
                if (range && startEl) {
                    this.resizeObserver.observe(startEl);
                    return () => this.resizeObserver.unobserve(startEl);
                }
            }
        );
        useOnChange(
            () => [this.renderedRange(), this.handle.anchor(), this.viewHeight()],
            () => {
                const timeout = setTimeout(() => this.preload());
                return () => clearTimeout(timeout);
            }
        );
        // An item in the rendered range can have no element (e.g. a hidden notification).
        useOnChange(
            () => {
                const id = this.handle.idToRender();
                const hasId = (item) => item.id === id;
                return [
                    id !== undefined &&
                        Boolean(
                            this.renderedRange()?.items.some(hasId) || !this.props.items.some(hasId)
                        ),
                ];
            },
            (isDone) => isDone && this.handle.idToRender.set(undefined)
        );
        // The scrolled ancestor depends on the layout (e.g. the chatter below a form).
        useListener(
            document,
            "scroll",
            (ev) => this.updateAnchor(ev.target.scrollingElement ?? ev.target),
            { capture: true, passive: true }
        );
        // A scroll in a shadow root or in another window does not reach this document.
        useListener(
            () => {
                const root = this.startSpacerRef()?.getRootNode();
                return root !== document ? root : undefined;
            },
            "scroll",
            (ev) => this.updateAnchor(ev.target.scrollingElement ?? ev.target),
            { capture: true, passive: true }
        );
    }

    isAnchorLocked() {
        return (
            this.handle.idToRender() !== undefined ||
            Boolean(this.handle.isScrollingProgrammatically?.())
        );
    }

    getEstimatedHeight(item) {
        const record = toRaw(item);
        if (!this.heightByItem.has(record)) {
            const { total, count } = this.heightSum;
            if (!count) {
                return 50;
            }
            this.heightByItem.set(record, total / count);
        }
        return this.heightByItem.get(record);
    }

    setHeight(item, height) {
        const record = toRaw(item);
        const counted = this.countedHeightByItem.get(record);
        this.heightSum.total += height - (counted ?? 0);
        this.heightSum.count += counted === undefined ? 1 : 0;
        this.countedHeightByItem.set(record, height);
        this.heightByItem.set(record, height);
    }

    getAnchorIndex() {
        const items = this.props.items;
        const anchorId = this.handle.anchor();
        let index = this.anchorItem?.id === anchorId ? items.indexOf(this.anchorItem) : -1;
        if (index === -1 && anchorId !== undefined) {
            index = items.findIndex((item) => item.id === anchorId);
        }
        if (index === -1) {
            index = this.props.startAtEnd ? items.length - 1 : 0;
        }
        return index;
    }

    /** Height of the items from index `from` to index `to`, excluded. */
    getHeightBetween(from, to) {
        return this.props.items
            .slice(from, to)
            .reduce((total, item) => total + this.getEstimatedHeight(item), 0);
    }

    /** The base range, extended if needed to cover the view. */
    getRange() {
        const items = this.props.items;
        const index = this.getAnchorIndex();
        let [start, end] = this.getBaseIndexes();
        if (start === -1 || index < start || index > end) {
            [start, end] = [index, index];
        }
        const radius = this.viewHeight();
        let above = this.getHeightBetween(start, index);
        while (start > 0 && above < radius) {
            above += this.getEstimatedHeight(items[--start]);
        }
        let below = this.getHeightBetween(index + 1, end + 1);
        while (end < items.length - 1 && below < radius) {
            below += this.getEstimatedHeight(items[++end]);
        }
        const keptIndex = items.findIndex((item) => item.id === this.handle.keptId());
        if (keptIndex !== -1) {
            [start, end] = [Math.min(start, keptIndex), Math.max(end, keptIndex)];
        }
        return this.makeRange(start, end);
    }

    makeRange(start, end) {
        const items = this.props.items;
        return { start, items: items.slice(start, end + 1), isAtEnd: end === items.length - 1 };
    }

    /**
     * Adds a few items on the side with the least items ahead of the view. One step per render,
     * so that the scroll goes on between two steps. The items stay rendered: to remove them and
     * to render them again on the way back costs more than to keep them.
     */
    preload() {
        const range = this.renderedRange();
        if (!range?.items.length) {
            return;
        }
        const last = this.props.items.length - 1;
        const index = this.getAnchorIndex();
        let [start, end] = this.getBaseIndexes();
        if (start === -1 || end === -1) {
            return;
        }
        const target = PRELOADED_VIEWS * this.viewHeight();
        const above = this.getHeightBetween(start, index);
        const below = this.getHeightBetween(index + 1, end + 1);
        const canAddAbove = start > 0 && above < target;
        const canAddBelow = end < last && below < target;
        if (canAddAbove && (above <= below || !canAddBelow)) {
            start = Math.max(0, start - PRELOAD_STEP);
        } else if (canAddBelow) {
            end = Math.min(last, end + PRELOAD_STEP);
        } else {
            return;
        }
        this.baseRange.set(this.makeRange(start, end));
    }

    /** A range at an end of the list also covers the items added at that end since. */
    getBaseIndexes() {
        const items = this.props.items;
        const range = this.baseRange();
        const base = range?.items ?? [];
        return [
            range?.start === 0 ? 0 : items.indexOf(base[0]),
            range?.isAtEnd ? items.length - 1 : items.indexOf(base.at(-1)),
        ];
    }

    getViewTop() {
        const el = this.scrollableEl;
        return el === document.scrollingElement ? 0 : el.getBoundingClientRect().top;
    }

    measureRenderedItems() {
        const startEl = this.startSpacerRef();
        if (!startEl.getClientRects().length) {
            return;
        }
        const viewTop = this.scrollableEl && this.getViewTop();
        let top = startEl.getBoundingClientRect().bottom;
        let [shiftAbove, shiftBelow] = [0, 0];
        for (const item of this.renderedRange().items) {
            const el = this.handle.getItemEl(item.id);
            const bottom = el?.getBoundingClientRect().bottom ?? top;
            const previous = this.heightByItem.get(toRaw(item));
            if (previous !== undefined && this.scrollableEl) {
                if (bottom <= viewTop) {
                    shiftAbove += bottom - top - previous;
                } else {
                    shiftBelow += bottom - top - previous;
                }
            }
            this.setHeight(item, bottom - top);
            top = bottom;
        }
        if (Math.abs(shiftAbove) >= 1 || Math.abs(shiftBelow) >= 1) {
            const offsets = this.spacerOffsets;
            const { start, end } = this.spacerHeights;
            const [startSum, endSum] = [start - offsets.start, end - offsets.end];
            offsets.start -= shiftAbove;
            offsets.end -= shiftBelow;
            this.setSpacerHeights(startSum, endSum);
        }
    }

    setSpacerHeights(startSum, endSum) {
        const offsets = this.spacerOffsets;
        // An offset on a spacer without item shows as a blank at that end of the list.
        offsets.start = startSum ? Math.max(offsets.start, -startSum) : 0;
        offsets.end = endSum ? Math.max(offsets.end, -endSum) : 0;
        this.spacerHeights = { start: startSum + offsets.start, end: endSum + offsets.end };
        this.startSpacerRef().style.height = `${this.spacerHeights.start}px`;
        this.endSpacerRef().style.height = `${this.spacerHeights.end}px`;
    }

    updateAnchor(el) {
        let node = this.startSpacerRef();
        while (node && node !== el) {
            node = node.parentNode ?? node.host;
        }
        if (!el || !node) {
            return;
        }
        if (el !== this.scrollableEl) {
            if (this.scrollableEl) {
                this.resizeObserver.unobserve(this.scrollableEl);
            }
            this.resizeObserver.observe(el);
            this.scrollableEl = el;
        }
        this.viewHeight.set(Math.min(el.clientHeight, innerHeight));
        this.measureRenderedItems();
        if (this.isAnchorLocked()) {
            return;
        }
        let offset =
            this.getViewTop() +
            el.clientHeight / 2 -
            this.startSpacerRef().getBoundingClientRect().top -
            this.spacerOffsets.start;
        const items = this.props.items;
        this.anchorItem =
            items.find((item) => (offset -= this.getEstimatedHeight(item)) < 0) ?? items.at(-1);
        this.handle.anchor.set(this.anchorItem?.id);
    }
}

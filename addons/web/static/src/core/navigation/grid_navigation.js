import { useEffect } from "@odoo/owl";

const KEYS_TO_NAV = {
    ArrowUp: { axis: "y", crossAxis: "x", move: -1, closest: true },
    ArrowDown: { axis: "y", crossAxis: "x", move: 1, closest: true },
    ArrowLeft: { axis: "x", crossAxis: "y", move: -1, closest: true },
    ArrowRight: { axis: "x", crossAxis: "y", move: 1, closest: true },
    PageUp: { axis: "y", crossAxis: "x", move: -1, closest: false },
    PageDown: { axis: "y", crossAxis: "x", move: 1, closest: false },
    Home: { axis: "x", crossAxis: "y", move: -1, closest: false },
    End: { axis: "x", crossAxis: "y", move: 1, closest: false },
};
const AXIS_SIDES = { x: ["left", "right"], y: ["top", "bottom"] };

/**
 * Handles 2D navigation on a grid-like pattern. Arrow keys, home, end, page up
 * and down move the focus on either axis. A GridNavigator container only ever
 * has one tabable cell, so that it is easy to navigate on the page with Tab
 * without being trapped on a grid with tens of buttons.
 */
class GridNavigator {
    #containerEl = null;
    #lastCellEl = null;
    #isRTL = false;

    constructor(options) {
        const {
            cells = ":scope > *",
            focusTarget = undefined,
            getActiveCell = (cellEls) => cellEls[0],
            resetFocus = false,
        } = options;

        this.focusTarget = focusTarget;
        this.cells = cells;
        this.getActiveCell = getActiveCell;
        this.resetFocus = resetFocus;
        this.updateDom = this.#updateDom.bind(this);
    }

    /**
     * @returns {NodeList}
     */
    #getCells() {
        return this.#containerEl.querySelectorAll(this.cells);
    }

    /**
     * @param {HTMLElement} cellEl
     * @returns {HTMLElement}
     */
    #getFocusTarget(cellEl) {
        return this.focusTarget ? cellEl.querySelector(this.focusTarget) : cellEl;
    }

    /**
     * @returns {Array<({el: HTMLElement, left: number, right: number, top: number, bottom: number})>}
     */
    #getCellsBoxes() {
        const boxes = [...this.#getCells()].map((el) => {
            const { left, right, top, bottom } = el.getBoundingClientRect();
            return { el, left, right, top, bottom };
        });
        return boxes;
    }

    /**
     * Finds the cell to target given a pressed key.
     *
     * @param {string} key ev.key identifier
     * @returns {HTMLElement}
     */
    #getMoveTarget(key) {
        let target = null;
        let { axis, crossAxis, move, closest } = KEYS_TO_NAV[key];
        let bestGap = closest ? Infinity : -Infinity;
        const [start, end] = AXIS_SIDES[axis];
        const [crossStart, crossEnd] = AXIS_SIDES[crossAxis];
        const boxes = this.#getCellsBoxes();
        const currentItem = boxes.find((box) => box.el === this.#lastCellEl);
        // Keep a buffer margin for cells that overlap slightly.
        const bufferMargin = 3;
        if (this.#isRTL && (key === "Home" || key === "End")) {
            move = -move;
        }
        for (const box of boxes) {
            if (box === currentItem) {
                continue;
            }
            const delta = move < 0 ? currentItem[start] - box[end] : box[start] - currentItem[end];
            if (delta + bufferMargin <= 0) {
                continue;
            }
            const centerCrossAxis = (currentItem[crossStart] + currentItem[crossEnd]) / 2;
            const isAligned =
                box[crossStart] <= centerCrossAxis &&
                box[crossEnd] > currentItem[crossStart] + bufferMargin;
            const isBestGap = closest ? bestGap >= delta : bestGap <= delta;
            if (isAligned && isBestGap) {
                bestGap = delta;
                target = box;
            }
        }
        return target?.el;
    }

    #focusCell(cellEl) {
        const previousTargetEl = this.#lastCellEl && this.#getFocusTarget(this.#lastCellEl);
        if (previousTargetEl) {
            previousTargetEl.tabIndex = "-1";
        }
        const targetEl = this.#getFocusTarget(cellEl);
        targetEl.tabIndex = "0";
        const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
        targetEl.scrollIntoView({
            block: "nearest",
            behavior: reducedMotion ? "instant" : "smooth",
        });
        targetEl.focus();
        this.#lastCellEl = cellEl;
    }

    /**
     * Prepares the DOM with the proper tabindex.
     *
     * @param {HTMLElement} containerEl
     */
    #updateDom(containerEl) {
        if (containerEl) {
            this.#containerEl = containerEl;
        }
        if (!this.#containerEl) {
            throw new Error("Missing container for grid navigation.");
        }
        const cellEls = [...this.#getCells()];
        if (!this.#lastCellEl?.isConnected || !this.#containerEl.contains(this.#lastCellEl)) {
            this.#lastCellEl = this.getActiveCell(cellEls);
        }
        for (const cellEl of cellEls) {
            const targetEl = this.#getFocusTarget(cellEl);
            if (targetEl) {
                targetEl.tabIndex = this.#lastCellEl === cellEl ? "0" : "-1";
            }
        }
        if (this.#containerEl.matches(":dir(rtl)")) {
            this.#isRTL = true;
        }
    }

    onKeydown = (ev) => {
        if (!(ev.key in KEYS_TO_NAV)) {
            return;
        }
        ev.preventDefault();
        const containerEl = ev.currentTarget;
        // Re-run setup if the content was changed.
        if (!this.#lastCellEl || !containerEl.contains(this.#lastCellEl)) {
            this.#lastCellEl = null;
            this.#updateDom(containerEl);
        }
        const targetEl = this.#getMoveTarget(ev.key);
        if (!targetEl) {
            return;
        }
        this.#focusCell(targetEl);
    };

    /**
     * With `resetFocus`, makes the active cell the tabbable cell again once the
     * focus leaves the container.
     *
     * @param {FocusEvent}
     */
    onFocusout = (ev) => {
        const containerEl = ev.currentTarget;
        if (!this.resetFocus || containerEl.contains(ev.relatedTarget)) {
            return;
        }
        this.#lastCellEl = null;
        this.#updateDom(containerEl);
    };

    addListeners() {
        this.#containerEl.addEventListener("keydown", this.onKeydown);
        this.#containerEl.addEventListener("focusout", this.onFocusout);

        return () => {
            this.#containerEl.removeEventListener("keydown", this.onKeydown);
            this.#containerEl.removeEventListener("focusout", this.onFocusout);
        };
    }
}

/**
 * @param {object} options
 * @param {import("@odoo/owl").Signal<HTMLElement>} [options.target] grid
 * container. If not set, must be given through `updateDom`.
 * @param {string} [options.cells] selector for the grid cells.
 * @param {string} [options.focusTarget] selector for the descendant of the cell
 * to focus.
 * @param {(cellEls: HTMLElement[]) => HTMLElement} [options.getActiveCell] gets
 * the cell tabbable by default. Falls back on the first cell.
 * @param {boolean} [options.resetFocus=false] makes the active cell the tab
 * target again each time the focus leaves the grid, instead of keeping the last
 * focused cell.
 */
export function useGridNavigation(options) {
    const navigator = new GridNavigator(options);

    if (options.target) {
        useEffect(() => {
            const containerEl = options.target();
            if (containerEl) {
                navigator.updateDom(containerEl);
                return navigator.addListeners();
            }
        });
    }

    return navigator;
}

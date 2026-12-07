import { markRaw, EventBus } from "@odoo/owl";
import { Plugin, shared } from "../plugin";
import { isOverlapping } from "../utils/dom_info";
import { getSelection } from "../utils/selection";
import { EditorOverlay } from "./overlay";
import { batched } from "@web/core/utils/timing";

export const OVERLAY_COLLISION_GAP = 4;

/**
 * Provides the following feature:
 * - adding a component in overlay above the editor, with proper positioning
 */
export class OverlayPlugin extends Plugin {
    static id = "overlay";
    static dependencies = ["domObserver", "selection", "history"];
    static shared = shared(["createOverlay"]);

    overlays = [];
    openOverlays = new Map();

    setup() {
        this.targetRectProviders = this.getResource("overlay_selection_target_rect_providers");
        this.scheduleResolve = batched(() => {
            if (!this.isDestroyed) {
                this.resolveCollisions();
            }
        });
    }

    destroy() {
        super.destroy();
        for (const overlay of this.overlays) {
            overlay.close();
        }
    }

    /**
     * Creates an overlay component and adds it to the list of overlays.
     *
     * @param {Function} Component
     * @param {Object} [props={}]
     * @param {Object} [options]
     * @param {number} [options.stackOrder=0] When overlays collide, overlays
     *  with a higher value are placed lower in the stacking order.
     * @returns {Overlay}
     */
    createOverlay(Component, props = {}, options) {
        const overlay = new Overlay(this, Component, props, options);
        this.overlays.push(overlay);
        return overlay;
    }

    /**
     * @param {Overlay} overlay
     */
    registerOpenOverlay(overlay) {
        this.openOverlays.set(overlay, null);
    }

    /**
     * @param {Overlay} overlay
     */
    unregisterOpenOverlay(overlay) {
        if (this.openOverlays.delete(overlay) && this.openOverlays.size) {
            this.scheduleResolve();
        }
    }

    /**
     * Called after `usePosition` has placed an overlay, its `style.top` is
     * then the ideal one. Keeps it as the base for collision resolution, and
     * re-applies the shift of the last resolution, if any, to the overlay.
     *
     * @param {Overlay} overlay
     * @param {HTMLElement} el
     * @param {string} [direction]
     */
    onOverlayPositioned(overlay, el, direction) {
        if (!this.openOverlays.has(overlay)) {
            return;
        }
        const styleTop = parseFloat(el.style.top) || 0;
        const lastPosition = this.openOverlays.get(overlay);
        const isSameSide = lastPosition?.direction === direction;
        const shift = this.openOverlays.size > 1 && isSameSide ? lastPosition.shift : 0;
        if (shift) {
            el.style.top = `${styleTop + shift}px`;
        }
        this.openOverlays.set(overlay, { el, styleTop, direction, shift });
        if (this.openOverlays.size > 1) {
            this.scheduleResolve();
        }
    }

    /**
     * An overlay is only moved if it overlaps one that is already placed.
     *
     * Each overlay is resolved from its ideal position (its current position
     * minus the shift applied by the previous pass), so that shifts never
     * accumulate and an overlay goes back to its ideal position once the
     * overlay it avoided is gone.
     */
    resolveCollisions() {
        const above = [];
        const below = [];
        for (const [overlay, position] of this.openOverlays) {
            if (!position || position.el.style.visibility === "hidden") {
                continue;
            }
            const { left, right, top, width, height } = position.el.getBoundingClientRect();
            if (!width || !height) {
                continue;
            }
            (position.direction === "top" ? above : below).push({
                position,
                stackOrder: overlay.options?.stackOrder ?? 0,
                left,
                right,
                height,
                idealTop: top - position.shift,
            });
        }

        above.sort((a, b) => b.stackOrder - a.stackOrder);
        below.sort((a, b) => a.stackOrder - b.stackOrder);

        const placed = [];
        const stack = (item, jumpPast) => {
            const { position, left, right, height, idealTop } = item;
            const at = (top) => ({ left, right, top, bottom: top + height });
            let top = idealTop;
            let obstacle;
            while ((obstacle = placed.find((r) => isOverlapping(at(top), r)))) {
                top = jumpPast(obstacle);
            }
            placed.push(at(top));
            position.shift = top - idealTop;
            position.el.style.top = `${position.styleTop + position.shift}px`;
        };
        above.forEach((item) =>
            stack(item, (obstacle) => obstacle.top - item.height - OVERLAY_COLLISION_GAP)
        );
        below.forEach((item) => stack(item, (obstacle) => obstacle.bottom + OVERLAY_COLLISION_GAP));
    }

    getCustomRect() {
        for (const cb of this.targetRectProviders) {
            const rect = cb();
            if (rect) {
                return rect;
            }
        }
    }
}

export class Overlay {
    constructor(plugin, C, props, options) {
        this.plugin = plugin;
        this.C = C;
        this.editorOverlayProps = props;
        this.options = options;
        this.isOpen = false;
        this._remove = null;
        this.component = null;
        this.bus = new EventBus();
    }

    /**
     * @param {Object} options
     * @param {HTMLElement | null} [options.target] for the overlay.
     *  If null or undefined, the current selection will be used instead
     * @param {any} [options.props] overlay component props
     */
    open({ target, props }) {
        if (this.isOpen) {
            this.updatePosition();
        } else {
            this.isOpen = true;
            this.plugin.registerOpenOverlay(this);
            const selection = getSelection(this.plugin.editable);
            let initialSelection;
            if (selection && selection.type !== "None") {
                const rect = this.plugin.getCustomRect();
                initialSelection = {
                    range: selection.getRangeAt(0),
                    rect,
                };
            }
            this._remove = this.plugin.services.overlay.add(
                EditorOverlay,
                markRaw({
                    ...this.editorOverlayProps,
                    Component: this.C,
                    editable: this.plugin.editable,
                    props,
                    target,
                    initialSelection,
                    getCustomRect: this.plugin.getCustomRect.bind(this.plugin),
                    bus: this.bus,
                    close: this.close.bind(this),
                    isOverlayOpen: this.isOverlayOpen.bind(this),
                    shared: {
                        ignoreDomMutations: this.plugin.dependencies.domObserver.ignore,
                        getSelectionData: this.plugin.dependencies.selection.getSelectionData,
                        editableDocumentHasFocus:
                            this.plugin.dependencies.selection.editableDocumentHasFocus,
                        getIsPreviewing: this.plugin.dependencies.history.getIsPreviewing,
                        onOverlayPositioned: (el, direction) =>
                            this.plugin.onOverlayPositioned(this, el, direction),
                    },
                }),
                {
                    ...this.options,
                }
            );
        }
    }

    close() {
        this.isOpen = false;
        this.plugin.unregisterOpenOverlay(this);
        if (this._remove) {
            this._remove();
        }
    }

    isOverlayOpen() {
        return this.isOpen;
    }

    updatePosition() {
        this.bus.trigger("updatePosition");
    }
}

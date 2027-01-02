import { useLayoutEffect } from "@web/owl2/utils";
import { FloorPlanBase } from "@pos_restaurant/app/screens/floor_screen/floor_plan_base";
import { markRaw, onWillUnmount, useListener, proxy, signal } from "@odoo/owl";
import { useDebounced } from "@web/core/utils/timing";
import { makeDraggableHook } from "@web/core/utils/draggable_hook_builder_owl";
import {
    computeFloorPlanView,
    setElementTransform,
} from "@pos_restaurant/app/services/floor_plan/utils/utils";
import { calculateBoundsFromTransform } from "@pos_restaurant/app/services/floor_plan/utils/bounds_calculator";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { _t } from "@web/core/l10n/translation";

const TABLE_LINKING_DELAY = 400;
const TIMER_INTERVAL = 60000;
// Zooming in stops there, whatever the scale fitting the screen. Never zoomed out below the fit:
// it keeps tables big enough to tap
const MAX_ZOOM_SCALE = 2;
const WHEEL_ZOOM_SPEED = 0.002;

export class FloorPlan extends FloorPlanBase {
    static template = "pos_restaurant.floor_plan";
    static components = {};

    sizerRef = signal.ref();

    setup() {
        super.setup();
        this.pos = usePos();
        this.alert = this.pos.alert;
        this.ui = this.pos.ui;
        this.notification = this.pos.notification;
        useListener(window, "resize", useDebounced(this.handleWindowResize.bind(this), 100));
        this.scrollFloorId = null;

        this.state = proxy({ tableTimer: {} });
        // Not reactive: updated on every step of a zoom gesture, and applied to the DOM directly
        // instead of re-rendering every table
        this.fitView = null;
        this.view = { scale: 1, left: 0, top: 0 };
        this.canvasSize = { width: 0, height: 0 };
        // Zoom chosen by the user, relative to the scale fitting the screen
        this.zoom = 1;
        this.pinch = null;
        this._updateTimer();
        const timerInterval = setInterval(() => this._updateTimer(), TIMER_INTERVAL);
        useLayoutEffect(
            (selectedFloor, isKanban) => {
                this.onFloorChange(selectedFloor, isKanban);
                this._updateTimer();
            },
            () => [this.floorPlanStore.selectedFloor, this.floorPlanStore.isKanban()]
        );

        this.initTableLinkDND();
        useListener(this.containerRef, "wheel", this.onWheel.bind(this), { passive: false });
        useListener(this.containerRef, "touchstart", this.onTouchStart.bind(this), {
            passive: false,
        });
        useListener(this.containerRef, "touchmove", this.onTouchMove.bind(this), {
            passive: false,
        });
        useListener(this.containerRef, "touchend", this.onTouchEnd.bind(this));
        useListener(this.containerRef, "touchcancel", this.onTouchEnd.bind(this));
        onWillUnmount(() => {
            this.saveScrollPosition();
            clearInterval(timerInterval);
        });
    }

    getTimerClasses(table) {
        return "text-bg-light bg-opacity-50";
    }

    _updateTimer() {
        const tables = this.floorPlanStore.getFloorTables();
        for (const table of tables) {
            this.state.tableTimer[table.id] = table.record.orderDuration();
        }
    }

    onFloorChange(selectedFloor, isKanban) {
        if (isKanban) {
            return;
        }

        // Save scroll position  (must be done before ensureBoardFits)
        this.saveScrollPosition();
        this.zoom = 1;
        this.ensureBoardFits();

        selectedFloor?.ensureBgImageLoaded().then((hasChanged) => {
            if (hasChanged) {
                this.ensureBoardFits();
            }
        });

        if (selectedFloor) {
            // Restore scroll position
            this.scrollFloorId = selectedFloor.id; // Track the previous floor when this method is called again (to save its position)
            const scrollPosition = this.floorPlanStore.getFloorScrollPositions(selectedFloor.id);
            if (scrollPosition) {
                this.containerRef()?.scrollTo(scrollPosition);
            } else {
                // Scroll to first visible table
                const firstTable = selectedFloor.getFirstVisibleTable();
                if (firstTable) {
                    this.scrollToElement(firstTable.uuid, "auto");
                }
            }
        }
    }

    saveScrollPosition() {
        if (!this.scrollFloorId || !this.containerRef()) {
            return;
        }
        const scrollContainerEl = this.containerRef();
        // As if unzoomed: the zoom is reset when the floor is shown again
        this.floorPlanStore.storeFloorScrollPosition(this.scrollFloorId, {
            left: scrollContainerEl.scrollLeft / this.zoom,
            top: scrollContainerEl.scrollTop / this.zoom,
        });
    }

    getChangeCount(tableId) {
        return this.pos.getChangeCount(tableId);
    }

    get isKanban() {
        return this.floorPlanStore.isKanban();
    }

    getTablesSortedByNumber() {
        return this.selectedFloor?.getTablesSortedByNumber() || [];
    }

    getFloorDecorElements() {
        return markRaw(this.floorPlanStore.getFloorDecorElements() || []);
    }

    handleWindowResize() {
        this.ensureBoardFits();
    }

    ensureBoardFits() {
        if (!this.selectedFloor || this.isKanban) {
            return;
        }
        const scrollContainer = this.containerRef();
        if (!scrollContainer) {
            return;
        }

        this.fitView = computeFloorPlanView(this.selectedFloor.getSize(), {
            width: scrollContainer.clientWidth,
            height: scrollContainer.clientHeight,
        });
        this.applyView();
    }

    /**
     * Applies the fitted view, zoomed by the user, to the DOM
     */
    applyView() {
        const scrollContainer = this.containerRef();
        const size = this.selectedFloor.getSize();
        const { left, top } = this.fitView;
        const scale = this.fitView.scale * this.zoom;
        let canvasWidth = Math.round((size.width - left) * scale);
        let canvasHeight = Math.round((size.height - top) * scale);

        // Add some padding if overflow
        if (canvasWidth > scrollContainer.clientWidth) {
            canvasWidth += 20;
        } else {
            canvasWidth = 0; //100% width
        }
        // The bottom padding is added by getSizerStyles
        if (canvasHeight <= scrollContainer.clientHeight) {
            canvasHeight = 0; //100% height
        }

        this.canvasSize = { width: canvasWidth, height: canvasHeight };
        this.view = { scale, left, top };
        // Assign the size and style here to be able to scroll correctly
        this.sizerRef().style = this.getSizerStyles();
        this.canvasRef().style = this.getCanvasStyles();
    }

    getSizerStyles() {
        const width = this.formatCanvasSize(this.canvasSize.width);
        let height = this.formatCanvasSize(this.canvasSize.height);
        if (this.canvasSize.height) {
            height = `calc(${height} + ${this.getOverflowBottomPadding(this.view.scale)})`;
        }
        return `width:${width};height:${height};`;
    }

    /**
     * Room below the plan when it overflows, so that what hangs under the bottom tables can be
     * scrolled into view
     *
     * @param {number} scale
     * @returns {string} a CSS length
     */
    getOverflowBottomPadding(scale) {
        return "20px";
    }

    getCanvasStyles() {
        const bgCssStyle = this.selectedFloor.getBackgroundStyle();
        const { scale, left, top } = this.view;
        if (scale === 1 && !left && !top) {
            return `width:100%;height:100%;${bgCssStyle}`;
        }
        // Once scaled down and shifted, the canvas must still cover the whole sizer
        const size = `width:calc(100% / ${scale} + ${left}px);height:calc(100% / ${scale} + ${top}px);`;
        const transform = `transform-origin:0 0;transform:scale(${scale}) translate(${-left}px, ${-top}px);`;
        // Texts shrink less than the plan, to stay readable
        const textZoom = `--o-fp-text-zoom:${1 / Math.sqrt(scale)};`;
        return `${size}${transform}${textZoom}${bgCssStyle}`;
    }

    toViewRect(bounds) {
        const { scale, left, top } = this.view;
        return {
            left: (bounds.left - left) * scale,
            top: (bounds.top - top) * scale,
            width: bounds.width * scale,
            height: bounds.height * scale,
        };
    }

    clientToCanvas(x, y) {
        const canvasRect = this.canvasRef().getBoundingClientRect();
        const { scale } = this.view;
        return {
            x: (x - canvasRect.left) / scale,
            y: (y - canvasRect.top) / scale,
        };
    }

    /**
     * Point of the plan under the given client position, unscaled
     */
    getPlanPoint(clientX, clientY) {
        const container = this.containerRef();
        const rect = container.getBoundingClientRect();
        return {
            x: (container.scrollLeft + clientX - rect.left) / this.view.scale,
            y: (container.scrollTop + clientY - rect.top) / this.view.scale,
        };
    }

    /**
     * Zooms the floor plan, and scrolls it to put the given point of the plan (by default, the
     * one already there) under the given client position
     */
    setZoom(zoom, clientX, clientY, planPoint = null) {
        const container = this.containerRef();
        if (!this.fitView || !container || this.isKanban) {
            return;
        }
        planPoint ??= this.getPlanPoint(clientX, clientY);
        const fitScale = this.fitView.scale;
        zoom = Math.min(MAX_ZOOM_SCALE / fitScale, Math.max(1, zoom));
        if (zoom !== this.zoom) {
            this.zoom = zoom;
            this.applyView();
        }
        const rect = container.getBoundingClientRect();
        container.scrollLeft = planPoint.x * this.view.scale - (clientX - rect.left);
        container.scrollTop = planPoint.y * this.view.scale - (clientY - rect.top);
    }

    onWheel(ev) {
        // Ctrl + wheel, also sent by touchpad pinches
        if (!ev.ctrlKey || this.isKanban) {
            return;
        }
        ev.preventDefault();
        this.setZoom(this.zoom * Math.exp(-ev.deltaY * WHEEL_ZOOM_SPEED), ev.clientX, ev.clientY);
    }

    isLinkingTables() {
        return this.canvasRef()?.classList.contains("o_fp_table_linking");
    }

    onTouchStart(ev) {
        if (!this.fitView || ev.touches.length !== 2 || this.isKanban || this.isLinkingTables()) {
            this.pinch = null;
            return;
        }
        const [first, second] = ev.touches;
        this.pinch = {
            distance: Math.hypot(first.clientX - second.clientX, first.clientY - second.clientY),
            zoom: this.zoom,
            // Follows the fingers for the whole gesture: zooms where they pinch, pans as they move.
            // Taken once, as the scroll can lag behind while the plan does not overflow yet
            planPoint: this.getPlanPoint(
                (first.clientX + second.clientX) / 2,
                (first.clientY + second.clientY) / 2
            ),
        };
    }

    onTouchMove(ev) {
        if (!this.pinch || ev.touches.length !== 2 || this.isLinkingTables()) {
            return;
        }
        // The plan is zoomed instead of scrolled
        ev.preventDefault();
        const [first, second] = ev.touches;
        const distance = Math.hypot(first.clientX - second.clientX, first.clientY - second.clientY);
        this.setZoom(
            (this.pinch.zoom * distance) / this.pinch.distance,
            (first.clientX + second.clientX) / 2,
            (first.clientY + second.clientY) / 2,
            this.pinch.planPoint
        );
    }

    onTouchEnd(ev) {
        if (ev.touches.length < 2) {
            this.pinch = null;
        }
    }

    getContainerStyle() {
        if (this.isKanban) {
            return "";
        }

        return this.selectedFloor?.getContainerStyle() || "";
    }

    async onClickTable(table, ev) {
        if (table.parent_id) {
            return this.onClickTable(table.parent_id, ev);
        }
        if (!this.pos.isOrderTransferMode) {
            await this.pos.setTableFromUi(table);
        }
    }

    mergeOrder(table, parentTable, parentSide, element) {
        const tableMO = table.record;
        const currentTableMOParent = tableMO.parent_id;
        const newTableMOParent = parentTable?.record;
        if (!currentTableMOParent && !newTableMOParent) {
            // Was not linked and is not linked
            return false;
        }

        if (
            currentTableMOParent === newTableMOParent &&
            parentSide === currentTableMOParent.parent_side
        ) {
            // Same link
            return false;
        }

        if (currentTableMOParent !== newTableMOParent) {
            const oToTrans = this.pos.getActiveOrdersOnTable(tableMO)[0];
            const oTarget = this.pos.getActiveOrdersOnTable(newTableMOParent)[0];
            if (oToTrans?.isSelfOrder || oTarget?.isSelfOrder) {
                this.notification.add(
                    _t(
                        "Self-orders cannot be transferred or merged, whether they are the order being moved or the one receiving it."
                    ),
                    { type: "danger" }
                );
                return false;
            }
            if (this.pos.isOrderDeleting(oToTrans) || this.pos.isOrderDeleting(oTarget)) {
                return false;
            }

            if (oToTrans) {
                this.pos.mergeTableOrders(oToTrans.uuid, newTableMOParent);
            }
        }

        this.pos.data.callRelated("restaurant.table", "set_parent_id", [tableMO.id], {
            parent_id: newTableMOParent ? newTableMOParent.id : null,
            parent_side: newTableMOParent ? parentSide : null,
            config_id: this.pos.config.id,
        });
        this.state.tableTimer[table.id] = false;
        return parentTable;
    }

    animateElementTransition(element) {
        element.classList.add("o_fp_animate_transition");
        const onEnd = () => {
            element.classList.remove("o_fp_animate_transition");
            element.removeEventListener("transitionend", onEnd);
        };
        element.addEventListener("transitionend", onEnd);
    }

    initTableLinkDND() {
        let dndContext = null;
        const suggestLinkingPositions = () =>
            dndContext.targetTable && dndContext.time + TABLE_LINKING_DELAY < Date.now();

        const findIntersectingTableElem = (draggedLeft, draggedTop) => {
            const { table, tableGeo } = dndContext;
            const draggedBounds = calculateBoundsFromTransform({
                ...tableGeo,
                left: draggedLeft,
                top: draggedTop,
            });

            const tables = this.floorPlanStore.getFloorTables();
            for (const otherTable of tables) {
                if (otherTable === table || otherTable.hasParent()) {
                    //Ignore same table or  already linked tables
                    continue;
                }
                const bounds = otherTable.getBounds();
                if (
                    draggedBounds.left < bounds.right &&
                    draggedBounds.right > bounds.left &&
                    draggedBounds.top < bounds.bottom &&
                    draggedBounds.bottom > bounds.top
                ) {
                    return otherTable;
                }
            }
            return null;
        };

        const restoreToOriginalPosition = (element, table) => {
            this.animateElementTransition(element);
            const { left, top } = table.linkedPosition;
            setElementTransform(element, left, top, table.rotation, table.scale);
        };

        const snapToParent = (element, table, targetTable, x, y) => {
            const parentBounds = targetTable.getBounds();
            const { x: canvasX, y: canvasY } = this.clientToCanvas(x, y);
            const dx = canvasX - (parentBounds.left + parentBounds.width / 2);
            const dy = canvasY - (parentBounds.top + parentBounds.height / 2);

            const side =
                Math.abs(dx) > Math.abs(dy)
                    ? dx > 0
                        ? "right"
                        : "left"
                    : dy > 0
                    ? "bottom"
                    : "top";

            const snapPos = table.computeLinkedPosition(targetTable, side);
            dndContext.targetSide = side;
            setElementTransform(element, snapPos.left, snapPos.top, table.rotation, table.scale);
        };
        const clearCtxTarget = () => {
            if (dndContext.targetElement) {
                dndContext.targetElement.classList.remove("link_target");
            }
            dndContext.targetElement = null;
            dndContext.targetTable = null;
            dndContext.targetSide = null;
            dndContext.time = null;
        };

        useDraggable({
            ref: this.canvasRef,
            elements: ".table",
            enabled: true,
            onDragStart: ({ addClass, element }) => {},

            onWillStartDrag: ({ addClass, element, x, y }) => {
                addClass(element, "shadow");
                addClass(this.canvasRef(), "o_fp_table_linking");

                dndContext = {};
                const uuid = this.getTableUuidFromDOMEl(element);
                const table = this.floorPlanStore.getElementByUuid(uuid);
                dndContext.table = table;
                dndContext.tableGeo = table.getGeometry();

                // Calculate offset from cursor to table's logical position
                const cursor = this.clientToCanvas(x, y);
                const tablePos = table.linkedPosition;
                dndContext.dragOffset = {
                    x: cursor.x - tablePos.left,
                    y: cursor.y - tablePos.top,
                };
            },

            onDrag: ({ element, x, y, addClass }) => {
                const { table, dragOffset, targetTable } = dndContext;
                const cursor = this.clientToCanvas(x, y);
                const newLeft = cursor.x - dragOffset.x;
                const newTop = cursor.y - dragOffset.y;

                clearTimeout(dndContext.checkTimeout);
                dndContext.checkTimeout = null;

                const potentialParentTable = findIntersectingTableElem(newLeft, newTop);
                if (potentialParentTable !== targetTable) {
                    clearCtxTarget();
                }

                if (!suggestLinkingPositions()) {
                    setElementTransform(element, newLeft, newTop, table.rotation, table.scale);

                    if (!potentialParentTable) {
                        this.alert.add("Link Table");
                        return;
                    }

                    if (potentialParentTable === targetTable) {
                        //Still over the same target, schedule a check in case the user doesn't move the cursor
                        dndContext.checkTimeout = setTimeout(() => {
                            dndContext.checkTimeout = null;
                            snapToParent(element, table, targetTable, x, y);
                        }, Math.max(1, TABLE_LINKING_DELAY - (Date.now() - dndContext.time)));
                        return;
                    }

                    const targetElement = this.getDOMFloorElement(potentialParentTable.uuid);
                    addClass(targetElement, "link_target");
                    dndContext.targetElement = targetElement;
                    dndContext.targetTable = potentialParentTable;
                    dndContext.time = Date.now();
                    this.alert.add(
                        `Link Table ${table.table_number} with ${potentialParentTable.table_number}`
                    );
                    return;
                }

                snapToParent(element, table, targetTable, x, y);
            },
            onDrop: ({ element }) => {
                let { targetTable, table, targetSide } = dndContext;
                const hasTarget = targetTable && targetSide; // maybe waiting for delay
                if (!hasTarget) {
                    targetTable = null;
                    targetSide = null;
                }

                dndContext.isMerged = this.mergeOrder(table, targetTable, targetSide, element);
            },

            onDragEnd: ({ element }) => {
                const { isMerged, table } = dndContext;
                if (!isMerged) {
                    restoreToOriginalPosition(element, table);
                }
                clearTimeout(dndContext.checkTimeout);
                this.alert.remove();
                dndContext = null;
            },
        });
    }
}

const useDraggable = makeDraggableHook({
    name: "useDraggable",

    onComputeParams({ ctx }) {
        ctx.followCursor = false;
        ctx.delay = 300;
    },

    onWillStartDrag: ({ ctx }) => ({ element: ctx.current.element }),
    onDragStart: ({ ctx }) => ({ element: ctx.current.element }),
    onDrag: ({ ctx }) => ({ element: ctx.current.element }),
    onDrop: ({ ctx }) => ({ element: ctx.current.element }),
    onDragEnd: ({ ctx }) => ({ element: ctx.current.element }),
});

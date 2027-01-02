import { closestBlock } from "@html_editor/utils/blocks";
import {
    Component,
    onWillDestroy,
    useProps,
    proxy,
    signal,
    t,
    useListener,
    useOnChange,
    xml,
} from "@odoo/owl";
import { OVERLAY_SYMBOL } from "@web/core/overlay/overlay_container";
import { usePosition } from "@web/core/position/position_hook";
import { getIFrame } from "@web/core/position/utils";
import { useActiveElement } from "@web/core/ui/ui_plugin";
import { useService } from "@web/core/utils/hooks";
import { useSubEnv } from "@web/owl2/utils";
import { useCrossDocumentListener } from "../utils/hooks";
import { getSelection } from "../utils/selection";

export class EditorOverlay extends Component {
    static template = xml`
        <div t-ref="this.rootRef" class="overlay" t-att-class="this.props.className" t-on-pointerdown.stop="() => {}">
            <t t-component="this.props.Component" t-props="this.props.props"/>
        </div>`;

    props = useProps({
        bus: t.object(),
        close: t.function(),
        Component: t.function(),
        editable: t.customValidator(t.object(), (el) => el.nodeType === Node.ELEMENT_NODE),
        getCustomRect: t.function().optional(),
        initialSelection: t.object().optional(),
        isOverlayOpen: t.function(),
        props: t.object().optional(),
        shared: t.object(),
        target: t.customValidator(t.object(), (el) => el.nodeType === Node.ELEMENT_NODE).optional(),

        // Props from createOverlay
        className: t.string().optional(""),
        closeOnPointerdown: t.boolean().optional(true),
        hasAutofocus: t.boolean().optional(false),
        positionOptions: t.object().optional(),
    });

    rootRef = signal.ref();

    setup() {
        this.uiService = useService("ui");
        this.lastSelection = this.props.initialSelection;
        /** @type {HTMLElement} */
        const editable = this.props.editable;
        let getTarget, position;
        if (this.props.target) {
            getTarget = () => this.props.target;
        } else {
            this.rangeElement = editable.ownerDocument.createElement("range-el");
            editable.after(this.rangeElement);
            onWillDestroy(() => {
                this.rangeElement.remove();
            });
            getTarget = this.getSelectionTarget.bind(this);
        }

        useListener(this.props.bus, "updatePosition", () => {
            position.unlock();
        });

        if (this.props.positionOptions?.updatePositionOnResize ?? true) {
            const resizeObserver = new ResizeObserver(() => {
                // A preview resizes the content without the user moving the
                // selection. Skip repositioning so it doesn't jump.
                if (!this.props.shared.getIsPreviewing()) {
                    position.unlock();
                }
            });
            useOnChange(
                () => [this.rootRef()],
                (root) => {
                    if (!root) {
                        return;
                    }
                    resizeObserver.observe(root);
                    return () => {
                        resizeObserver.unobserve(root);
                    };
                }
            );
        }

        if (this.props.closeOnPointerdown) {
            const clickAway = (ev) => {
                if (!this.env[OVERLAY_SYMBOL]?.contains(ev.composedPath()[0])) {
                    this.props.close();
                }
            };
            useCrossDocumentListener(this.props.editable.ownerDocument, "pointerdown", clickAway);
        }

        if (this.props.hasAutofocus) {
            useActiveElement(this.rootRef);
        }
        const topDocument = editable.ownerDocument.defaultView.top.document;
        const scrollContainer = getScrollContainer(editable);
        const container = scrollContainer || topDocument.documentElement;
        const resizeObserver = new ResizeObserver(() => position.unlock());
        resizeObserver.observe(container);
        onWillDestroy(() => resizeObserver.disconnect());
        if (scrollContainer === editable) {
            // rangeElement is a sibling of the editable, so position_hook's scroll
            // listener won't detect editable.contains(rangeElement) as true. Listen
            // directly so scrolling within the editable still triggers repositioning.
            useListener(editable, "scroll", () => position.unlock(), { passive: true });
        }
        const positionOptions = {
            position: "bottom-start",
            container: container,
            ...this.props.positionOptions,
            onPositioned: (el, solution) => {
                this.props.positionOptions?.onPositioned?.(el, solution);
                this.updateVisibility(el, solution, scrollContainer);
                this.props.shared.onOverlayPositioned(el, solution.direction);
            },
        };
        position = usePosition(
            this.rootRef,
            // Dropdown updates can trigger repositioning during a preview.
            // Skip these updates to keep the overlay stable.
            () => {
                if (!this.props.shared.getIsPreviewing()) {
                    return getTarget();
                }
            },
            positionOptions
        );

        this.overlayState = proxy({ isOverlayVisible: true });
        useSubEnv({ overlayState: this.overlayState });
    }

    getSelectionTarget() {
        const selection = getSelection(this.props.editable);
        const selectionData = this.props.shared.getSelectionData();
        if (!selection || !selection.rangeCount || !this.props.isOverlayOpen()) {
            return null;
        }
        const inEditable =
            selectionData.documentSelectionIsInEditable &&
            this.props.shared.editableDocumentHasFocus();
        let range;
        if (inEditable) {
            range = selection.getRangeAt(0);
            this.lastSelection = { range };
        } else {
            if (!this.lastSelection) {
                return null;
            }
            range = this.lastSelection.range;
        }
        let rect =
            this.props.getCustomRect?.() ||
            this.lastSelection.rect ||
            range.getBoundingClientRect();
        if (rect.x === 0 && rect.width === 0 && rect.height === 0) {
            rect = this.getRectForCollapsedRange(range);
        }
        // Html element with a patched getBoundingClientRect method. It
        // represents the range as a (HTMLElement) target for the usePosition
        // hook.
        this.rangeElement.getBoundingClientRect = () => rect;
        return this.rangeElement;
    }

    getRectForCollapsedRange(range) {
        let rect;
        const clonedRange = range.cloneRange();
        const isLtr = this.props.editable.getAttribute("dir") != "rtl";
        let targetRect;
        // At this point in execution, the range is collapsed to a single point "between" nodes, and its coordinates are nullified.
        // We seek the most accurate rect for overlay positionning calculations.
        if (clonedRange.startOffset > 0) {
            // If the selected point has a previous sibling, we extend the range to it and correct the resulting rect
            clonedRange.setStart(clonedRange.startContainer, clonedRange.startOffset - 1);
            targetRect = clonedRange.getBoundingClientRect();
            const coordX = isLtr ? targetRect.right : targetRect.left;
            rect = new DOMRect(coordX, targetRect.y, 0, targetRect.height);
        } else {
            // If the selected point is before the first child or has no siblings
            // we use the rect of the closest block, corrected by padding and border width.
            // Having a closest block outside of the editable area is possible and should not throw
            const closestEl = closestBlock(range.startContainer);
            targetRect = closestEl.getBoundingClientRect();
            const style = getComputedStyle(closestEl);
            const coordX = isLtr
                ? targetRect.left + parseFloat(style.paddingLeft) + closestEl.clientLeft
                : targetRect.right - parseFloat(style.paddingRight) - closestEl.clientRight;
            rect = new DOMRect(coordX, targetRect.y, 0, targetRect.height);
        }
        return rect;
    }

    updateVisibility(overlayElement, solution, scrollContainer) {
        // @todo: mobile tests rely on a visible (yet overflowing) toolbar
        // Remove this once the mobile toolbar is fixed?
        if (this.uiService.isSmall) {
            return;
        }
        const shouldBeVisible = this.shouldOverlayBeVisible(
            overlayElement,
            solution,
            scrollContainer
        );
        overlayElement.style.visibility = shouldBeVisible ? "visible" : "hidden";
        this.overlayState.isOverlayVisible = shouldBeVisible;
    }

    /**
     * @param {HTMLElement} overlayElement
     * @param {Object} solution
     * @param {HTMLElement} scrollContainer
     */
    shouldOverlayBeVisible(overlayElement, solution, scrollContainer) {
        if (!scrollContainer) {
            return true;
        }
        const canFlip = this.props.positionOptions?.flip ?? true;
        const scrollContainerRect = scrollContainer.getBoundingClientRect();
        let top = Math.max(scrollContainerRect.top, 0);
        let bottom = top + Math.min(scrollContainerRect.height, window.innerHeight);
        if (canFlip) {
            // Don't show the overlay when the selection is out of the screen
            const target = this.props.target || this.getSelectionTarget();
            if (target.ownerDocument !== overlayElement.ownerDocument) {
                const iframe = getIFrame(overlayElement, target);
                const iframeRect = iframe.getBoundingClientRect();
                top -= iframeRect.top;
                bottom -= iframeRect.top;
            }
            const targetRect = target.getBoundingClientRect();
            return targetRect.bottom >= top && targetRect.top < bottom;
        }
        const overflowsTop = solution.top < top;
        const overflowsBottom = solution.top + overlayElement.offsetHeight > bottom;
        if (overflowsTop || overflowsBottom) {
            if (overflowsTop && overflowsBottom) {
                // Overlay is bigger than the container. Hiding it would make
                // it always invisible.
                return true;
            }
            return false;
        }
        return true;
    }
}

/**
 * The scroll container is an ancestor of {@link el} that is:
 * - scrollable and
 * - not also ancestor of a fixed element encosing `el` in the same
 * document (as this makes `el` fixed and not affected by scrolls of
 * that ancestor)
 *
 * @param {HTMLElement} el
 * @returns {HTMLElement|null}
 */
export function getScrollContainer(el) {
    const isScrollable = (/** @type {HTMLElement} */ el) => {
        if (el.tagName === "HTML") {
            return el.scrollHeight > el.ownerDocument.defaultView.visualViewport.height;
        }
        return (
            el.scrollHeight > el.clientHeight &&
            /\bauto\b|\bscroll\b/.test(getComputedStyle(el)["overflow-y"])
        );
    };
    const isFixed = (el) => getComputedStyle(el).position === "fixed";
    while (el) {
        if (isScrollable(el)) {
            return el;
        }
        if (isFixed(el)) {
            // Any scrollable ancestor in the same document does not affect it.
            // Search in the enclosing document, if any.
            el = el.ownerDocument.defaultView.frameElement;
            continue;
        }
        el = el.parentElement || el.ownerDocument.defaultView.frameElement;
    }
    return null;
}

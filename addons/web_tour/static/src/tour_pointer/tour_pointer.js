import { useLayoutEffect } from "@web/owl2/utils";
import { Component, useProps, proxy, signal, t } from "@odoo/owl";
import { useBus, useService } from "@web/core/utils/hooks";
import { location } from "@web/core/browser/browser";
import { usePosition } from "@web/core/position/position_hook";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";

const oppositeSides = {
    left: "right",
    right: "left",
    top: "bottom",
    bottom: "top",
};

/**
 * @param {HTMLElement} element
 * @returns {HTMLElement | null}
 */
function getScrollParent(element) {
    if (!element) {
        return null;
    }
    // We cannot only rely on the fact that the element’s scrollHeight is
    // greater than its clientHeight. This might not be the case when a step
    // starts, and the scrollbar could appear later. For example, when clicking
    // on a "building block" in the "building block previews modal" during a
    // tour (in website edit mode). When the modal opens, not all "building
    // blocks" are loaded yet, and the scrollbar is not present initially.
    const overflowY = window.getComputedStyle(element).overflowY;
    const isScrollable =
        overflowY === "auto" ||
        overflowY === "scroll" ||
        (overflowY === "visible" && element === element.ownerDocument.scrollingElement);
    if (isScrollable) {
        return element;
    } else {
        return getScrollParent(element.parentNode);
    }
}

function isInPage(element) {
    if (!element || !element.isConnected) {
        return false;
    }
    const doc = element.ownerDocument;
    if (doc === document) {
        return document.body.contains(element);
    }
    if (doc.defaultView && doc.defaultView.frameElement) {
        const iframe = doc.defaultView.frameElement;
        return document.body.contains(iframe);
    }
    return false;
}

/**
 * @typedef TourPointerState
 * @property {HTMLElement} [trigger]
 * @property {string} [content]
 * @property {boolean} [isZone]
 * @property {Direction} [position]
 */
export const pointerState = proxy({
    trigger: undefined,
    content: "",
    isZone: false,
    position: "bottom",
});

class TourPointerPopover extends Component {
    static template = "web_tour.TourPointer.Content";

    props = useProps({
        content: t.string(),
        close: t.function(),
        onClick: t.function().optional(),
        closeContent: t.function().optional(),
        openContent: t.function().optional(),
    });

    async onStopClicked() {
        // The popover closes 500ms after a click or a mouse leave, and the RPCs of a
        // destroyed component never resolve: use the orm service, not useService("orm")
        await this.env.services.orm.call("res.users", "switch_tour_enabled", [false]);
        location.reload();
    }
}

/**
 * @typedef TourPointerProps
 * @property {TourPointerState} pointerState
 * @property {boolean} bounce
 */

/** @extends {Component<TourPointerProps, any>} */
export class TourPointer extends Component {
    props = useProps({
        pointerState: t.object({
            trigger: t.instanceOf(HTMLElement).optional(),
            content: t.string().optional(),
            isZone: t.boolean().optional(),
            position: t.selection(["left", "right", "top", "bottom"]).optional(),
        }),
        bounce: t.boolean().optional(true),
    });

    static template = "web_tour.TourPointer";
    static width = 28; // in pixels
    static height = 28; // in pixels

    anchorRef = signal.ref();
    pointerRef = signal.ref();
    dropzoneRef = signal.ref();

    setup() {
        this.closeTimeout = null;
        this.state = proxy({
            showContent: false,
            direction: "bottom", //The side towards which the ball hangs
            triggerPosition: "unknow",
            scrollParent: undefined,
            triggerBelow: false,
        });

        const anchorPositionOptions = {
            margin: -10,
        };

        Object.defineProperty(anchorPositionOptions, "position", {
            get: () => `${this.anchorPosition}-middle`,
            set: () => {},
            enumerable: true,
        });

        this.anchorUsePosition = usePosition(
            this.anchorRef,
            () => this.scrollParent,
            anchorPositionOptions
        );

        /**
         * The pointer is the little ball that follows either the trigger if
         * it is visible on the screen or the anchor element otherwise.
         */

        const pointerPositionOptions = {
            onPositioned: (pointer, position) => {
                // When trigger position changes (in <=> out)
                const triggerPosition = this.triggerPosition;
                if (triggerPosition !== this.state.triggerPosition) {
                    this.popover.close();
                    this.state.triggerPosition = triggerPosition;
                }
                // Set direction of baball
                if (this.triggerPosition.startsWith("out-")) {
                    this.state.direction = this.pointerPosition;
                } else {
                    this.state.direction = position.direction;
                }
            },
        };

        Object.defineProperty(pointerPositionOptions, "position", {
            get: () => {
                if (this.props.pointerState.isZone) {
                    return `top-start`;
                }
                return `${this.pointerPosition}-middle`;
            },
            set: () => {},
            enumerable: true,
        });

        Object.defineProperty(pointerPositionOptions, "margin", {
            get: () => (this.props.pointerState.isZone ? 0 : 10),
            set: () => {},
            enumerable: true,
        });

        this.pointerUsePosition = usePosition(
            this.pointerRef,
            () => {
                if (this.triggerPosition === "in") {
                    return this.trigger;
                } else {
                    return this.anchorRef();
                }
            },
            pointerPositionOptions
        );

        const uiService = useService("ui");
        const onActiveElementChanged = () => {
            const activeEl = uiService.activeElement;
            const pointerAnchor = this.trigger;
            if (pointerAnchor) {
                const frameEl =
                    pointerAnchor.ownerDocument !== document
                        ? pointerAnchor.ownerDocument.defaultView?.frameElement
                        : pointerAnchor;
                // Only an overlay (e.g. dialog, popover) can cover the trigger: a non-modal
                // active element (e.g. the Studio sidebar) doesn't hide the rest of the page.
                const isOverlay = Boolean(activeEl.closest?.(".modal, .o_popover"));
                this.state.triggerBelow = frameEl ? isOverlay && !activeEl.contains(frameEl) : true;
            }
        };
        useBus(uiService.bus, "active-element-changed", onActiveElementChanged);

        useLayoutEffect(
            () => {
                const trigger = this.trigger;
                if (!trigger) {
                    return;
                }

                onActiveElementChanged();
                this.popover.close();
                if (this.props.pointerState.isZone && this.dropzoneRef()) {
                    const triggerRect = this.trigger.getBoundingClientRect();
                    this.dropzoneRef().style.width = `${triggerRect.width}px`;
                    this.dropzoneRef().style.height = `${triggerRect.height}px`;
                }
                this.state.scrollParent = getScrollParent(trigger);
                this.anchorUsePosition.unlock();
                this.pointerUsePosition.unlock();

                const openContentHandler = () => this.openContent();
                const closeContentHandler = () => this.closeContent();

                trigger.addEventListener("mouseenter", openContentHandler);
                trigger.addEventListener("mouseleave", closeContentHandler);

                return () => {
                    trigger.removeEventListener("mouseenter", openContentHandler);
                    trigger.removeEventListener("mouseleave", closeContentHandler);
                };
            },
            () => [this.props.pointerState.trigger]
        );

        const popoverOptions = {
            setActiveElement: false,
            onClose: () => {
                this.state.showContent = false;
            },
        };

        Object.defineProperty(popoverOptions, "position", {
            get: () => `${this.pointerPosition}-middle`,
            set: () => {},
            enumerable: true,
        });

        this.popover = usePopover(TourPointerPopover, popoverOptions);
    }

    get content() {
        const triggerPosition = this.triggerPosition;
        if (triggerPosition === "out-bottom") {
            return _t("Scroll down to reach the next step.");
        } else if (triggerPosition === "out-top") {
            return _t("Scroll up to reach the next step.");
        } else if (triggerPosition === "out-left") {
            return _t("Scroll left to reach the next step.");
        } else if (triggerPosition === "out-right") {
            return _t("Scroll right to reach the next step.");
        }
        return this.props.pointerState.content || "";
    }

    get isVisible() {
        return (
            this.trigger &&
            isInPage(this.trigger) &&
            this.triggerPosition !== "unknow" &&
            !this.state.triggerBelow
        );
    }

    /**
     * Position where the anchor is anchored. Always at middle
     * @returns {"top"|"bottom"|"right"|"left"}
     */
    get anchorPosition() {
        if (this.triggerPosition.startsWith("out-")) {
            return this.triggerPosition.split("-").at(-1);
        }
        return "top";
    }

    /**
     * Position where the ball is anchored. Always at middle
     * @returns {"top"|"bottom"|"right"|"left"}
     */
    get pointerPosition() {
        if (this.triggerPosition.startsWith("out-")) {
            return oppositeSides[this.anchorPosition];
        }
        return this.props.pointerState.position || "bottom";
    }

    get scrollParent() {
        return this.state.scrollParent || document.body;
    }

    get trigger() {
        return this.props.pointerState.trigger;
    }

    /**
     * Where is the trigger in the scrollParent ?
     * @returns {"out-top"|"out-bottom"|"out-left"|"out-right"|"in"}
     */
    get triggerPosition() {
        if (!this.trigger || !this.scrollParent) {
            return "unknown";
        }
        const rect = this.trigger.getBoundingClientRect();
        // If the scroll parent is the page itself (<html> or <body>), its bounding
        // rectangle is not the visible area: it moves up when scrolling, and its
        // content can overflow it (e.g. `html { height: 100% }`). A visible trigger
        // can thus be reported as out of the container, so in this case use the viewport instead.
        const doc = this.scrollParent.ownerDocument;
        const containerRect =
            this.scrollParent === doc.scrollingElement
                ? new DOMRect(0, 0, doc.documentElement.clientWidth, doc.documentElement.clientHeight)
                : this.scrollParent.getBoundingClientRect();
        if (rect.bottom <= containerRect.top) {
            return "out-top";
        } else if (rect.top >= containerRect.bottom) {
            return "out-bottom";
        } else if (rect.right <= containerRect.left) {
            return "out-left";
        } else if (rect.left >= containerRect.right) {
            return "out-right";
        } else {
            return "in";
        }
    }

    openContent() {
        clearTimeout(this.closeTimeout);
        if (!this.trigger) {
            return;
        }
        this.state.showContent = true;
        if (this.popover.isOpen) {
            return;
        }
        const triggerPosition = this.triggerPosition;
        let target = this.trigger;
        if (this.trigger && triggerPosition !== "in") {
            target = this.anchorRef();
        }
        this.popover.open(target, {
            content: this.content,
            closeContent: () => this.closeContent(),
            openContent: () => this.openContent(),
            onClick: () => {
                if (
                    this.triggerPosition === "in" &&
                    typeof this.props.pointerState.onClick === "function"
                ) {
                    this.props.pointerState.onClick();
                } else {
                    this.closeContent();
                    this.trigger.scrollIntoView({ behavior: "smooth", block: "nearest" });
                }
            },
        });
    }

    closeContent() {
        clearTimeout(this.closeTimeout);
        this.closeTimeout = setTimeout(() => {
            this.popover.close();
        }, 500);
    }
}

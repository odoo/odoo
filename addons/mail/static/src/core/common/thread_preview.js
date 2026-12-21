import { StorePlugin } from "@mail/core/common/store_plugin";
import { MessageSeenIndicator } from "@mail/discuss/core/common/message_seen_indicator";
import { useHover } from "@mail/utils/common/hooks";

import {
    Component,
    onWillUnmount,
    signal,
    types,
    useListener,
    usePlugin,
    useProps,
} from "@odoo/owl";

import { GlobalBusPlugin } from "@web/core/global_bus_plugin";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { reverseForRTL } from "@web/core/position/utils";

export class ThreadPreview extends Component {
    static components = { MessageSeenIndicator };
    static template = "mail.ThreadPreview";

    setup() {
        super.setup(...arguments);
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            channel: types.instanceOf(this.store["discuss.channel"]),
            className: types.string().optional(""),
        });
    }

    attClass() {
        const bubbleColor = this.lastMessage()?.bubbleColor;
        return {
            [this.props.className]: true,
            "o-blue": bubbleColor === "blue",
            "o-green": bubbleColor === "green",
            "o-orange": bubbleColor === "orange",
        };
    }

    lastMessage() {
        return this.props.channel.newestPersistentOfAllMessage;
    }

    previewText() {
        if (this.props.channel.hasDraft) {
            return this.props.channel.draftPreview;
        }
        return this.lastMessage()?.previewText || _t("This is the start of your conversation");
    }
}

/** Height of the tail of the preview on each side of its tip, see `mail.ThreadPreview`. */
const TAIL_HALF_HEIGHT = 6;

/**
 * Points the tail of a preview at the middle of its target, from the side of the preview facing
 * it: no tail when the preview is not beside the target or the middle is not along its straight
 * edge.
 *
 * @param {HTMLElement} popoverEl
 * @param {HTMLElement} target
 * @param {import("@web/core/position/utils").PositioningSolution} solution
 */
function placeTail(popoverEl, target, { direction }) {
    [direction] = reverseForRTL(direction);
    const previewEl = popoverEl.querySelector(".o-mail-ThreadPreview");
    const { top, height } = target.getBoundingClientRect();
    const tailTop = top + height / 2 - previewEl.getBoundingClientRect().top - previewEl.clientTop;
    const radius = parseFloat(getComputedStyle(previewEl).borderTopLeftRadius);
    const isAlongEdge =
        tailTop - TAIL_HALF_HEIGHT >= radius &&
        tailTop + TAIL_HALF_HEIGHT <= previewEl.clientHeight - radius;
    previewEl.dataset.tailSide =
        isAlongEdge && ["left", "right"].includes(direction)
            ? { left: "right", right: "left" }[direction]
            : "";
    previewEl.style.setProperty("--o-mail-ThreadPreview-tailTop", `${tailTop}px`);
}

/** Shows the preview of a channel next to the root while hovered, one preview at a time. */
export function useThreadPreview(
    rootRef,
    { canOpen = () => true, channel, className, delay = 0, position }
) {
    const { bus } = usePlugin(GlobalBusPlugin);
    const isOpen = signal(false);
    const popover = usePopover(ThreadPreview, {
        animation: false,
        arrow: false,
        onClose: () => isOpen.set(false),
        onPositioned: (el, solution) => placeTail(el, rootRef(), solution),
        popoverClass:
            "o-mail-ThreadPreview-popover bg-transparent border-0 p-0 overflow-visible shadow-none mx-2",
        position,
        setActiveElement: false,
    });
    /** Whether the mouse moved on the root since the pointer entered it. */
    let hasMouseMoved = false;
    let timeout;
    const open = () => {
        if (!hover.isHover || !canOpen()) {
            return;
        }
        bus.trigger("ThreadPreview:will-open", popover);
        popover.open(rootRef(), { channel: channel(), className });
        isOpen.set(true);
    };
    const close = () => {
        clearTimeout(timeout);
        popover.close();
    };
    useListener(bus, "ThreadPreview:will-open", ({ detail }) => {
        if (detail !== popover) {
            close();
        }
    });
    // Opens on a mouse move rather than on enter: a tap, or rows moving under a still pointer,
    // also fire the enter events, but no mouse `pointermove`.
    useListener(rootRef, "pointermove", (ev) => {
        if (ev.pointerType !== "mouse" || hasMouseMoved) {
            return;
        }
        hasMouseMoved = true;
        clearTimeout(timeout);
        if (delay) {
            timeout = setTimeout(open, delay);
        } else {
            open();
        }
    });
    useListener(rootRef, "pointerleave", () => (hasMouseMoved = false));
    const hover = useHover(rootRef, { onAway: close });
    onWillUnmount(() => clearTimeout(timeout));
    return { close, isOpen };
}

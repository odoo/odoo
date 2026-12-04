import { UIPlugin } from "@web/core/ui/ui_plugin";
import { usePopover } from "@web/core/popover/popover_hook";
import { useListener, usePlugin } from "@odoo/owl";

export function useCalendarPopover(component) {
    const ui = usePlugin(UIPlugin);
    let popoverClass = "";
    let lastInputIsKeyboard = true;
    const popoverOptions = { position: "right", onClose: cleanup, useBottomSheet: ui.isSmall(), class: "p-0" };
    Object.defineProperty(popoverOptions, "popoverClass", { get: () => popoverClass });
    // Not after a pointer click: its first control would show its ring and tooltip.
    Object.defineProperty(popoverOptions, "setActiveElement", { get: () => lastInputIsKeyboard });
    const popover = usePopover(component, popoverOptions);
    let removeDialog = null;
    let fcPopover;
    useListener(
        window,
        "mousedown",
        (ev) => {
            if (fcPopover) {
                // do not let fullcalendar popover close when our own popover is open
                ev.stopPropagation();
            }
        },
        { capture: true }
    );
    useListener(window, "pointerdown", () => (lastInputIsKeyboard = false), { capture: true });
    useListener(window, "keydown", () => (lastInputIsKeyboard = true), { capture: true });
    function cleanup() {
        fcPopover = null;
        removeDialog = null;
    }
    function close() {
        removeDialog?.();
        popover.close();
        cleanup();
    }
    return {
        close,
        open(target, props, popoverClassToUse) {
            fcPopover = target.closest(".o_calendar_more_popover");
            popoverClass = popoverClassToUse;
            popover.open(target, props);
        },
        get isOpen() {
            return popover.isOpen;
        },
    };
}

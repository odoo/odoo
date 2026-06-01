import { onWillDestroy, useListener } from "@odoo/owl";
import { usePopover } from "@web/core/popover/popover_hook";
import { user } from "@web/core/user";
import { ReminderPopover } from "./reminder_popover";

const today = () => luxon.DateTime.now().toISODate();

export function useReminder({ target, isEligible, message, dropdown }) {
    const key = `hr.reminder.${user.userId}`;
    const popover = usePopover(ReminderPopover, {
        closeOnClickAway: false,
        closeOnEscape: false,
        setActiveElement: false,
        popoverClass: "o_hr_reminder_popover",
    });
    let timeout;

    const dismiss = () => localStorage.setItem(key, today());
    const close = () => {
        if (popover.isOpen()) {
            popover.close();
            dismiss();
        }
    };
    const start = () => {
        clearTimeout(timeout);
        timeout = setTimeout(() => {
            if (
                target() &&
                isEligible() &&
                !dropdown.isOpen &&
                localStorage.getItem(key) !== today()
            ) {
                popover.open(target(), {
                    message,
                    onAction: () => dropdown.open(),
                    onDismiss: close,
                });
            }
        }, 2 * 60 * 1000);
    };
    const reset = () => {
        localStorage.removeItem(key);
        start();
    };

    useListener(window, "storage", ({ key: changedKey, newValue }) => {
        if (changedKey === key) {
            if (newValue) {
                popover.close();
            } else if (!popover.isOpen()) {
                start();
            }
        }
    });
    onWillDestroy(() => clearTimeout(timeout));
    start();
    return { close, dismiss, reset };
}

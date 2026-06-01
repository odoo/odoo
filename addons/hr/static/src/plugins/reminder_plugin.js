import { onWillDestroy, Plugin, useListener, usePlugin } from "@odoo/owl";
import { PopoverPlugin } from "@web/core/popover/popover_plugin";
import { user } from "@web/core/user";
import { ReminderPopover } from "@hr/components/reminder_popover";

const today = () => luxon.DateTime.now().toISODate();

export class ReminderPlugin extends Plugin {
    popover = usePlugin(PopoverPlugin);
    key = `hr.reminder.${user.userId}`;

    setup() {
        useListener(window, "storage", ({ key, newValue }) => {
            if (key === this.key) {
                if (newValue) {
                    this.close?.();
                } else if (!this.close) {
                    this.restart();
                }
            }
        });
        onWillDestroy(() => {
            clearTimeout(this.timeout);
            this.close?.();
        });
    }

    schedule(targetRef, isEligible, message, dropdown) {
        this.restart = () => this.start(targetRef, isEligible, message, dropdown);
        this.restart();
    }

    dismiss() {
        localStorage.setItem(this.key, today());
    }

    reset() {
        localStorage.removeItem(this.key);
        this.restart();
    }

    start(targetRef, isEligible, message, dropdown) {
        clearTimeout(this.timeout);
        this.timeout = setTimeout(() => {
            if (isEligible() && !dropdown.isOpen && localStorage.getItem(this.key) !== today()) {
                this.close = this.popover.add(
                    targetRef(),
                    ReminderPopover,
                    {
                        message,
                        onAction: () => dropdown.open(),
                    },
                    {
                        closeOnClickAway: false,
                        closeOnEscape: false,
                        setActiveElement: false,
                        popoverClass: "o_hr_reminder_popover",
                        onClose: () => {
                            this.close = null;
                            this.dismiss();
                        },
                    }
                );
            }
        }, 2 * 60 * 1000);
    }
}

import { computed, onWillDestroy, Plugin, signal, useScope } from "@odoo/owl";
import { services } from "@web/core/services";

const { DateTime } = luxon;

export class IntervalPlugin extends Plugin {
    clocks = new Map();

    setup() {
        onWillDestroy(() => {
            for (const clock of this.clocks.values()) {
                clearInterval(clock.timer);
            }
            this.clocks.clear();
        });
    }

    // Returns a reactive value computed from the current time and updated every delay milliseconds.
    // Watchers with the same delay share one timer, which stops when the last of them is destroyed.
    // Call it during setup, so the watcher is destroyed together with its component.
    watch(compute, delay, options = {}) {
        let clock = this.clocks.get(delay);
        if (!clock) {
            const now = signal(DateTime.now());
            const timer = setInterval(() => now.set(DateTime.now()), delay);
            clock = { now, timer, users: 0 };
            this.clocks.set(delay, clock);
        }
        clock.users++;
        useScope().onDestroy(() => {
            if (--clock.users === 0) {
                clearInterval(clock.timer);
                this.clocks.delete(delay);
            }
        });
        return computed(() => compute(clock.now()), options);
    }
}

services.add(IntervalPlugin);

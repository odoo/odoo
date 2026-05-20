import { registry } from "@web/core/registry";
import { range } from "@web/core/utils/numbers";
import { Base } from "./related_models";
import { deserializeDateTime } from "@web/core/l10n/dates";

const { DateTime } = luxon;

export class PosPreset extends Base {
    static pythonModel = "pos.preset";

    initState() {
        super.initState();
        this.uiState = {
            availabilities: {},
            leaves: [],
        };

        // This will compute availabilities locally
        // when selecting a preset it will be updated with the server data
        this.computeAvailabilities();
    }

    get needsSlot() {
        return this.use_timing;
    }

    get needsName() {
        return this.identification === "name";
    }

    get needsPartner() {
        return this.identification === "address";
    }

    get orders() {
        return this.models["pos.order"].filter((o) => o.preset_id?.id === this.id);
    }

    get nextSlot() {
        const dateNow = DateTime.now();
        const sqlDate = dateNow.toFormat("yyyy-MM-dd");
        return Object.values(this.uiState.availabilities[sqlDate]).find(
            (s) => !s.isFull && s.datetime > dateNow
        );
    }

    get availabilities() {
        return this.uiState.availabilities;
    }

    getAvailableDates(order) {
        return Object.keys(this.availabilities).filter((date) =>
            this.hasAvailableSlot(date, order)
        );
    }

    hasAvailableSlot(date, order) {
        return Object.values(this.availabilities[date] || {}).some((slot) =>
            this.isSlotAvailable(slot, order)
        );
    }

    isSlotAvailable(slot, order) {
        return !slot.isFull || slot.order_ids.has(order?.id);
    }

    get slotsUsage() {
        return (
            this.orders.reduce((acc, order) => {
                if (!acc[order.preset_time]) {
                    acc[order.preset_time] = [];
                }

                acc[order.preset_time].push(order.id);
                return acc;
            }, {}) || {}
        );
    }

    computeAvailabilities(usages = {}, leaves) {
        if (leaves) {
            this.uiState.leaves = leaves.map(([from, to]) => [
                deserializeDateTime(from),
                deserializeDateTime(to),
            ]);
        }
        this.generateSlots();

        for (const [date, slots] of Object.entries(this.uiState.availabilities)) {
            for (const [datetime, slot] of Object.entries(slots)) {
                const usage = usages[datetime];
                slot.order_ids = new Set([...slot.order_ids, ...(usage || [])]);
                slot.isFull = slot.order_ids.size >= this.slots_per_interval;
            }

            this.uiState.availabilities[date] = Object.entries(slots).map(([time, slot]) => ({
                time,
                ...slot,
            }));
        }

        return this.uiState.availabilities;
    }

    get currentSlot() {
        const now = DateTime.now();
        const interval = this.interval_time;
        const todayAvailabilities = this.availabilities[now.toFormat("yyyy-MM-dd")];
        for (const slot of Object.values(todayAvailabilities)) {
            if (slot.datetime < now && slot.datetime.plus({ minutes: interval }) > now) {
                return slot;
            }
        }
        return false;
    }

    generateSlots() {
        const now = DateTime.now();
        const usage = this.slotsUsage;
        const interval = this.interval_time;
        const slots = {};
        const isOnLeave = (start) => {
            const end = start.plus({ minutes: interval });
            return this.uiState.leaves.some(([from, to]) => start < to && end > from);
        };

        // Compute slots for next 7 days
        for (const i of range(7)) {
            const dateNow = now.plus({ days: i });
            const getDateTime = (hour) =>
                DateTime.fromObject({
                    year: dateNow.year,
                    month: dateNow.month,
                    day: dateNow.day,
                    hour: Math.floor(hour),
                    minute: Math.round((hour % 1) * 60),
                });
            const dayOfWeek = (dateNow.weekday - 1).toString();
            const date = dateNow.toFormat("yyyy-MM-dd");
            const attToday = this.attendance_ids.filter((a) => a.dayofweek === dayOfWeek);
            slots[date] = [];

            for (const attendance of attToday) {
                const dateOpening = getDateTime(attendance.hour_from);
                const dateClosing = getDateTime(attendance.hour_to);

                let start = dateOpening;
                while (start >= dateOpening && start <= dateClosing && interval > 0) {
                    if (start >= now && !isOnLeave(start)) {
                        const sqlDatetime = start.toFormat("yyyy-MM-dd HH:mm:ss");
                        if (slots[date][sqlDatetime]) {
                            slots[date][sqlDatetime].order_ids.add(...(usage[sqlDatetime] || []));
                        } else {
                            slots[date][sqlDatetime] = {
                                periode: attendance.day_period,
                                datetime: start,
                                order_ids: new Set(usage[sqlDatetime] || []),
                            };
                        }
                    }
                    start = start.plus({ minutes: interval });
                }
            }
        }

        this.uiState.availabilities = slots;
    }
}

registry.category("pos_available_models").add(PosPreset.pythonModel, PosPreset);

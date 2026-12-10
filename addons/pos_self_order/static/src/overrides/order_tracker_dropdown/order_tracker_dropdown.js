import { usePlugin } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { OrderTrackerDropdown } from "@point_of_sale/app/components/order_tracker_dropdown/order_tracker_dropdown";
import { IntervalPlugin } from "@point_of_sale/app/plugins/interval_plugin";
import {
    SnoozeDialog,
    stopSnooze,
} from "@point_of_sale/app/components/popups/product_info_popup/snooze_dialog/snooze_dialog";

patch(OrderTrackerDropdown.prototype, {
    setup() {
        super.setup();
        this.interval = usePlugin(IntervalPlugin);
        this.selfSnooze = this.interval.watch(
            (now) => this.pos.config.getActiveSnooze("self-ordering", { now }),
            1000
        );
        this.selfSnoozeCountdown = this.interval.watch(
            (now) => this.selfSnooze()?.getCountdown(now, "hh:mm") || "",
            1000
        );
    },
    getClass(type) {
        let classes = super.getClass(type);
        if (type === "SOURCE") {
            classes += " pe-none";
        }
        return classes;
    },
    get externalOrderSummary() {
        const externalOrderSummary = super.externalOrderSummary;
        if (this.pos.config.self_ordering_mode === "mobile") {
            return [
                {
                    type: "SOURCE",
                    searchTerm: "mobile",
                    imageUrl: this.pos.config.receiptLogoUrl,
                    new: 0, // All self-orders are sent directly to the kitchen!
                    ongoing: this.pos.models["pos.order"].filter(
                        (o) => o.source == "mobile" && o.state == "draft"
                    ).length,
                    done: this.pos.models["pos.order"].filter(
                        (o) => o.source == "mobile" && ["paid", "done"].includes(o.state)
                    ).length,
                    onToggle: () => this.snoozeSelfOrdering(),
                    isChecked: !this.selfSnooze()?.id,
                    counter: this.selfSnoozeCountdown(),
                    channel: "self_order",
                },
                ...externalOrderSummary,
            ];
        }
        return externalOrderSummary;
    },

    snoozeSelfOrdering() {
        const snooze = this.selfSnooze();
        if (snooze) {
            stopSnooze(this.pos, snooze);
            return;
        }
        this.pos.dialog.add(SnoozeDialog, { values: { type: "self-ordering" } });
    },
});

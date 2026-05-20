import { Component, onWillStart, proxy, useProps, t } from "@odoo/owl";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { getDisplayDateInfo } from "@point_of_sale/utils";

const { DateTime } = luxon;

export class PresetSlotsPopup extends Component {
    static template = "point_of_sale.PresetSlotsPopup";
    static components = { Dialog };
    props = useProps({
        close: t.function(),
        getPayload: t.function(),
    });

    setup() {
        this.pos = usePos();
        this.state = proxy({
            selectedPresetId: this.pos.getOrder().preset_id.id,
            selectedDate: (this.pos.getOrder().preset_time || DateTime.now()).toFormat(
                "yyyy-MM-dd"
            ),
        });

        onWillStart(async () => {
            const order = this.pos.getOrder();
            const preset = order.preset_id;
            await this.pos.syncPresetSlotAvaibility(preset);
            if (!preset.hasAvailableSlot(this.state.selectedDate, order)) {
                const [firstAvailDate] = preset.getAvailableDates(order);
                if (firstAvailDate) {
                    this.state.selectedDate = firstAvailDate;
                }
            }
        });
    }

    getDateInfo(date) {
        return getDisplayDateInfo(date);
    }

    getSlotColor(slot, preset) {
        const isSelected = this.isSelected(slot, preset);
        const isFull = slot.isFull;

        if (!isSelected && isFull) {
            return "o_colorlist_numpad o_colorlist_color_1"; // Red
        }
        return isSelected ? "btn-primary" : "o_colorlist_numpad o_colorlist_color_10"; // Green
    }

    isSelected(slot, preset) {
        const order = this.pos.getOrder();
        return order.preset_time?.ts === slot.datetime.ts && order.preset_id?.id === preset.id;
    }

    getSlotsForDate(preset, date) {
        const slots = Object.values(preset.availabilities[date]);
        return slots.reduce((acc, slot) => {
            if (!acc[slot.periode]) {
                acc[slot.periode] = [];
            }

            acc[slot.periode].push(slot);
            return acc;
        }, {});
    }

    getPeriodName(period) {
        const periodNames = {
            morning: _t("Morning"),
            lunch: _t("Lunch"),
            afternoon: _t("Afternoon"),
        };

        return periodNames[period];
    }

    confirm(slot, preset) {
        this.props.getPayload({ slot, presetId: preset.id });
        this.props.close();
    }
}

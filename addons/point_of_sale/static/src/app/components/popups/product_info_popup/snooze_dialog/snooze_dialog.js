import { _t } from "@web/core/l10n/translation";
import { Component, proxy, useProps, t } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { serializeDateTime } from "@web/core/l10n/dates";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { ask } from "@point_of_sale/app/utils/make_awaitable_dialog";

const { DateTime } = luxon;

export class SnoozeDialog extends Component {
    static components = { Dialog };
    props = useProps({
        close: t.function(),
        values: t.object(),
    });
    static template = "point_of_sale.SnoozeDialog";

    setup() {
        this.pos = usePos();
        this.state = proxy({ duration: 1 });
    }
    select(duration) {
        this.state.duration = duration;
    }
    createSnooze() {
        const { duration } = this.state;
        const start_time = DateTime.now();
        const isIndefinite = duration === "indefinite";
        const end_time =
            duration && !isIndefinite
                ? serializeDateTime(start_time.plus({ hours: duration }))
                : null;
        this.pos.data.create("pos.snooze", [
            {
                start_time: serializeDateTime(start_time),
                end_time: end_time,
                is_indefinite: isIndefinite,
                pos_config_id: this.pos.config.id,
                ...this.props.values,
            },
        ]);
        this.props.close();
    }
    getSnoozeOptions() {
        return [
            { label: _t("1 Hour"), value: 1, id: "1hour" },
            { label: _t("4 Hours"), value: 4, id: "4hour" },
            { label: _t("Session"), value: 0, id: "session" },
            { label: _t("Indefinitely"), value: "indefinite", id: "indefinite" },
        ];
    }
    get headerTitle() {
        return _t("Make %s unavailable for:", this.props.values.type);
    }
}

// Asks to stop a snooze early and deletes it on the server when confirmed.
export async function stopSnooze(pos, snooze) {
    const confirmed = await ask(pos.dialog, {
        title: _t("Stop Snooze"),
        body: _t(
            "Do you want to stop the snooze early and make the %s available again immediately?",
            snooze.type
        ),
        confirmLabel: _t("Yes"),
        cancelLabel: _t("Cancel"),
    });
    if (confirmed) {
        pos.data.delete("pos.snooze", [snooze.id]);
    }
}

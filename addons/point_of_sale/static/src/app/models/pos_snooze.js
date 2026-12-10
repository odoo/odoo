import { registry } from "@web/core/registry";
import { Base } from "./related_models";
import { _t } from "@web/core/l10n/translation";

const { DateTime } = luxon;

export class PosSnooze extends Base {
    static pythonModel = "pos.snooze";

    isActiveAt(now = DateTime.now()) {
        return this.start_time <= now && (!this.end_time || this.end_time > now);
    }

    // Empty once the snooze is over.
    getCountdown(now = DateTime.now(), format = "hh:mm:ss") {
        if (this.is_indefinite) {
            return _t("Indefinitely");
        }
        if (!this.end_time) {
            return _t("Next session");
        }
        const diff = this.end_time.diff(now, ["hours", "minutes", "seconds"]);
        return diff.as("seconds") > 0 ? diff.toFormat(format) : "";
    }

    getLabel(now = DateTime.now()) {
        if (this.is_indefinite) {
            return _t("Snoozed - indefinitely");
        }
        if (!this.end_time) {
            return _t("Snoozed - session");
        }
        const countdown = this.getCountdown(now);
        return countdown ? _t("Snoozed - %s left", countdown) : "";
    }
}

registry.category("pos_available_models").add(PosSnooze.pythonModel, PosSnooze);

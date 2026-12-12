import { Plugin } from "@mail/convert_inline/plugin";
import { registry } from "@web/core/registry";

export class AlertPlugin extends Plugin {
    static id = "massMailingAlert";
    resources = {
        on_will_start_conversion_handlers: this.fillLegacyAlertContent.bind(this),
    };

    /**
     * Alerts saved before the template used `col` have a `col-9` text column,
     * which leaves an empty band next to the `col-auto` icon. With `col` too,
     * the `col-9` comes from a resize and is kept.
     */
    fillLegacyAlertContent() {
        this.config.reference
            .querySelectorAll(
                ".s_alert > .s_alert_icon.col-auto + .s_alert_content.col-9:not(.col)"
            )
            .forEach((el) => el.classList.replace("col-9", "col"));
    }
}

registry.category("mass-mailing-html-conversion-plugins").add(AlertPlugin.id, AlertPlugin);

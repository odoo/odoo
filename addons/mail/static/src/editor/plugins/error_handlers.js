import {
    AggregateEmailImageError,
    EmailImageError,
} from "@mail/editor/plugins/email_image_format_plugin";
import { usePlugin } from "@odoo/owl";
import { UncaughtPromiseError } from "@web/core/errors/error_plugin";
import { _t } from "@web/core/l10n/translation";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { registry } from "@web/core/registry";

/** @type {import("registries").ErrorHandler} */
export function emailImageErrorHandler({ error, originalError }) {
    if (!(error instanceof UncaughtPromiseError)) {
        return false;
    }
    if (
        originalError instanceof EmailImageError ||
        originalError instanceof AggregateEmailImageError
    ) {
        const notification = usePlugin(NotificationPlugin);
        notification.add(
            _t("Some images could not be processed. Try saving again or re-upload them."),
            {
                type: "danger",
                sticky: true,
            }
        );
        return true;
    }
    return false;
}

registry.category("error_handlers").add("emailImageErrorHandler", emailImageErrorHandler);

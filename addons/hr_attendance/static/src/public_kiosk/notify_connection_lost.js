import { _t } from "@web/core/l10n/translation";

export function notifyConnectionLost(notification) {
    notification.add(
        _t(
            "No connection. Your check-in/out was not saved. Try again when the connection is back."
        ),
        { type: "danger" }
    );
}

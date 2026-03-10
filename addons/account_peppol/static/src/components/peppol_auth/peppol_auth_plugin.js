import { BusPlugin } from "@bus/services/bus_plugin";
import { onWillDestroy, Plugin, usePlugin } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { services } from "@web/core/services";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export class PeppolAuthPlugin extends Plugin {
    #action = usePlugin(ActionPlugin);
    #bus = usePlugin(BusPlugin);

    setup() {
        const unsubscribe = this.#bus.subscribe("peppol_auth_channel", (payload) =>
            this.#onAuthResult(payload)
        );
        onWillDestroy(unsubscribe);
    }

    #onAuthResult(payload) {
        const notificationValsPerResult = {
            success: {
                "title": _t("Authentication successful"),
                "type": "success",
            },
            pending: {
                "title": _t("Verification pending"),
                "type": "success",
                "message": _t("Your details are being verified. There is nothing else to do on your end: your Peppol registration will be finalized automatically."),
            },
            canceled: {
                "title": _t("Authentication cancelled"),
                "type": "warning",
            },
            failure: {
                "title": _t("Authentication failed"),
                "type": "danger",
                "message": payload["error_message"] || "",
            },
        };
        const notificationVals = notificationValsPerResult[payload["auth_result"]] || notificationValsPerResult.failure;
        this.#action.doAction({
            type: "ir.actions.client",
            tag: "display_notification",
            params: {
                ...notificationVals,
                "next": {type: "ir.actions.act_window_close"},  // close the wizard
            },
        });
    }
}

services.add(PeppolAuthPlugin);

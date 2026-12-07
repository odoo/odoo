import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

import { owlPlugins, registries } from "@odoo/o-spreadsheet";

const { NotificationPlugin } = owlPlugins;
const { spreadsheetProvidersRegistry } = registries;

export function useSpreadsheetNotificationPlugin() {
    const dialog = useService("dialog");
    const notifications = useService("notification");

    class OdooNotificationPlugin extends NotificationPlugin {
        /**
         * Open a dialog to ask a confirmation to the user.
         *
         * @param {string} body body content to display
         * @param {Function} confirm Callback if the user press 'Confirm'
         * @param {Function} cancel Callback if the user press 'Cancel'
         */
        askConfirmation = (body, confirm, cancel) => {
            const confirmLabel = cancel ? _t("Yes") : _t("Confirm");
            const cancelLabel = cancel && _t("No");
            dialog.add(ConfirmationDialog, {
                title: _t("Odoo Spreadsheet"),
                body,
                confirm,
                cancel: cancel || (() => {}), // Must be defined to display the Cancel button
                confirmLabel,
                cancelLabel,
            });
        };

        /**
         * Adds a notification to display to the user
         * @param {{text: string, type: string, sticky: boolean }} notification
         */
        notifyUser = (notification) => {
            notifications.add(notification.text, {
                type: notification.type,
                sticky: notification.sticky,
            });
        };

        /**
         * Open a dialog to display an error message to the user.
         *
         * @param {string} body Content to display
         * @param {function} callBack Callback function to be executed when the dialog is closed
         */
        raiseError = (body, callBack) => {
            dialog.add(
                ConfirmationDialog,
                {
                    title: _t("Odoo Spreadsheet"),
                    body,
                },
                {
                    onClose: callBack,
                }
            );
        };
    }

    spreadsheetProvidersRegistry.replace(OdooNotificationPlugin.id, OdooNotificationPlugin);
}

/** @odoo-module **/

import { markup, usePlugin } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { ORM } from "@web/core/orm_plugin";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { htmlJoin } from "@web/core/utils/html";

registry.category("actions").add("departure_conflict_dialog", async (actionDescr) => {
    const { title, message, links = [], employee_id, version_id } = actionDescr.params || {};
    const orm = usePlugin(ORM);
    const dialog = useService("dialog");
    const action = useService("action");

    return new Promise((resolve) => {
        dialog.add(ConfirmationDialog, {
            title: title,
            body: htmlJoin([
                message,
                ...links.map(
                    (link) =>
                        markup`<a class="d-block mt-2" href="${link.url}" target="_blank">${link.label}</a>`
                ),
            ]),
            confirmLabel: _t("Cancel Departure"),
            cancelLabel: _t("Discard"),
            confirm: async () => {
                await orm.call("hr.employee", "action_cancel_departure", [employee_id], {
                    context: { version_id },
                });
                await action.doAction({
                    type: "ir.actions.client",
                    tag: "soft_reload",
                });
                resolve();
            },
            cancel: () => resolve(),
        });
    });
});

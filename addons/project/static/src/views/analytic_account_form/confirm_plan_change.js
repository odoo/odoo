import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";

/**
 * Ask for a confirmation if moving the accounts to the given plan has consequences for the projects
 * using them.
 *
 * @param {Object} services
 * @param {import("@web/core/orm_service").ORM} services.orm
 * @param {Object} services.dialog
 * @param {number[]} accountIds
 * @param {number} planId
 * @returns {Promise<boolean>} whether the accounts can be moved
 */
export async function confirmPlanChange({ orm, dialog }, accountIds, planId) {
    const warning = await orm.call("account.analytic.account", "get_plan_change_warning", [
        accountIds,
        planId,
    ]);
    if (!warning) {
        return true;
    }
    return new Promise((resolve) => {
        dialog.add(ConfirmationDialog, {
            title: _t("Confirmation Required"),
            body: warning,
            confirm: () => resolve(true),
            confirmLabel: _t("Confirm"),
            cancel: () => resolve(false),
            cancelLabel: _t("Discard"),
        });
    });
}

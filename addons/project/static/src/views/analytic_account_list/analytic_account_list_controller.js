import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { ListController } from "@web/views/list/list_controller";
import { confirmPlanChange } from "../analytic_account_form/confirm_plan_change";

export class AnalyticAccountListController extends ListController {
    async onWillSaveMulti(editedRecord, changes, validSelectedRecords) {
        const canProceed = await super.onWillSaveMulti(...arguments);
        if (canProceed === false || !changes.plan_id || !validSelectedRecords.length) {
            return canProceed;
        }
        const services = { orm: this.model.orm, dialog: this.dialogService };
        const accountIds = validSelectedRecords.map((record) => record.resId);
        const confirmed = await confirmPlanChange(services, accountIds, changes.plan_id);
        if (!confirmed) {
            if (this.editedRecord) {
                this.model.root.leaveEditMode({ discard: true });
            } else {
                editedRecord.discard();
            }
        }
        return confirmed;
    }

    getStaticActionMenuItems() {
        const menuItems = super.getStaticActionMenuItems();
        const accountsWithProjects = this.model.root.selection.filter(
            (record) => record.data.project_count
        );
        if (accountsWithProjects.length) {
            const defaultArchiveCallback = menuItems.archive.callback;
            menuItems.archive.callback = async () => {
                const projects = await this.model.orm.searchRead(
                    "project.project",
                    [["account_id", "in", accountsWithProjects.map((record) => record.resId)]],
                    ["account_id"]
                );
                if (!projects.length) {
                    return defaultArchiveCallback();
                }
                const accountIds = new Set(projects.map((project) => project.account_id[0]));
                this.dialogService.add(ConfirmationDialog, {
                    ...this.archiveDialogProps,
                    body: _t(
                        "Some of the selected analytic accounts are associated with a project:\n%(accountList)s\n\nArchiving these accounts will remove the option to log timesheets for their respective projects.\n\nAre you sure you want to proceed?",
                        {
                            accountList: accountsWithProjects
                                .filter((record) => accountIds.has(record.resId))
                                .map((record) => `\t- ${record.data.name}`)
                                .join("\n"),
                        }
                    ),
                    confirmLabel: _t("Archive Accounts"),
                    cancelLabel: _t("Discard"),
                });
            };
        }
        return menuItems;
    }
}

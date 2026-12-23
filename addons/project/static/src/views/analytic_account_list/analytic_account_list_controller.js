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

    get archiveDialogProps() {
        let dialogProps = super.archiveDialogProps;
        const selectedRecords = this.model.root.selection;

        if (selectedRecords.length) {
            const analyticAccountWithProjects = selectedRecords
                .filter((record) => record.data.project_count)
                .map((record) => record.data.name);
            if (analyticAccountWithProjects.length) {
                dialogProps = {
                    ...dialogProps,
                    body: _t(
                        "Some of the selected analytic accounts are associated with a project:\n%(accountList)s\n\nArchiving these accounts will remove the option to log timesheets for their respective projects.\n\nAre you sure you want to proceed?",
                        {
                            accountList: analyticAccountWithProjects
                                .map((name) => `\t- ${name}`)
                                .join("\n"),
                        }
                    ),
                    confirmLabel: _t("Archive Accounts"),
                    cancelLabel: _t("Discard"),
                };
            }
        }
        return dialogProps;
    }
}

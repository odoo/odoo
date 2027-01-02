import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { serializeDate } from "@web/core/l10n/dates";
import { formView } from "@web/views/form/form_view";
import { FormController } from "@web/views/form/form_controller";
import { FormRenderer } from "@web/views/form/form_renderer";
import { ContractEndDialog } from "@hr/components/contract_end_dialog/contract_end_dialog";
import { VersionUpdateDialog } from "@hr/components/version_update_dialog/version_update_dialog";

export class EmployeeFormController extends FormController {
    setup() {
        super.setup();
        this.dialogService = useService("dialog");
        this.orm = useService("orm");
        // the version update chosen in the dialog, done once the employee is saved
        this.pendingVersionUpdate = null;
        this.pendingNewContract = null;
    }

    /**
     * Return a dialog asking how the version updates are applied
     */
    _getVersionUpdateDialogClass(_record) {
        return VersionUpdateDialog;
    }

    async onRecordChanged(record, changes) {
        super.onRecordChanged(...arguments);
        if (!("contract_date_end" in changes)) {
            return;
        }
        const contractDateEnd = record.data.contract_date_end;
        const previousContractDateEnd = record._values?.contract_date_end;
        const bypassContractEndDialog =
            // a new contract is being encoded: its end date is not a change of the current contract
            record._values?.contract_date_start !== record.data.contract_date_start ||
            previousContractDateEnd === contractDateEnd ||
            !contractDateEnd ||
            record.data.departure_id ||
            record._skipContractEndDialog;
        if (bypassContractEndDialog) {
            return;
        }
        // Ask as soon as the end date is changed, without waiting for the save (autosave would be
        // blocked by the dialog). The result is applied once this hook returns, as it updates and
        // saves the record.
        const result = await new Promise((resolve) => {
            this.dialogService.add(ContractEndDialog, { record }, { onClose: resolve });
        });
        setTimeout(() =>
            this._applyContractEndDialogResult(record, result, previousContractDateEnd)
        );
    }

    _getVersionChanges(record, changes) {
        const contractFields = ["contract_date_start", "contract_date_end"];
        return Object.fromEntries(
            Object.entries(changes).filter(
                ([fieldName]) =>
                    record.fields[fieldName]?.related?.startsWith("version_id.") &&
                    !contractFields.includes(fieldName)
            )
        );
    }

    /**
     * Return whether the changes of an existing employee update its version or not
     */
    _hasVersionUpdate(record, changes) {
        return Boolean(
            record.resId &&
            record.resModel === "hr.employee" &&
            record._values.version_id?.id &&
            Object.keys(this._getVersionChanges(record, changes)).length
        );
    }

    async beforeUnload(ev) {
        // closing the page can't wait for the dialog asking how to apply the version changes:
        // the urgent save would write them on the current version and the browser asks to stay instead
        const record = this.model.root;
        if (record) {
            this.model._urgentSave = true;
            this.model.bus.trigger("WILL_SAVE_URGENTLY");
            if (record.dirty && this._hasVersionUpdate(record, record._getChanges())) {
                this.model._urgentSave = false;
                ev.preventDefault();
                ev.returnValue = "Unsaved changes";
                return;
            }
        }
        return super.beforeUnload(ev);
    }

    async onWillSaveRecord(record, changes) {
        this.pendingVersionUpdate = null;
        if (!this._hasVersionUpdate(record, changes)) {
            return true;
        }
        const versionId = record._values.version_id.id;
        const versionChanges = this._getVersionChanges(record, changes);

        const update_info = await this.orm.call("hr.version", "get_version_update_info", [
            [versionId],
            versionChanges,
        ]);
        if (!update_info) {
            return true;
        }

        const choice = await new Promise((resolve) => {
            this.dialogService.add(
                this._getVersionUpdateDialogClass(record),
                {
                    info: update_info,
                    record,
                    changes,
                    confirm: resolve,
                },
                { onClose: () => resolve(null) }
            );
        });
        const canSave =
            choice &&
            (await this._applyVersionUpdateChoice(record, changes, versionId, update_info, choice));

        if (!canSave) {
            record._discard();
            return false;
        }
        return true;
    }

    async _applyVersionUpdateChoice(record, changes, versionId, updateInfo, choice) {
        switch (choice.mode) {
            // write the updates on the current version only, with the save
            case "current":
                return true;

            // write the updates on the current version & the next versions also
            case "next_versions": {
                const versionChanges = updateInfo.version_changes;
                this.pendingVersionUpdate = async () => {
                    await this.orm.write(
                        "hr.version",
                        [versionId, ...updateInfo.next_version_ids],
                        versionChanges
                    );
                    return versionId;
                };
                this._removeChanges(changes, Object.keys(versionChanges));
                return true;
            }

            // create a new version from the chosen date with the version changes then open it
            case "new_version": {
                // All the version changes go to the new version,
                // except the contract dates, they are shared by the versions of the contract
                const versionChanges = this._getVersionChanges(record, changes);
                // a copy of the version in effect on that date, with the version changes
                this.pendingVersionUpdate = () =>
                    this.orm.call("hr.version", "create_version_from_update", [
                        [versionId],
                        choice.date,
                        versionChanges,
                    ]);
                this._removeChanges(changes, Object.keys(versionChanges));
                return true;
            }
        }
        return true;
    }

    _removeChanges(changes, fieldNames) {
        for (const fieldName of fieldNames) {
            delete changes[fieldName];
        }
    }

    async onRecordSaved(record, changes) {
        await super.onRecordSaved(record, changes);

        if (this.pendingVersionUpdate) {
            const versionUpdate = this.pendingVersionUpdate;
            this.pendingVersionUpdate = null;
            const version_id = await versionUpdate();
            await record.model.load({
                context: {
                    ...record.model.env.searchModel.context,
                    version_id,
                },
            });
        }

        if (this.pendingNewContract) {
            const version_id = await this.orm.call("hr.employee", "create_version", [
                record.resId,
                this.pendingNewContract,
            ]);
            this.pendingNewContract = null;

            await record.model.load({
                context: {
                    ...record.model.env.searchModel.context,
                    version_id,
                },
            });
        }
    }

    async _applyContractEndDialogResult(record, result, previousContractDateEnd) {
        record._skipContractEndDialog = true;
        try {
            if (!result?.reason || result.reason === "discard") {
                await record.update({ contract_date_end: previousContractDateEnd || false });
                return;
            }
            // the end date may have been corrected in the dialog
            const contractDateEnd = result.date || record.data.contract_date_end;
            await record.update({
                contract_date_end: contractDateEnd,
                ...(result.reason === "correction" ? { fixed_term: true } : {}),
            });
            if (result.reason === "new_contract") {
                const newContractDateStart = contractDateEnd.plus({ days: 1 });
                const newContractDateEnd =
                    previousContractDateEnd && contractDateEnd < previousContractDateEnd
                        ? previousContractDateEnd
                        : false;
                this.pendingNewContract = {
                    date_version: serializeDate(newContractDateStart),
                    contract_date_start: serializeDate(newContractDateStart),
                    contract_date_end: newContractDateEnd
                        ? serializeDate(newContractDateEnd)
                        : false,
                    contract_template_id: result.contractTemplateId,
                };
            }
            await record.save();
            if (result.reason === "end_collaboration") {
                this.actionService.doAction(result.action, {
                    onClose: async () => {
                        await record.model.load();
                    },
                });
            }
        } finally {
            record._skipContractEndDialog = false;
        }
    }
}

export class EmployeeFormRenderer extends FormRenderer {}

registry.category("views").add("hr_employee_form", {
    ...formView,
    Controller: EmployeeFormController,
    Renderer: EmployeeFormRenderer,
});

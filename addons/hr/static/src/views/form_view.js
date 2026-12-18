import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { serializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { omit } from "@web/core/utils/objects";
import { formView } from "@web/views/form/form_view";
import { FormController } from "@web/views/form/form_controller";
import { FormRenderer } from "@web/views/form/form_renderer";
import { ContractEndDialog } from "@hr/components/contract_end_dialog/contract_end_dialog";
import { MultiVersionUpdateConfirmationDialog } from "./form/multi_version_update_confirmation_dialog";

export class EmployeeFormController extends FormController {
    setup() {
        super.setup();
        this.dialogService = useService("dialog");
        this.orm = useService('orm');
        this.pendingNewContract = null;
    }

    async onWillSaveRecord(record, changes) {
        // "Change all" may have been chosen for a previous save that failed
        this._clearMultiUpdateContext(record);

        const contractDateStart = record.data.contract_date_start;
        const contractDateEnd = record.data.contract_date_end;
        const previousContractDateStart = record._values?.contract_date_start;
        const previousContractDateEnd = record._values?.contract_date_end;
        const hasDeparture = record.data.departure_id;

        const bypassContractEndDialog =
            previousContractDateStart !== contractDateStart
            || previousContractDateEnd === contractDateEnd
            || !contractDateEnd
            || hasDeparture
            || record._skipContractEndDialog;

        // Only run the logic if it's not an employee creation but an update
        // and if it's only directly on the employee form not in a popup for another model
        if (Boolean(record._config.resId) && record._config.resModel == "hr.employee") {
            // We extract the versions of the employee so that we can check if we're on the last one chronologically
            let ver_ids = await this.orm.read('hr.employee', [record.resId], ['version_ids']);
            ver_ids = ver_ids[0].version_ids;

            // We need to differentiate the fields that are related to the version from those that are only related to the employee, also the contract date limits and the yearly cost should never be copied to different versions
            const version_changes = Object.fromEntries(
                Object.entries(changes).filter(([key]) => (record.fields[key].related?.includes('version_id') && !(['contract_date_start', 'contract_date_end', 'final_yearly_costs'].includes(record.fields[key].name))))
            );

            // If we have version-related changes and we are not on the last version
            if ((Object.keys(version_changes).length > 0) && record._values.version_id.id !== ver_ids.at(-1)) {

                let version_changes_to_display = await this.orm.call("hr.employee",
                    "get_multi_version_changes",
                    [record._config.resId],
                    {
                        'version_changes': version_changes,
                        // old values must be read on the version being edited, not the current one
                        context: { version_id: record._values.version_id.id },
                    }
                )
                // Nothing to ask if there is no real change, e.g. a field set back to its old value
                const hasChanges = version_changes_to_display.length > 0;
                const proceed = !hasChanges || await new Promise((resolve) => {
                    this.dialogService.add(MultiVersionUpdateConfirmationDialog, {
                        title: _t("Apply changes to next versions?"),
                        version_changes: version_changes_to_display,
                        cancel: () => resolve(false),
                        change_current: () => resolve(true),
                        change_multi: () => {
                            // The save changes the next versions too, so that nothing is changed if it fails
                            this.model._updateConfig(record.config, {
                                context: {
                                    ...record.config.context,
                                    multi_update_version_ids: ver_ids.slice(ver_ids.indexOf(record._values.version_id.id)),
                                    multi_update_field_names: Object.keys(version_changes),
                                },
                            }, { reload: false });
                            resolve(true);
                        },
                    }, {
                        onClose: () => resolve(false),
                    });
                });
                if (!proceed) return false;
            }
        }
        if (!bypassContractEndDialog) {
            return new Promise((resolve) => {
                this.dialogService.add(ContractEndDialog, {
                    record: record,
                }, {
                    onClose: (result) => {
                        switch (result?.reason) {
                            case "correction":
                                changes.fixed_term = true;
                                break;
                            case "end_collaboration":
                                this.actionService.doAction(result.action, {
                                    onClose: async () => {
                                        await record.model.load();
                                    },
                                });
                                break;
                            case "new_contract": {
                                const newContractDateStart = contractDateEnd.plus({ days: 1 });
                                let newContractDateEnd = false;
                                if (previousContractDateEnd && contractDateEnd < previousContractDateEnd) {
                                    newContractDateEnd = previousContractDateEnd;
                                }
                                this.pendingNewContract = {
                                    date_version: serializeDate(newContractDateStart),
                                    contract_date_start: serializeDate(newContractDateStart),
                                    contract_date_end: newContractDateEnd ? serializeDate(newContractDateEnd) : false,
                                    contract_template_id: result.contractTemplateId,
                                };
                                break;
                            }
                            case "discard":
                            default: {
                                changes.contract_date_end = previousContractDateEnd ? serializeDate(previousContractDateEnd) : false;
                                break;
                            }
                        }
                        resolve(true);
                    },
                });
            });
        }

        return true;
    }

    async beforeUnload(ev) {
        if (this.model.root) {
            // Closing the page saves without asking which versions to change: only change the edited one
            this._clearMultiUpdateContext(this.model.root);
        }
        return super.beforeUnload(ev);
    }

    _clearMultiUpdateContext(record) {
        if (record.config?.context?.multi_update_version_ids) {
            record.model._updateConfig(record.config, {
                context: omit(record.config.context, "multi_update_version_ids", "multi_update_field_names"),
            }, { reload: false });
        }
    }

    async onRecordSaved(record, changes) {
        await super.onRecordSaved(record, changes);
        this._clearMultiUpdateContext(record);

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
}

export class EmployeeFormRenderer extends FormRenderer {}

registry.category("views").add("hr_employee_form", {
    ...formView,
    Controller: EmployeeFormController,
    Renderer: EmployeeFormRenderer,
});

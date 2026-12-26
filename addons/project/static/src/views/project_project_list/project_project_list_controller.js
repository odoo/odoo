import { ListController } from "@web/views/list/list_controller";
import { onWillStart } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";

import { ProjectTemplateDropdown } from "../components/project_template_dropdown";

export class ProjectListController extends ListController {
    static components = {
        ...ListController.components,
        ProjectTemplateDropdown,
    };

    setup() {
        super.setup();
        onWillStart(async () => {
            this.isProjectManager = await user.hasGroup('project.group_project_manager');
        });
    }

    get isManagerForSelection() {
        if (this.isProjectManager) {
            return true;
        }
        return this.model.root.selection.some((record) => record.data.is_user_project_manager);
    }

    getStaticActionMenuItems() {
        const actionMenuItems = super.getStaticActionMenuItems(...arguments);
        if (!this.isProjectManager) {
            delete actionMenuItems.duplicate;
            if (actionMenuItems.archive.isAvailable) {
                actionMenuItems.archive.isAvailable = () => this.archiveEnabled && this.isManagerForSelection;
            }
            if (actionMenuItems.unarchive.isAvailable) {
                actionMenuItems.unarchive.isAvailable = () => this.archiveEnabled && this.isManagerForSelection;
                actionMenuItems.unarchive.callback = () => {
                    const dialogProps = this._getPartialArchiveDialogProps(false);
                    if (!dialogProps) {
                        return this.model.root.toggleArchiveWithConfirmation(false);
                    }
                    this.dialogService.add(ConfirmationDialog, dialogProps);
                };
            }
        }
        return actionMenuItems;
    }

    _getPartialArchiveDialogProps(archive) {
        const { selection } = this.model.root;
        const skipped = selection.filter((record) => !record.data.is_user_project_manager);
        if (this.isProjectManager || (!skipped.length)) {
            return null;
        }
        const body = [];
        if (skipped.length) {
            const values = {
                count: selection.length - skipped.length,
                total: selection.length,
                action: archive ? _t("archived") : _t("unarchived"),
                names: skipped.map((record) => `\t- ${record.data.name}`).join("\n"),
            };
            body.push(_t("Only %(count)s of the %(total)s selected projects will be %(action)s. You are not the manager of:\n%(names)s", values));
        }
        return {
            body: body.join("\n\n"),
            confirmLabel: archive ? _t("Archive") : _t("Unarchive"),
            cancel: () => {},
            confirm: async () => {
                await this.model.root.selectDomain(false);
                for (const record of skipped) {
                    await record.toggleSelection(false);
                }
                await (archive ? this.model.root.archive(true) : this.model.root.unarchive(true));
            },
        };
    }

    /**
     * @override
     */
    get archiveDialogProps() {
        return this._getPartialArchiveDialogProps(true) || super.archiveDialogProps;
    }
};

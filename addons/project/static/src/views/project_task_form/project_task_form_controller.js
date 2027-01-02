import { _t } from "@web/core/l10n/translation";
import { useService } from '@web/core/utils/hooks';
import { onMounted, useProps, t } from "@odoo/owl";
import { formControllerProps } from "@web/views/form/form_controller";
import { FormControllerWithHTMLExpander } from '@resource/views/form_with_html_expander/form_controller_with_html_expander';

import { ProjectTaskTemplateDropdown } from "../components/project_task_template_dropdown";
import { openVersionHistoryDialog } from "@project/utils/version_history";

export const subTaskDeleteConfirmationMessage = _t(
    `Deleting a task will also delete its associated sub-tasks. \
If you wish to preserve the sub-tasks, make sure to unlink them from their parent task beforehand.

Are you sure you want to proceed?`
);

export class ProjectTaskFormController extends FormControllerWithHTMLExpander {
    static components = {
        ...FormControllerWithHTMLExpander.components,
        ProjectTaskTemplateDropdown,
    };

    props = useProps({
        ...formControllerProps,
        focusTitle: t.boolean().optional(false),
    });

    setup() {
        super.setup();
        this.notifications = useService("notification");

        if (this.props.focusTitle) {
            onMounted(() => this.rootRef().querySelector("#name_0")?.focus());
        }
    }

    /**
     * @override
     */
    getStaticActionMenuItems() {
        return {
            ...super.getStaticActionMenuItems(),
            openHistoryDialog: {
                sequence: 15,
                icon: "history",
                description: _t("Version History"),
                callback: () => this.openHistoryDialog(),
            },
        };
    }

    get deleteConfirmationDialogProps() {
        const deleteConfirmationDialogProps = super.deleteConfirmationDialogProps;
        if (!this.model.root.data.subtask_count) {
            return deleteConfirmationDialogProps;
        }
        return {
            ...deleteConfirmationDialogProps,
            body: subTaskDeleteConfirmationMessage,
        }
    }

    openHistoryDialog() {
        openVersionHistoryDialog({
            record: this.model.root,
            dialog: this.dialogService,
            notification: this.notifications,
            title: _t("Task Description History"),
            noHistoryMessage: _t(
                "The task description lacks any past content that could be restored at the moment."
            ),
            emptyContentMessage: _t("The task description was empty at the time."),
        });
    }
}

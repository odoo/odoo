import { Component, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";
import { NewFromTemplateDropdown } from "@web/views/view_components/new_from_template_dropdown";

export class ProjectTaskTemplateDropdown extends Component {
    static template = "project.TemplateDropdown";
    static components = {
        NewFromTemplateDropdown,
    };

    props = useProps({
        newButtonClasses: t.string().optional(),
        availableOffline: t.boolean().optional(false),
        onCreate: t.function(),
        // Can be a number, false (in to-do) or undefined
        projectId: t.or([t.number(), t.boolean()]).optional(false),
        context: t.object(),
        getAdditionalContext: t.function().optional(),
    });

    setup() {
        this.action = useService("action");
        this.orm = useService("orm");
        this.addDialog = useOwnedDialogs();
        this.displayTasksLimit = 10;
    }

    loadTaskTemplates(cachedOrm) {
        if (!this.props.projectId) {
            return [];
        }
        return cachedOrm.call("project.project", "get_template_tasks", [this.props.projectId]);
    }

    async createTaskFromTemplate(templateId) {
        const context = { ...this.props.context };
        if (this.props.getAdditionalContext) {
            Object.assign(context, this.props.getAdditionalContext());
        }
        this.action.switchView("form", {
            resId: await this.orm.call(
                "project.task",
                "action_create_from_template",
                [templateId],
                {
                    context: context,
                }
            ),
            focusTitle: true,
        });
    }

    onClickViewMore() {
        this.addDialog(SelectCreateDialog, {
            title: _t("Tasks Templates"),
            noCreate: true,
            multiSelect: false,
            resModel: "project.task",
            context: {
                list_view_ref: "project.project_task_view_tree_base",
            },
            domain: [
                ["project_id", "in", [this.props.projectId, false]],
                ["is_template", "=", true],
            ],
            onSelected: ([taskTemplateId]) => {
                this.createTaskFromTemplate(taskTemplateId);
            },
        });
    }
}

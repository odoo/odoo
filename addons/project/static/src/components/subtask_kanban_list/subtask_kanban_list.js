import { Component, computed, proxy, t, untrack, useProps } from "@odoo/owl";

import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";

import { Field, getPropertyFieldInfo } from "@web/views/fields/field";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { SubtaskCreate } from "./subtask_kanban_create/subtask_kanban_create";
import { isClosedState } from "../../utils/project_utils";

export class SubtaskKanbanList extends Component {
    static components = {
        Field,
        SubtaskCreate,
    };
    props = useProps({
        ...standardWidgetProps,
        isReadonly: t.boolean().optional(),
    });
    static template = "project.SubtaskKanbanList";

    setup() {
        this.actionService = useService("action");
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.isClosedState = isClosedState;
        this.subtaskCreate = proxy({
            open: false,
            name: "",
        });
        this.subtasks = computed(() => this.props.record.data.child_ids);
        // Ids of the sub-tasks that were open when the parent task was last
        // loaded. Each load creates a new child_ids list, which is the only
        // dependency: `records` and states are read untracked, so a sub-task
        // closed from the card stays visible (greyed out) until the next load.
        this.openSubtaskIds = computed(() => {
            const subtasks = this.subtasks();
            return untrack(
                () =>
                    new Set(
                        subtasks.records
                            .filter((subtask) => !this.isClosedState(subtask.data.state))
                            .map((subtask) => subtask.resId)
                    )
            );
        });
        this.displayedSubtasks = computed(() =>
            this.subtasks().records.filter((subtask) => this.openSubtaskIds().has(subtask.resId))
        );
    }

    get fieldInfo() {
        return {
            state: {
                ...getPropertyFieldInfo({
                    name: "state",
                    type: "selection",
                    widget: "project_task_state_selection",
                }),
                viewType: "card",
            },
        };
    }

    async goToSubtask(subtask_id) {
        return this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: this.subtasks().resModel,
            res_id: subtask_id,
            views: [[false, "form"]],
            target: "current",
            context: {
                active_id: subtask_id,
            },
        });
    }

    async onSubTaskCreated(ev) {
        this.subtaskCreate.open = true;
    }

    async _onBlur() {
        this.subtaskCreate.open = false;
    }

    async _onSubtaskCreateNameChanged(name) {
        if (name.trim() === "") {
            this.notification.add(_t("Invalid Display Name"), {
                type: "danger",
            });
        } else {
            const sequences = this.subtasks().records.map(r => r.data.sequence);
            const nextSequence = (sequences.length ? Math.max(...sequences) : 0) + 1;

            await this.orm.create("project.task", [{
                display_name: name,
                parent_id: this.props.record.resId,
                project_id: this.props.record.data.project_id.id,
                user_ids: this.props.record.data.user_ids.resIds,
                sequence: nextSequence,
            }]);
            this.subtaskCreate.open = false;
            this.subtaskCreate.name = "";
            this.props.record.load();
        }
    }
}

const subtaskKanbanList = {
    component: SubtaskKanbanList,
};

registry.category("view_widgets").add("subtask_kanban_list", subtaskKanbanList);

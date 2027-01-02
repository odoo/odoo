import { registry } from "@web/core/registry";
import { EventTemplateDropdown } from "./components/template_dropdown";
import { kanbanView } from "@web/views/kanban/kanban_view";

export const eventTemplateKanbanView = {
    ...kanbanView,
    Controller: class extends kanbanView.Controller {
        static components = {
            ...kanbanView.Controller.components,
            EventTemplateDropdown,
        };
    },
    buttonTemplate: "event.EventTemplateKanbanView.Buttons",
};

registry.category("views").add("event_template_kanban", eventTemplateKanbanView);

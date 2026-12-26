import { registry } from "@web/core/registry";
import { EventTemplateDropdown } from "./components/template_dropdown";
import { listView } from "@web/views/list/list_view";

export const eventTemplateListView = {
    ...listView,
    Controller: class extends listView.Controller {
        static components = {
            ...listView.Controller.components,
            EventTemplateDropdown,
        };
    },
    buttonTemplate: "event.EventTemplateListView.Buttons",
};

registry.category("views").add("event_template_list", eventTemplateListView);

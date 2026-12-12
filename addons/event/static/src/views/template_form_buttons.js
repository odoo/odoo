import { registry } from "@web/core/registry";
import { EventTemplateDropdown } from "./components/template_dropdown";
import { formView } from "@web/views/form/form_view";

export const eventTemplateFormView = {
    ...formView,
    Controller: class extends formView.Controller {
        static components = {
            ...formView.Controller.components,
            EventTemplateDropdown,
        };
    },
    buttonTemplate: "event.EventTemplateFormView.Buttons",
};

registry.category("views").add("event_template_form", eventTemplateFormView);

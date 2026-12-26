import { registry } from "@web/core/registry";
import { stepUtils } from "@web_tour/tour_utils";

registry.category("web_tour.tours").add("hr_holidays_accrual_rule_tour", {
    steps: () => [
        stepUtils.showAppsMenuItem(),
        {
            trigger: ".o_app[data-menu-xmlid='hr_holidays.menu_hr_holidays_root']",
            run: "click",
        },
        {
            trigger: ".o-dropdown[data-menu-xmlid='hr_holidays.menu_hr_holidays_configuration']",
            run: "click",
        },
        {
            trigger: ".o-dropdown-item[data-menu-xmlid='hr_holidays.hr_leave_accrual_rule_menu']",
            run: "click",
        },
        {
            trigger: ".o_list_button_add",
            run: "click",
        },
        {
            trigger: ".o_field_widget[name='name'] input",
            run: "edit UI Monthly Accrual",
        },
        {
            trigger: ".o_field_widget[name='added_value'] input",
            run: "edit 1.5",
        },
        {
            trigger: ".o_field_widget[name='work_entry_type_id'] input",
            run: "edit Accrual Tour Time Off",
        },
        {
            trigger: ".o-autocomplete--dropdown-item:contains('Accrual Tour Time Off')",
            run: "click",
        },
        {
            trigger: ".o_field_widget[name='employee_domain'] button:contains('New Rule')",
            run: "click",
        },
        {
            trigger: ".o_field_widget[name='employee_domain'] .o_model_field_selector",
            run: "click",
        },
        {
            trigger: ".o_model_field_selector_popover input",
            run: "edit Seniority (Years)",
        },
        {
            trigger:
                ".o_model_field_selector_popover [data-name='seniority_years'] .o_model_field_selector_popover_item_name",
            run: "click",
        },
        {
            trigger:
                ".o_field_widget[name='employee_domain'] select:has(option:contains('greater than'))",
            run: "selectByLabel greater than",
        },
        {
            trigger: ".o_field_widget[name='employee_domain'] .o_tree_editor_editor input",
            run: "edit 1",
        },
        {
            trigger:
                ".o_field_widget[name='employee_domain'] .o_domain_show_selection_button:contains('record(s)')",
        },
        ...stepUtils.saveForm(),
        {
            trigger: ".o_form_status_indicator:not(.o_form_status_indicator_dirty)",
        },
    ],
});

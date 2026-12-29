import { registry } from "@web/core/registry";
import { stepUtils } from "@web_tour/tour_utils";

registry.category("web_tour.tours").add("hr_employee_flow_tour", {
    steps: () => [
        stepUtils.showAppsMenuItem(),
        {
            content: "Open Employees app",
            trigger: ".o_app[data-menu-xmlid='hr.menu_hr_root']",
            run: "click",
        },
        {
            content: "Open skill type menu",
            trigger: "[data-menu-xmlid='hr.menu_human_resources_configuration']",
            run: "click",
        },
        {
            content: "Open skill type menu",
            trigger: "[data-menu-xmlid='hr.hr_skill_type_menu']",
            run: "click",
        },
        {
            content: "Create a skill type",
            trigger: ".o_list_button_add",
            run: "click",
        },
        {
            content: "Write skill type name",
            trigger: ".o_field_widget[name='name'] input",
            run: "edit Cooking Skill",
        },
        {
            trigger: "div[name=skill_ids] .o_field_x2many_list_row_add button",
            run: "click",
        },
        {
            trigger: "div[name=skill_ids] div[name=name] input",
            run: "edit Macaroon",
        },
        {
            trigger: "div[name=skill_level_ids] .o_field_x2many_list_row_add button",
            run: "click",
        },
        {
            trigger: "div[name=skill_level_ids] div[name=name] input",
            run: "edit Beginner",
        },
        {
            trigger: "div[name=skill_level_ids] div[name=default_level] input[type='checkbox']",
            run: "click",
        },
        {
            trigger: "div[name=skill_level_ids] .o_field_x2many_list_row_add button",
            run: "click",
        },
        {
            trigger: "tr:nth-child(2).o_selected_row div[name=name] input",
            run: "edit Intermediate",
        },
        {
            trigger: "tr:nth-child(2).o_selected_row [name=default_level] input[type='checkbox']",
            run: "click",
        },
        {
            trigger: "div[name=skill_level_ids] .o_field_x2many_list_row_add button",
            run: "click",
        },
        {
            trigger: "tr:nth-child(3).o_selected_row div[name=name] input",
            run: "edit Expert",
        },
        {
            trigger: "tr:nth-child(3).o_selected_row [name=default_level] input[type='checkbox']",
            run: "click",
        },
        {
            trigger: "tr:nth-child(1) [name=default_level] input[type='checkbox']",
            run: "click",
        },
        {
            trigger:
                "[name=skill_level_ids]:has(tr:nth-child(1) [name=default_level] input:checked):not(:has(tr:nth-child(2) [name=default_level] input:checked)):not(:has(tr:nth-child(3) [name=default_level] input:checked))",
        },
        {
            trigger: "tr:nth-child(2) [name=default_level] input[type='checkbox']",
            run: "click",
        },
        {
            trigger:
                "[name=skill_level_ids]:has(tr:nth-child(2) [name=default_level] input:checked):not(:has(tr:nth-child(1) [name=default_level] input:checked)):not(:has(tr:nth-child(3) [name=default_level] input:checked))",
        },
        ...stepUtils.saveForm(),
        {
            content: "Open Management menu",
            trigger: '[data-menu-xmlid="hr.menu_hr_employee_payroll"]',
            run: "click",
        },
        {
            content: "Create a new employee",
            trigger: ".o-kanban-button-new",
            run: "click",
        },
        {
            content: "Pick a name",
            trigger: ".o_field_widget[name='name'] input",
            run: "edit Jony McHallyFace",
        },
        {
            content: "Save",
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            content: "Add Experience",
            trigger: ".nav-link:contains('Resume')",
            run: "click",
        },
        {
            content: "Add a new Resume experience",
            trigger: ".o_field_resume_one2many button.btn-secondary",
            run: "click",
        },
        {
            content: "Enter some company name",
            trigger:
                ".modal:contains(new resume line) .modal-body .o_field_widget[name='name'] input",
            run: "edit Mamie Rock",
        },
        {
            trigger: ".modal:contains(new resume line) .o_field_widget[name='date_start'] button",
            content: "open date picker",
            run: "click",
        },
        {
            content: "Set start date",
            trigger: ".modal:contains(new resume line) .o_field_widget[name='date_start'] input",
            run: "edit 12/05/2017",
        },
        {
            content: "Give some description",
            trigger: `.modal:contains(new resume line) .o_field_html[name='description'] div.o-paragraph`,
            run: "editor Sang some songs and played some music",
        },
        {
            content: "Save it",
            trigger: ".modal:contains(new resume line) .o_form_button_save:contains(save)",
            run: "click",
        },
        {
            trigger: "body:not(:has(.modal:contains(new resume line)))",
        },
        {
            content: "Edit newly created experience",
            trigger: ".o_resume_line_title:contains(Mamie Rock)",
            run: "click",
        },
        {
            content: "Change type",
            trigger:
                ".modal:contains(new resume line) .o_field_widget[name='line_type_id'] .o_selection_badge:contains(Other Experience)",
            run: "click",
        },
        {
            content: "Save experience change",
            trigger: ".modal:contains(new resume line) .o_form_button_save:contains(save)",
            run: "click",
        },
        {
            trigger: "body:not(:has(.modal:contains(new resume line)))",
        },
        {
            content: "Add a new Skill",
            trigger: ".o_field_skills_one2many button:contains('Pick a skill from the list')",
            run: "click",
        },
        {
            content: "Select Music",
            trigger: ".o_field_widget[name='skill_type_id'] span:contains('Best Music')",
            run: "click",
        },
        {
            content: "Choose the song",
            trigger: ".o_field_widget[name='skill_id'] span:contains('Fortunate Son')",
            run: "click",
        },
        {
            content: "Choose the level",
            trigger: ".o_field_widget[name='skill_level_id'] span:contains('Level 2')",
            run: "click",
        },
        {
            content: "Save new skill",
            trigger: ".modal:contains(update skills) .o_form_button_save:contains(save & close)",
            run: "click",
        },
        {
            content:
                "Wait the new skill is completely saved. Ensure also the modal is closed before open a new one.",
            trigger: "body:not(:has(.modal))",
        },
        {
            content: "Check if item is added",
            trigger: ".o_data_row td.o_data_cell:contains('Fortunate Son')",
        },
        {
            content: "Add a new Skill",
            trigger: ".o_field_skills_one2many button:contains('ADD')",
            run: "click",
        },
        {
            content: "Select Certification",
            trigger: ".o_field_widget[name='skill_type_id'] span:contains('Music Certification')",
            run: "click",
        },
        {
            content: "Choose the instrument",
            trigger: ".o_field_widget[name='skill_id'] span:contains('Piano')",
            run: "click",
        },
        {
            content: "Choose the level",
            trigger: "div[name='valid_from'] button",
            run: "click",
        },
        {
            content: "Choose the level",
            trigger: ".o_field_widget[name='valid_from'] input",
            run: "edit 02/03/2025",
        },
        {
            content: "Choose the level",
            trigger: ".o_field_widget[name='valid_to']",
            run: "click",
        },
        {
            content: "Choose the level",
            trigger: ".o_field_widget[name='valid_to'] input",
            run: "edit 03/04/2025",
        },
        {
            content: "Save new skill",
            trigger: ".modal:contains(update skills) .o_form_button_save:contains(save & close)",
            run: "click",
        },
        {
            content: "Wait the new skill is completely saved",
            trigger: "body:not(:has(.modal))",
        },
        {
            content: "Check if item is added",
            trigger: ".o_data_row td.o_data_cell:contains('Piano')",
        },
        ...stepUtils.saveForm(),
        {
            content: "Open Payroll Page",
            trigger: ".o_notebook_headers button[name='payroll_information']",
            run: "click",
        },
        {
            content: "Version should have no contract",
            trigger: ".o_arrow_button_wrap button[data-tooltip='No contract']",
        },
        {
            content: "Set a contract date start on the version",
            trigger: ".o_field_widget[name='contract_date_start'] .o_input",
            run: "click",
        },
        {
            content: "Choose date X + 1",
            trigger: ".o_datetime_picker .o_date_item_cell:nth-child(11) > div",
            run: "click",
        },
        {
            trigger: "body:not(:has(.o_datetime_picker))",
        },
        ...stepUtils.saveForm(),
        {
            content: "Tooltip should now reflect the new contract date start",
            trigger: ".o_arrow_button_wrap button[data-tooltip$='Indefinite']",
        },
        {
            content: "Open contract end date",
            trigger: ".o_field_widget[name='contract_date_end'] .o_input",
            run: "click",
        },
        {
            content: "Choose date X + 2",
            trigger: ".o_datetime_picker .o_date_item_cell:nth-child(12) > div",
            run: "click",
        },
        {
            trigger: "body:not(:has(.o_datetime_picker))",
        },
        {
            content:
                "The End of Contract dialog opens without saving: 'Correct terms' saves the form",
            trigger: ".modal button.btn-primary",
            run: "click",
        },
        {
            trigger: "body:not(:has(.modal)) .o_form_saved",
        },
        {
            content: "Tooltip should now reflect the new contract date end",
            trigger: ".o_arrow_button_wrap button:not([data-tooltip$='Indefinite'])",
        },
        {
            content: "Open Create New Version",
            trigger: ".o_field_widget[name='version_id'] > .o_arrow_button_wrapper > button",
            run: "click",
        },
        {
            content: "Choose date X + 3",
            trigger: ".o_datetime_picker .o_date_item_cell:nth-child(13) > div",
            run: "click",
        },
        {
            trigger: "body:not(:has(.o_datetime_picker))",
        },
        {
            content: "Wait until new version is created and form reloads",
            trigger: "body .o_form_saved",
        },
    ],
});

registry.category("web_tour.tours").add("hr_officer_create_employee_tour", {
    steps: () => [
        stepUtils.showAppsMenuItem(),
        {
            content: "Open Employees app",
            trigger: ".o_app[data-menu-xmlid='hr.menu_hr_root']",
            run: "click",
        },
        {
            content: "Open Management menu",
            trigger: '[data-menu-xmlid="hr.menu_hr_employee_payroll"]',
            run: "click",
        },
        {
            trigger: "button.o-kanban-button-new",
            content: "Create a new employee",
            run: "click",
        },
        {
            trigger: '.o_field_widget[name="name"] input',
            content: "Set a Name",
            run: "edit My Employee",
        },
        {
            content: "Save Employee",
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            trigger: ".o_form_saved",
        },
        {
            content: "Open personal tab",
            trigger: ".nav-link:contains('Personal')",
            run: "click",
        },
        {
            content: "add bank 1",
            trigger: "input#bank_account_ids_2",
            run: "edit 1",
        },
        {
            content: "add bank 1",
            trigger: ".dropdown-item:contains('Create and edit')",
            run: "click",
        },
        {
            content: "save bank 1",
            trigger: ".o_form_button_save:contains('Save')",
            run: "click",
        },
        {
            content: "add bank 2",
            trigger: "input#bank_account_ids_2",
            run: "edit 2",
        },
        {
            content: "add bank 2",
            trigger: ".dropdown-item:contains('Create and edit')",
            run: "click",
        },
        {
            content: "save",
            trigger: ".o_form_button_save:contains('Save')",
            run: "click",
        },
        {
            content: "add bank 3",
            trigger: "input#bank_account_ids_1",
            run: "edit 3",
        },
        {
            content: "add bank 3",
            trigger: ".dropdown-item:contains('Create and edit')",
            run: "click",
        },
        {
            content: "save bank 3",
            trigger: ".o_form_button_save:contains('Save')",
            run: "click",
        },
        {
            content: "save employee form",
            trigger: "[data-icon='cloud_upload']",
            run: "click",
        },
        {
            content: "wait for save completion",
            trigger: ".o_form_readonly, .o_form_saved",
        },
    ],
});

import { registry } from "@web/core/registry";
import { stepUtils } from "@web_tour/tour_utils";

function editDescription(text) {
    return [
        {
            trigger: "div.note-editable.odoo-editor-editable",
            run: "click",
        },
        {
            trigger: "div.note-editable[spellcheck='true'].odoo-editor-editable .o-paragraph",
            run: `editor ${text}`,
        },
        {
            trigger: `div.note-editable.odoo-editor-editable .o-paragraph:contains(${text})`,
        },
        {
            trigger: ".o_form_renderer",
            run: "click",
        },
        {
            trigger: ".o_form_dirty",
        },
        ...stepUtils.saveForm(),
    ];
}

registry.category("web_tour.tours").add('project_test_tour', {
    steps: () => [
    stepUtils.showAppsMenuItem(), {
        trigger: '.o_app[data-menu-xmlid="project.menu_main_pm"]',
        run: "click",
    },
    {
        trigger: '.o_project_kanban',
    },
    {
        trigger: '.o-kanban-button-new',
        run: "click",
    }, {
        isActive: ['.o-kanban-button-new.dropdown'], // if the project template dropdown is active
        trigger: 'button.o-dropdown-item:contains("New Project")',
        run: "click",
    }, {
        trigger: '.o_project_name input',
        run: 'edit New Project',
        id: 'project_creation',
    }, {
        trigger: '.o_open_tasks',
        run: "click",
    }, {
        trigger: ".o_kanban_project_tasks .o_column_quick_create .input-group input",
        run: "edit New",
    }, {
        trigger: ".o_kanban_project_tasks .o_column_quick_create .o_kanban_add",
        run: "click",
    },
    {
        trigger: ".o_kanban_group",
    },
    {
        trigger: ".o_kanban_project_tasks .o_column_quick_create .input-group input",
        run: "edit Done",
    }, {
        trigger: ".o_kanban_project_tasks .o_column_quick_create .o_kanban_add",
        run: "click",
    },
    {
        trigger: ".o_kanban_group:eq(0)",
    },
    {
        trigger: '.o-kanban-button-new',
        run: "click",
    },
    {
        trigger: ".o_kanban_project_tasks",
    },
    {
        trigger: '.o_kanban_quick_create div.o_field_char[name=display_name] input',
        run: "edit New task",
    }, {
        trigger: '.o_kanban_quick_create .o_kanban_add',
        run: "click",
    }, {
        trigger: '.o_kanban_record span:contains("New task")',
        run: "click",
    }, {
        trigger: 'button[name="sub_tasks_page"]',
        content: 'Open sub-tasks notebook section',
        run: 'click',
    }, {
        trigger: '.o_field_subtasks_one2many .o_list_renderer .o_field_x2many_list_row_add button',
        content: 'Add a subtask',
        run: 'click',
    }, {
        trigger: '.o_field_subtasks_one2many div[name="name"] input',
        content: 'Set subtask name',
        run: "edit new subtask",
    }, {
        trigger: ".o_breadcrumb .o_back_button",
        content: 'Go back to kanban view',
        run: "click",
    }, {
        trigger: ".o_kanban_record .o_widget_subtask_counter .subtask_list_button",
        content: 'open sub-tasks from kanban card',
        run: "click",
    },
    {
        trigger: ".o_widget_subtask_kanban_list .subtask_list",
    },
    {
        trigger: ".o_kanban_record .o_widget_subtask_kanban_list .subtask_create",
        content: 'Create a new sub-task',
        run: "click",
    },
    {
        trigger: ".subtask_create_input",
    },
    {
        trigger: ".o_kanban_record .o_widget_subtask_kanban_list .subtask_create_input input",
        content: 'Give the sub-task a name',
        run: "edit newer subtask && press Tab",
    },
    {
        content: "wait the new record is created",
        trigger: ".o_kanban_record .o_widget_subtask_kanban_list a:contains(newer subtask)",
    },
    {    
        trigger: ".o_kanban_record .o_widget_subtask_kanban_list .subtask_list_row:first-child .o_field_project_task_state_selection button",
        content: 'Change the subtask state',
        run: "click",
    },
    {
        trigger: ".dropdown-menu",
    },
    {
        trigger: ".dropdown-menu span.text-danger",
        content: 'Mark the task as Canceled',
        run: "click",
    }, {
        trigger: ".o_kanban_record .o_widget_subtask_counter .subtask_list_button:contains('1/2')",
        content: 'Close the sub-tasks list',
        id: "quick_create_tasks",
        run: "click",
    },
    {
        trigger: '.o_kanban_record span:contains("New task")',
        run: "click",
    },
    {
        trigger: 'button[name="description_page"]',
        run: "click",
    },
    ...[1, 2].flatMap((version) => editDescription(`Description ${version}`)),
    {
        content: "Leave the description, its editor destroyed",
        trigger: 'button[name="sub_tasks_page"]',
        run: "click",
    },
    {
        trigger: "[name=child_ids]",
    },
    {
        trigger: 'button[name="description_page"]',
        run: "click",
    },
    ...editDescription("Description 3"),
    {
        trigger: ".o_form_view .o_cp_action_menus button[aria-label='Actions menu']",
        run: "click",
    },
    {
        trigger: ".o_popover .o_menu_item:has(i[data-icon='history']):contains(Version history)",
        run: "click",
    },
    {
        trigger: ".modal .html-history-dialog.html-history-loaded .o_revision_panel .list-group-item:count(4)",
    },
    {
        content: "Select the revision of the first edit",
        trigger: ".modal .html-history-dialog.html-history-loaded .o_revision_panel .list-group-item:nth-child(3)",
        run: "click",
    },
    {
        trigger: ".modal .history-container .history-content-view .history-view-inner:contains(Description 1)",
    },
    {
        trigger: ".modal button.btn-primary:contains(restore history)",
        run: "click",
    },
    {
        trigger: ".modal:has(.modal-title:contains(Are you sure you want to restore this version ?)) button.btn-primary:text(Restore)",
        run: "click",
    },
    {
        trigger: "div.note-editable.odoo-editor-editable:contains(Description 1)",
    },
    ...stepUtils.saveForm(),
    {
        trigger: ".o_breadcrumb .o_back_button",
        run: "click",
    },
    {
        trigger: ".breadcrumb-item a:contains('Projects')",
        run: "click",
    },
    {
        trigger: ".o_project_kanban",
    },
    {
        trigger: ".o_switch_view.o_list",
        run: "click",
    },
    {
        trigger: "tr.o_data_row td[name='name']:contains('New Project')",
        run: "click",
    },
    {
        trigger: ".nav-link:contains('Settings')",
        run: "click",
    },
    {
        trigger: "div[name='allow_milestones'] input",
        run: "click",
    },
    ...stepUtils.saveForm(),
    {
        trigger: "button[name='action_view_tasks']",
        run: "click",
    },
    {
        content: "Open the embedded actions",
        trigger: ".o_control_panel_navigation button i[data-icon='tune']",
        run: "click",
    },
    {
        trigger: "span.o-dropdown-item:contains('Top Menu')",
        run: "click",
    },
    {
        content: "Open the embedded action picker",
        trigger: ".o_embedded_actions button[name='openEmbeddedActions']",
        run: "click",
    },
    {
        content: "Put the updates in the embedded actions",
        trigger: ".o_embedded_actions_dropdown_menu .o-dropdown-item:contains('Updates')",
        run: "click",
    },
    {
        trigger: ".o_embedded_actions button span:contains('Updates')",
        run: "click",
    },
    {
        trigger: ".o_list_button_add",
        run: "click",
    },
    {
        trigger: "div.o_field_widget[name=name] input",
        run: "edit New update",
    },
    ...stepUtils.saveForm(),
    {
        trigger: ".o_back_button",
        run: "click",
    },
    {
        trigger: ".o_data_row td[name='name']:contains('New update')",
    },
]});

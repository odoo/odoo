import { registry } from "@web/core/registry";
import { stepUtils } from "@web_tour/tour_utils";

registry.category("web_tour.tours").add("hr_expense_test_tour", {
    steps: () => [
        stepUtils.showAppsMenuItem(),
        {
            content: "Go to Expense",
            trigger: '.o_app[data-menu-xmlid="hr_expense.menu_hr_expense_root"]',
            run: "click",
        },
        {
            content: "Go to My Expenses",
            trigger: 'button[data-menu-xmlid="hr_expense.menu_hr_expense_my_expenses"]',
            run: "click",
        },
        {
            content: "Check Upload Button",
            trigger: ".o_button_upload_expense",
        },
        {
            content: "Open the expenses waiting for their reimbursement from the dashboard",
            trigger: ".o_expense_card:contains(Waiting Reimbursement)",
            run: "click",
        },
        {
            trigger: ".o_breadcrumb .active:contains(Waiting Reimbursement)",
        },
        {
            content: "Go back to My Expenses",
            trigger: ".o_breadcrumb .o_back_button",
            run: "click",
        },
        {
            trigger: ".o_expense_card",
        },
        {
            content: "Create a new expense",
            trigger: "button.o_list_button_add",
            run: "click",
        },
        {
            content: "Enter product for new expense in Many2One field",
            trigger: ".o_field_widget.o_field_many2one[name=product_id] input",
            run: "edit [COMM] Communication",
        },
        {
            trigger: ".o-autocomplete--dropdown-menu li > a:contains('[COMM] Communication')",
            run: "click",
        },
        {
            content: "Enter a value for the total",
            trigger: "div[name=total_amount_currency] input",
            run: "edit 100",
        },
        {
            content: "Breadcrumb back to My Expenses",
            trigger: ".breadcrumb-item:contains('My Expenses')",
            run: "click",
        },
        {
            content: "Go to kanban view",
            trigger: "button.o_switch_view.o_kanban",
            run: "click",
        },
        {
            content: "Check Upload Button",
            trigger: "button.o_switch_view.o_kanban.active",
        },
        {
            content: "Missing Upload button in My Expenses > Kanban View",
            trigger: ".o_button_upload_expense",
        },
        {
            content: "Go to Reporting",
            trigger: 'button[data-menu-xmlid="hr_expense.menu_hr_expense_reports"]',
            run: "click",
        },
        {
            content: "Go to Expenses Analysis",
            trigger: 'a[data-menu-xmlid="hr_expense.menu_hr_expense_all_expenses"]',
            run: "click",
        },
        {
            content: "Go to list view",
            trigger: "button.o_switch_view.o_list",
            run: "click",
        },
        {
            content: "Check Upload Button",
            trigger: "button.o_switch_view.o_list.active",
        },
        {
            content: "Missing Upload button in Expenses Analysis > List View",
            trigger: ".o_button_upload_expense",
        },
    ],
});

registry.category("web_tour.tours").add("hr_expense_access_rights_test_tour", {
    steps: () => [
        stepUtils.showAppsMenuItem(),
        {
            content: "Go to Expense",
            trigger: '.o_app[data-menu-xmlid="hr_expense.menu_hr_expense_root"]',
            run: "click",
        },
        {
            content: "Go to My Expenses",
            trigger: 'button[data-menu-xmlid="hr_expense.menu_hr_expense_my_expenses"]',
            run: "click",
        },
        {
            content: "Go to First Expense for employee",
            trigger: '.o_data_cell:text(First Expense for employee)',
            run: "click",
        },
        {
            content: "Click Submit to Manager Button",
            trigger: ".o_expense_submit",
            run: "click",
        },
        {
            content: "Verify the expense is submitted",
            trigger: '.o_arrow_button_current:contains("Submitted")',
        },
    ],
});

import { AccountAnalyticAccount } from "@analytic/../tests/mock_server/mock_models/account_analytic_account";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { defineModels, fields, models } from "@web/../tests/web_test_helpers";

export class ProjectProject extends models.Model {
    _name = "project.project";

    name = fields.Char();
    is_favorite = fields.Boolean();
    is_template = fields.Boolean();
    active = fields.Boolean({ default: true });
    stage_id = fields.Many2one({ relation: "project.project.stage" });
    date = fields.Date({ string: "Expiration Date" });
    date_start = fields.Date();
    user_id = fields.Many2one({ relation: "res.users", falsy_value_label: "👤 Unassigned" });
    allow_task_dependencies = fields.Boolean({ string: "Task Dependencies", default: false });
    allow_milestones = fields.Boolean({ string: "Milestones", default: false });
    allow_recurring_tasks = fields.Boolean({ string: "Recurring Tasks", default: false });
    account_id = fields.Many2one({ relation: "account.analytic.account" });
    is_user_project_manager = fields.Boolean({ default: false });

    _records = [
        {
            id: 1,
            name: "Project 1",
            stage_id: 1,
            date: "2024-01-09 07:00:00",
            date_start: "2024-01-03 12:00:00",
        },
        { id: 2, name: "Project 2", stage_id: 2 },
    ];

    _views = {
        list: '<list><field name="name"/></list>',
        form: '<form><field name="name"/></form>',
    };

    check_access_rights() {
        return Promise.resolve(true);
    }

    get_template_tasks(projectId) {
        return this.env["project.task"].search_read(
            [
                ["project_id", "=", projectId],
                ["is_template", "=", true],
            ],
            ["id", "name"]
        );
    }

    check_features_enabled() {
        let allow_task_dependencies = false;
        let allow_milestones = false;
        let allow_recurring_tasks = false;
        for (const record of this) {
            if (record.allow_task_dependencies) {
                allow_task_dependencies = true;
            }
            if (record.allow_milestones) {
                allow_milestones = true;
            }
            if (record.allow_recurring_tasks) {
                allow_recurring_tasks = true;
            }
        }
        return { allow_task_dependencies, allow_milestones, allow_recurring_tasks };
    }
}

export class ProjectProjectStage extends models.Model {
    _name = "project.project.stage";

    name = fields.Char();

    _records = [
        { id: 1, name: "Stage 1" },
        { id: 2, name: "Stage 2" },
    ];

    _views = {
        list: '<list><field name="name"/></list>',
        form: '<form><field name="name"/></form>',
    };
}

export class ProjectTask extends models.Model {
    _name = "project.task";

    name = fields.Char();
    parent_id = fields.Many2one({ relation: "project.task" });
    child_ids = fields.One2many({
        relation: "project.task",
        relation_field: "parent_id",
    });
    subtask_count = fields.Integer();
    sequence = fields.Integer({ string: "Sequence", default: 10 });
    closed_subtask_count = fields.Integer();
    project_id = fields.Many2one({ relation: "project.project", falsy_value_label: "🔒 Private" });
    display_in_project = fields.Boolean({ default: true });
    stage_id = fields.Many2one({ relation: "project.task.type" });
    milestone_id = fields.Many2one({ relation: "project.milestone" });
    state = fields.Selection({
        selection: [
            ["01_in_progress", "In Progress"],
            ["02_changes_requested", "Changes Requested"],
            ["03_approved", "Approved"],
            ["04_waiting_normal", "Waiting Normal"],
            // Hard-coded values read by the templates
            ["1_done", "Done"],
            ["1_canceled", "Cancelled"],
        ],
    });
    user_ids = fields.Many2many({
        string: "Assignees",
        relation: "res.users",
        falsy_value_label: "👤 Unassigned",
    });
    project_sharing_portal_user_ids = fields.Many2many({
        string: "Assignable Portal Users",
        relation: "res.users",
    });
    priority = fields.Selection({
        selection: [
            ["0", "Low"],
            ["1", "High"],
        ],
    });
    partner_id = fields.Many2one({ string: "Partner", relation: "res.partner" });
    company_id = fields.Many2one({ string: "Company", relation: "res.company" });
    planned_date_begin = fields.Datetime({ string: "Start Date" });
    date_deadline = fields.Datetime({ string: "Stop Date" });
    depend_on_ids = fields.Many2many({ relation: "project.task" });
    closed_depend_on_count = fields.Integer();
    is_closed = fields.Boolean();
    is_template = fields.Boolean({ string: "Is Template", default: false });
    is_user_project_manager = fields.Boolean({ related: "project_id.is_user_project_manager" })

    plan_task_in_calendar(idOrIds, values) {
        return this.write(idOrIds, values);
    }

    _records = [
        {
            id: 1,
            name: "Regular task 1",
            project_id: 1,
            stage_id: 1,
            milestone_id: 1,
            state: "01_in_progress",
            user_ids: [7],
        },
        {
            id: 2,
            name: "Regular task 2",
            project_id: 1,
            stage_id: 1,
            state: "03_approved",
        },
        {
            id: 3,
            name: "Private task 1",
            project_id: false,
            stage_id: 1,
            state: "04_waiting_normal",
        },
    ];
}

export class ProjectTaskType extends models.Model {
    _name = "project.task.type";

    name = fields.Char();
    sequence = fields.Integer();

    _records = [
        { id: 1, name: "Todo" },
        { id: 2, name: "In Progress" },
        { id: 3, name: "Done" },
    ];
}

export class ProjectMilestone extends models.Model {
    _name = "project.milestone";

    name = fields.Char();

    _records = [{ id: 1, name: "Milestone 1" }];
}

export function defineProjectModels() {
    defineMailModels();
    defineModels(projectModels);
}

export const projectModels = {
    AccountAnalyticAccount,
    ProjectProject,
    ProjectProjectStage,
    ProjectTask,
    ProjectTaskType,
    ProjectMilestone,
};

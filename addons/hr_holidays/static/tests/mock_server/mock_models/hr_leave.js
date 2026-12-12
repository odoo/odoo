import { fields, models } from "@web/../tests/web_test_helpers";

export class HrLeave extends models.Model {
    _name = "hr.leave";

    id = fields.Integer();
    employee_id = fields.Many2one({
        relation: "hr.employee",
    });
    user_id = fields.Many2one({
        relation: "res.users"
    });
    department_id = fields.Many2one({
        relation: "hr.department",
    });
    date_from = fields.Datetime();
    date_to = fields.Datetime();
    request_date_from = fields.Date();
    request_date_to = fields.Date();
    work_entry_type_id = fields.Many2one({
        relation: "hr.work.entry.type",
    });
    state = fields.Selection({
        type: "selection",
        selection: [
            ["confirm", "To Approve"],
            ["refuse", "Refused"],
            ["validate1", "Second Approval"],
            ["validate", "Approved"],
            ["cancel", "Cancelled"],
        ],
    });
    number_of_days = fields.Integer();
    number_of_hours = fields.Integer();
    work_entry_type_request_unit = fields.Selection({
        string: "Leave Type Request Unit",
        type: "selection",
        selection: [
            ["day", "Day"],
            ["half_day", "Half Day"],
            ["hour", "Hours"],
        ],
    });
    can_cancel = fields.Boolean();
    can_reschedule = fields.Boolean();
    request_duration = fields.Char();
    validation_type = fields.Char();
    is_hatched = fields.Boolean();
    is_striked = fields.Boolean();
}

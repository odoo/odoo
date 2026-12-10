import { Domain } from "@web/core/domain";
import { fields, models } from "@web/../tests/web_test_helpers";

export class HrEmployee extends models.ServerModel {
    _name = "hr.employee";

    active = fields.Boolean({ related: false });
    department_id = fields.Many2one({ relation: "hr.department" });
    name = fields.Char();
    contract_date_start = fields.Date();
    contract_date_end = fields.Date();
    version_id = fields.Many2one({ relation: "hr.version" });
    version_ids = fields.One2many({ relation: "hr.version", relation_field: "employee_id" });
    user_id = fields.Many2one({ relation: "res.users" });
    work_email = fields.Char();
    work_phone = fields.Char();
    work_location_type = fields.Char();
    work_location_id = fields.Many2one({ relation: "hr.work.location" });
    job_id = fields.Many2one({ relation: "hr.job" });
    company_id = fields.Many2one({ relation: "res.company" });

    _store_avatar_card_fields(res) {
        res.one("department_id", ["name"]);
        res.one("job_id", ["name"]);
        res.one("user_id", "_store_avatar_card_fields");
        res.one("work_location_id", ["location_type", "name"]);
        res.many("employee_skill_ids", ["color", "display_name"]);
        res.extend([
            "active",
            "company_id",
            "hr_icon_display",
            "name",
            "show_hr_icon_display",
        ]);
        res.extend(["work_email", "work_phone"]);
    }

    _store_im_status_fields(res) {
        res.one("user_id", "_store_im_status_fields");
        res.extend(["active", "company_id", "work_location_type"]);
    }

    _get_working_periods_by_field(employeeIds, start_time, end_time, field_key) {
        const employeeToFieldId = Object.fromEntries(
            this.env["hr.employee"]
                .browse(employeeIds)
                .map((employee) => [employee.id, employee[field_key]])
        );
        const periodsByFieldId = Object.fromEntries(
            Object.values(employeeToFieldId).map((fieldId) => [fieldId, []])
        );
        const fieldPath = `employee_id.${field_key}`;
        if (employeeIds.size) {
            const contractGroups = this.env["hr.version"].formatted_read_group(
                new Domain([["employee_id", "in", [...employeeIds]]]).toList(),
                ["employee_id", fieldPath, "contract_date_start:day", "contract_date_end:day"],
                [],
                "",
                "",
                ""
            );
            contractGroups.forEach((group) => {
                const fieldId = group[fieldPath][0];
                periodsByFieldId[fieldId].push({
                    start: group["contract_date_start:day"][1],
                    end: group["contract_date_end:day"][1],
                });
            });

            const employeesWithContracts = new Set(contractGroups.map((g) => g.employee_id[0]));

            employeeIds.difference(employeesWithContracts).forEach((employeeId) => {
                periodsByFieldId[employeeToFieldId[employeeId]].push({
                    start: start_time,
                    end: end_time,
                });
            });
        }
        return periodsByFieldId;
    }

    _views = {
        search: `<search><field name="display_name" string="Name" /></search>`,
        list: `<list><field name="display_name"/></list>`,
    };
}

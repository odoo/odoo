from odoo import api, fields, models

# Context keys used to stop the teacher <-> employee field sync from looping.
FROM_TEACHER = "school_employees_from_teacher"
FROM_EMPLOYEE = "school_employees_from_employee"

SYNC_FIELDS = {"name", "title", "position", "email", "phone", "image_1920", "active"}


class UniversityTeacher(models.Model):
    _inherit = "university.teacher"

    employee_id = fields.Many2one(
        "hr.employee",
        string="Employee Record",
        ondelete="set null",
        index=True,
        copy=False,
        help="HR employee record that mirrors this academic staff member.",
    )

    def _position_label(self):
        self.ensure_one()
        return dict(self._fields["position"].selection).get(self.position)

    def _prepare_employee_vals(self):
        self.ensure_one()
        return {
            "name": self.display_name or self.name,
            "work_email": self.email,
            "work_phone": self.phone,
            "image_1920": self.image_1920,
            "job_title": self._position_label(),
            "company_id": self.env.company.id,
            "teacher_id": self.id,
        }

    def _prepare_employee_sync_vals(self):
        self.ensure_one()
        return {
            "name": self.display_name or self.name,
            "work_email": self.email,
            "work_phone": self.phone,
            "image_1920": self.image_1920,
            "job_title": self._position_label(),
            "active": self.active,
        }

    def _ensure_employee(self):
        """Return the HR employee mirroring this staff member, creating it if needed."""
        self.ensure_one()
        if self.employee_id:
            return self.employee_id

        Employee = self.env["hr.employee"].sudo()
        employee = Employee.browse()
        if self.email:
            candidate = Employee.search([("work_email", "=ilike", self.email)], limit=1)
            if candidate and (not candidate.teacher_id or candidate.teacher_id == self):
                employee = candidate

        if employee:
            employee.write({"teacher_id": self.id})
        else:
            employee = Employee.create(self._prepare_employee_vals())

        self.sudo().write({"employee_id": employee.id})
        return employee

    @api.model_create_multi
    def create(self, vals_list):
        teachers = super().create(vals_list)
        if not self.env.context.get("skip_employee_sync"):
            for teacher in teachers.filtered(lambda record: not record.employee_id):
                teacher._ensure_employee()
        return teachers

    def action_open_employee(self):
        self.ensure_one()
        employee = self.employee_id or self._ensure_employee()
        return {
            "type": "ir.actions.act_window",
            "name": employee.display_name,
            "res_model": "hr.employee",
            "res_id": employee.id,
            "view_mode": "form",
            "target": "current",
        }

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get(FROM_EMPLOYEE) and SYNC_FIELDS & set(vals):
            for teacher in self.filtered("employee_id"):
                teacher.employee_id.with_context(**{FROM_TEACHER: True}).write(
                    teacher._prepare_employee_sync_vals()
                )
        return res

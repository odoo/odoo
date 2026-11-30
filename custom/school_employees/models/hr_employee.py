from odoo import api, fields, models

from .university_teacher import FROM_EMPLOYEE, FROM_TEACHER

SYNC_FIELDS = {"name", "work_email", "work_phone", "image_1920", "active"}


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    teacher_id = fields.Many2one(
        "university.teacher",
        string="Academic Staff Profile",
        ondelete="set null",
        index=True,
        copy=False,
        help="University academic staff record linked to this employee.",
    )
    is_university_staff = fields.Boolean(
        string="University Staff",
        compute="_compute_is_university_staff",
        store=True,
    )

    # Academic appointment
    university_staff_id = fields.Char(
        string="Staff ID",
        related="teacher_id.teacher_id",
        store=True,
        readonly=True,
    )
    university_title = fields.Selection(
        string="Title",
        related="teacher_id.title",
        readonly=True,
    )
    university_department_id = fields.Many2one(
        "university.department",
        string="University Department",
        related="teacher_id.department_id",
        store=True,
        readonly=True,
    )
    university_faculty_id = fields.Many2one(
        "university.faculty",
        string="University Faculty",
        related="teacher_id.faculty_id",
        store=True,
        readonly=True,
    )
    university_position = fields.Selection(
        string="Academic Position",
        related="teacher_id.position",
        store=True,
        readonly=True,
    )
    university_specialization = fields.Char(
        string="Specialization",
        related="teacher_id.specialization",
        readonly=True,
    )
    university_qualification = fields.Char(
        string="Qualification",
        related="teacher_id.qualification",
        readonly=True,
    )
    university_hire_date = fields.Date(
        string="Hire Date",
        related="teacher_id.hire_date",
        readonly=True,
    )

    # Administrative roles
    university_is_dean = fields.Boolean(
        string="Dean",
        related="teacher_id.is_dean",
        readonly=True,
    )
    university_managed_faculty_id = fields.Many2one(
        "university.faculty",
        string="Managed Faculty",
        related="teacher_id.managed_faculty_id",
        readonly=True,
    )
    university_is_hod = fields.Boolean(
        string="Head of Department",
        related="teacher_id.is_hod",
        readonly=True,
    )
    university_managed_department_id = fields.Many2one(
        "university.department",
        string="Managed Department",
        related="teacher_id.managed_department_id",
        readonly=True,
    )
    university_assignment_ids = fields.One2many(
        "university.academic.assignment",
        related="teacher_id.assignment_ids",
        string="Role Assignments",
        readonly=True,
    )

    # Teaching & advising
    university_class_count = fields.Integer(
        string="Class Sections",
        related="teacher_id.class_count",
        readonly=True,
    )
    university_advisee_count = fields.Integer(
        string="Advisees",
        related="teacher_id.advisee_count",
        readonly=True,
    )
    university_subject_ids = fields.Many2many(
        "university.subject",
        relation="university_teacher_subject_rel",
        column1="teacher_id",
        column2="subject_id",
        string="Subjects",
        related="teacher_id.subject_ids",
        readonly=True,
    )
    university_section_ids = fields.One2many(
        "university.class.section",
        related="teacher_id.section_ids",
        string="Teaching Sections",
        readonly=True,
    )

    # Attendance & documents
    university_attendance_ids = fields.One2many(
        "university.staff.attendance",
        related="teacher_id.attendance_ids",
        string="Attendance Records",
        readonly=True,
    )
    university_doc_verification_status = fields.Selection(
        string="Credentials Status",
        related="teacher_id.doc_verification_status",
        readonly=True,
    )
    university_resume_file = fields.Binary(
        string="CV",
        related="teacher_id.resume_file",
        readonly=True,
    )
    university_resume_filename = fields.Char(
        related="teacher_id.resume_filename",
        readonly=True,
    )
    university_degree_file = fields.Binary(
        string="Highest Degree",
        related="teacher_id.degree_file",
        readonly=True,
    )
    university_degree_filename = fields.Char(
        related="teacher_id.degree_filename",
        readonly=True,
    )
    university_contract_file = fields.Binary(
        string="Employment Contract",
        related="teacher_id.contract_file",
        readonly=True,
    )
    university_contract_filename = fields.Char(
        related="teacher_id.contract_filename",
        readonly=True,
    )

    @api.depends("teacher_id")
    def _compute_is_university_staff(self):
        for employee in self:
            employee.is_university_staff = bool(employee.teacher_id)

    def _prepare_teacher_sync_vals(self):
        self.ensure_one()
        return {
            "name": self.name,
            "email": self.work_email,
            "phone": self.work_phone,
            "image_1920": self.image_1920,
            "active": self.active,
        }

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get(FROM_TEACHER) and SYNC_FIELDS & set(vals):
            for employee in self.filtered("teacher_id"):
                employee.teacher_id.with_context(**{FROM_EMPLOYEE: True}).write(
                    employee._prepare_teacher_sync_vals()
                )
        return res

    def action_open_teacher_profile(self):
        self.ensure_one()
        if not self.teacher_id:
            return False
        return {
            "type": "ir.actions.act_window",
            "name": self.teacher_id.display_name,
            "res_model": "university.teacher",
            "res_id": self.teacher_id.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_view_university_sections(self):
        self.ensure_one()
        return self.teacher_id.action_view_sections()

    def action_view_university_attendance(self):
        self.ensure_one()
        return self.teacher_id.action_view_attendance()

    def action_view_university_advisees(self):
        self.ensure_one()
        return self.teacher_id.action_view_advisees()

    def action_create_teacher_profile(self):
        self.ensure_one()
        if self.teacher_id:
            return self.action_open_teacher_profile()

        teacher = (
            self.env["university.teacher"]
            .sudo()
            .with_context(skip_employee_sync=True)
            .create(
                {
                    "name": self.name,
                    "email": self.work_email,
                    "phone": self.work_phone,
                    "image_1920": self.image_1920,
                    "user_id": self.user_id.id,
                }
            )
        )
        teacher.sudo().write({"employee_id": self.id})
        self.sudo().write({"teacher_id": teacher.id})
        return self.action_open_teacher_profile()

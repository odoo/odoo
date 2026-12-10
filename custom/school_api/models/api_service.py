from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Hard ceiling on page size so a single request cannot load the whole table.
MAX_LIMIT = 100
DEFAULT_LIMIT = 20


class SchoolApiService(models.AbstractModel):
    """Business layer for the school_api controllers.

    The controllers only parse, authorize and format. Every query and
    serialization rule lives here so it can be reused (cron, wizards,
    server actions) and tested without going through HTTP.
    """

    _name = "school.api.service"
    _description = "School REST API Service"

    # ------------------------------------------------------------------
    # Serializers
    # ------------------------------------------------------------------
    @api.model
    def student_payload(self, student):
        return {
            "id": student.id,
            "student_id": student.student_id or None,
            "name": student.name,
            "email": student.email or None,
            "phone": student.phone or None,
            "status": student.status,
            "year_level": student.year_level or None,
            "gpa": round(student.gpa or 0.0, 2),
            "attendance_rate": round(student.attendance_rate or 0.0, 2),
            "completed_credits": student.completed_credits or 0,
            "risk_level": student.risk_level or None,
            "program": student.program_id.name or None,
            "department": student.department_id.name or None,
            "faculty": student.faculty_id.name or None,
            "current_semester": student.current_semester_id.name or None,
            "fee_balance": round(student.fee_balance or 0.0, 2),
            "currency": student.currency_id.name or None,
        }

    @api.model
    def enrollment_payload(self, enrollment):
        section = enrollment.class_section_id
        subject = enrollment.subject_id
        teacher = enrollment.instructor_id or enrollment.teacher_id
        return {
            "id": enrollment.id,
            "status": enrollment.status,
            "enrollment_date": fields.Date.to_string(enrollment.enrollment_date),
            "student": {
                "id": enrollment.student_id.id,
                "student_id": enrollment.student_id.student_id or None,
                "name": enrollment.student_id.name,
            },
            "class_section": section.name or None if section else None,
            "subject": {
                "id": subject.id,
                "code": subject.code or None,
                "name": subject.name,
            } if subject else None,
            "semester": enrollment.semester_id.name or None,
            "academic_year": enrollment.academic_year_id.name or None,
            "instructor": teacher.name or None if teacher else None,
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @api.model
    def _paging(self, limit, offset):
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            limit = DEFAULT_LIMIT
        try:
            offset = int(offset)
        except (TypeError, ValueError):
            offset = 0
        return min(max(limit, 1), MAX_LIMIT), max(offset, 0)

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    @api.model
    def search_students(self, query=None, status=None, limit=DEFAULT_LIMIT, offset=0):
        limit, offset = self._paging(limit, offset)
        domain = []
        if query:
            domain = ["|", ("name", "ilike", query), ("student_id", "ilike", query)]
        if status:
            domain.append(("status", "=", status))

        Student = self.env["university.student"]
        total = Student.search_count(domain)
        records = Student.search(domain, limit=limit, offset=offset, order="name asc, id asc")
        return {
            "items": [self.student_payload(rec) for rec in records],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    @api.model
    def search_enrollments(self, student_id=None, status=None, limit=DEFAULT_LIMIT, offset=0):
        limit, offset = self._paging(limit, offset)
        domain = []
        if student_id:
            domain.append(("student_id", "=", int(student_id)))
        if status:
            domain.append(("status", "=", status))

        Enrollment = self.env["university.enrollment"]
        total = Enrollment.search_count(domain)
        records = Enrollment.search(domain, limit=limit, offset=offset, order="id desc")
        return {
            "items": [self.enrollment_payload(rec) for rec in records],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    @api.model
    def create_enrollment(self, student_id, class_section_id, auto_approve=False):
        """Create an enrollment, draft by default.

        With ``auto_approve`` the record is confirmed immediately
        (draft -> enrolled) through the model's own action, so the
        capacity/duplicate/registration-window constraints still run.

        The enrollment model's own constraints (active student, open
        section, capacity, registration window, duplicate subject) are
        authoritative and raise UserError/ValidationError on violation --
        callers translate those into HTTP 400.
        """
        student = self.env["university.student"].browse(int(student_id)).exists()
        if not student:
            raise ValidationError("Student %s was not found." % student_id)

        section = self.env["university.class.section"].browse(int(class_section_id)).exists()
        if not section:
            raise ValidationError("Class section %s was not found." % class_section_id)

        enrollment = self.env["university.enrollment"].create({
            "student_id": student.id,
            "class_section_id": section.id,
            "status": "draft",
        })
        if auto_approve:
            enrollment.action_confirm()
        return self.enrollment_payload(enrollment)

    @api.model
    def overview_stats(self):
        Student = self.env["university.student"]
        Enrollment = self.env["university.enrollment"]
        return {
            "students": {
                "total": Student.search_count([]),
                "active": Student.search_count([("status", "=", "active")]),
                "suspended": Student.search_count([("status", "=", "suspended")]),
            },
            "enrollments": {
                "total": Enrollment.search_count([]),
                "draft": Enrollment.search_count([("status", "=", "draft")]),
                "enrolled": Enrollment.search_count([("status", "=", "enrolled")]),
            },
        }

from odoo import fields, models, _
from odoo.exceptions import ValidationError


class EquipmentCategory(models.Model):
    _inherit = "maintenance.equipment.category"

    operation_employee_required = fields.Boolean(string="Require Employee Operator")


class Assignment(models.Model):
    _inherit = "equipment.operation.assignment"

    operation_employee_id = fields.Many2one(
        "hr.employee.public",
        check_company=True,
        string="Employee",
        ondelete="restrict",
        help="Public work identity; no payroll or private employee information.",
    )

    def _validate_reservation(self):
        result = super()._validate_reservation()
        for assignment in self:
            employee = assignment.operation_employee_id
            if (
                assignment.equipment_id.category_id.operation_employee_required
                and not employee
            ):
                raise ValidationError(
                    _("This equipment category requires an employee operator.")
                )
            if employee and (
                employee.user_id != assignment.operator_id
                or not employee.active
                or employee.company_id != assignment.company_id
            ):
                raise ValidationError(
                    _(
                        "Employee must be active in this company and linked to the assigned operator user."
                    )
                )
        return result

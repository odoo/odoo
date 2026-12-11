from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class OperationRequest(models.Model):
    _inherit = "equipment.operation.request"

    project_id = fields.Many2one(
        "project.project", check_company=True, ondelete="restrict"
    )
    task_id = fields.Many2one("project.task", check_company=True, ondelete="restrict")

    @api.constrains("project_id", "task_id")
    def _check_task_project(self):
        for request in self:
            if request.task_id and request.task_id.project_id != request.project_id:
                raise ValidationError(
                    _("Selected task must belong to the selected project.")
                )


class AnalyticLine(models.Model):
    _inherit = "account.analytic.line"

    equipment_operation_order_id = fields.Many2one(
        "equipment.operation.order", check_company=True, ondelete="restrict", index=True
    )

    @api.constrains("equipment_operation_order_id", "project_id")
    def _check_operation_project(self):
        for line in self:
            if (
                line.equipment_operation_order_id
                and line.project_id
                != line.equipment_operation_order_id.request_id.project_id
            ):
                raise ValidationError(
                    _("Human timesheet must use the work order project.")
                )

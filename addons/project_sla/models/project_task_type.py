from odoo import fields, models


class ProjectTaskType(models.Model):
    _inherit = "project.task.type"

    pause_sla = fields.Boolean(
        string="Pause SLA",
        default=False,
    )

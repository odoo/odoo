from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ProjectSLA(models.Model):
    _name = "project.sla"
    _description = "Project SLA Policy"
    _order = "sequence, id"

    name = fields.Char(string="Policy Name", required=True, translate=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(string="Sequence", default=10)

    project_id = fields.Many2one(
        "project.project",
        string="Project",
        ondelete="cascade",
        help="Leave empty to apply this policy to all projects.",
    )
    priority = fields.Selection(
        [("0", "Low"), ("1", "High")],
        string="Priority",
    )
    tag_ids = fields.Many2many(
        "project.tags",
        string="Tags",
    )

    first_response_hours = fields.Float(
        string="First Response Target (Hours)",
        default=2.0,
    )
    resolution_hours = fields.Float(
        string="Resolution Target (Hours)",
        default=8.0,
    )
    calendar_id = fields.Many2one(
        "resource.calendar",
        string="Working Calendar",
    )

    @api.constrains("first_response_hours", "resolution_hours")
    def _check_positive_hours(self):
        for sla in self:
            if sla.first_response_hours < 0 or sla.resolution_hours < 0:
                raise ValidationError(_("SLA target hours cannot be negative."))

    def _plan(self, start, hours):
        self.ensure_one()
        if self.calendar_id:
            planned = self.calendar_id.plan_hours(hours, start)
            if planned:
                return planned
        return fields.Datetime.add(start, hours=hours)

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class EquipmentCapacity(models.Model):
    _name = "equipment.operation.capacity"
    _inherit = ["equipment.operation.document"]
    _description = "Approved Equipment Daily Capacity Calendar"

    state = fields.Selection(
        [("draft", "Draft"), ("approved", "Approved")],
        required=True,
        default="draft",
        readonly=True,
        tracking=True,
    )
    equipment_id = fields.Many2one(
        "maintenance.equipment",
        required=True,
        check_company=True,
        ondelete="restrict",
        index=True,
    )
    date = fields.Date(required=True, index=True)
    planned_hours = fields.Float(required=True)
    available_hours = fields.Float(required=True)
    _day_unique = models.Constraint(
        "UNIQUE(equipment_id, date)",
        "Only one capacity plan is allowed per equipment and day.",
    )
    _hours = models.Constraint(
        "CHECK(available_hours >= 0 AND planned_hours >= available_hours AND planned_hours <= 24)",
        "Capacity must be between zero and 24 hours, and available capacity cannot exceed planned hours.",
    )

    @api.constrains("equipment_id", "location_id")
    def _check_equipment(self):
        for capacity in self:
            if (
                not capacity.equipment_id.operation_enabled
                or capacity.location_id != capacity.equipment_id.operation_location_id
            ):
                raise ValidationError(
                    _(
                        "Daily capacity requires managed equipment at the selected operating site."
                    )
                )

    def action_approve(self):
        return self._transition("approved", {"draft"}, "group_manager")


class EquipmentDashboard(models.TransientModel):
    _name = "equipment.operation.dashboard"
    _description = "Live Equipment Operations Overview"
    _check_company_auto = True

    name = fields.Char(
        default=lambda self: _("Equipment Operations Overview"), readonly=True
    )
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )
    location_id = fields.Many2one("equipment.operation.location", check_company=True)
    equipment_id = fields.Many2one("maintenance.equipment", check_company=True)
    date_from = fields.Date(
        required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1),
    )
    date_to = fields.Date(required=True, default=fields.Date.context_today)
    equipment_count = fields.Integer(compute="_compute_metrics")
    available_count = fields.Integer(compute="_compute_metrics")
    operating_count = fields.Integer(compute="_compute_metrics")
    maintenance_count = fields.Integer(compute="_compute_metrics")
    broken_count = fields.Integer(compute="_compute_metrics")
    rented_count = fields.Integer(compute="_compute_metrics")
    operating_hours = fields.Float(compute="_compute_metrics")
    productive_hours = fields.Float(compute="_compute_metrics")
    waiting_hours = fields.Float(compute="_compute_metrics")
    downtime_hours = fields.Float(compute="_compute_metrics")
    available_hours = fields.Float(compute="_compute_metrics")
    planned_hours = fields.Float(compute="_compute_metrics")
    capacity_complete = fields.Boolean(compute="_compute_metrics")
    utilization = fields.Float(compute="_compute_metrics")
    availability = fields.Float(compute="_compute_metrics")
    utilization_defined = fields.Boolean(compute="_compute_metrics")
    availability_defined = fields.Boolean(compute="_compute_metrics")
    updated_at = fields.Datetime(compute="_compute_metrics")

    @api.depends_context("lang")
    def _compute_display_name(self):
        for dashboard in self:
            dashboard.display_name = _("Equipment Operations Overview")

    @api.constrains("date_from", "date_to")
    def _check_dates(self):
        for dashboard in self:
            if dashboard.date_from > dashboard.date_to:
                raise ValidationError(_("Dashboard end must not precede its start."))
            if (dashboard.date_to - dashboard.date_from).days > 366:
                raise ValidationError(
                    _("Use a reporting period of at most 367 calendar days.")
                )

    def _equipment_domain(self):
        self.ensure_one()
        domain = [
            ("company_id", "=", self.company_id.id),
            ("operation_enabled", "=", True),
            ("active", "=", True),
        ]
        if self.location_id:
            domain.append(("operation_location_id", "=", self.location_id.id))
        if self.equipment_id:
            domain.append(("id", "=", self.equipment_id.id))
        return domain

    def _period_domain(self):
        self.ensure_one()
        domain = [
            ("company_id", "=", self.company_id.id),
            ("date", ">=", self.date_from),
            ("date", "<=", self.date_to),
            ("equipment_id.operation_enabled", "=", True),
            ("equipment_id.active", "=", True),
        ]
        if self.location_id:
            domain.append(("location_id", "=", self.location_id.id))
        if self.equipment_id:
            domain.append(("equipment_id", "=", self.equipment_id.id))
        return domain

    @api.depends("company_id", "location_id", "equipment_id", "date_from", "date_to")
    def _compute_metrics(self):
        for dashboard in self:
            Equipment = self.env["maintenance.equipment"]
            domain = dashboard._equipment_domain()
            counts = dict(
                Equipment._read_group(domain, ["operation_state"], ["__count"])
            )
            dashboard.equipment_count = sum(counts.values())
            dashboard.available_count = counts.get("available", 0)
            dashboard.operating_count = counts.get("operating", 0)
            dashboard.maintenance_count = counts.get("maintenance", 0) + counts.get(
                "inspection", 0
            )
            dashboard.broken_count = counts.get("broken", 0)
            dashboard.rented_count = Equipment.search_count(
                domain + [("ownership", "=", "rented")]
            )
            period = dashboard._period_domain()
            hours = self.env["equipment.operation.log"]._read_group(
                period + [("state", "=", "approved")],
                [],
                [
                    "operating_hours:sum",
                    "productive_hours:sum",
                    "waiting_hours:sum",
                    "downtime_hours:sum",
                ],
            )[0]
            (
                dashboard.operating_hours,
                dashboard.productive_hours,
                dashboard.waiting_hours,
                dashboard.downtime_hours,
            ) = (value or 0 for value in hours)
            capacities = self.env["equipment.operation.capacity"]._read_group(
                period + [("state", "=", "approved")],
                [],
                ["available_hours:sum", "planned_hours:sum", "__count"],
            )[0]
            dashboard.available_hours, dashboard.planned_hours = (
                capacities[0] or 0,
                capacities[1] or 0,
            )
            expected_days = (
                (dashboard.date_to - dashboard.date_from).days + 1
            ) * dashboard.equipment_count
            dashboard.capacity_complete = (
                expected_days > 0 and capacities[2] == expected_days
            )
            dashboard.utilization_defined = (
                dashboard.capacity_complete and dashboard.available_hours > 0
            )
            dashboard.availability_defined = (
                dashboard.capacity_complete and dashboard.planned_hours > 0
            )
            dashboard.utilization = (
                dashboard.operating_hours / dashboard.available_hours * 100
                if dashboard.utilization_defined
                else 0
            )
            dashboard.availability = (
                dashboard.available_hours / dashboard.planned_hours * 100
                if dashboard.availability_defined
                else 0
            )
            dashboard.updated_at = fields.Datetime.now()

    def action_refresh(self):
        self.check_access("read")
        self.invalidate_recordset()
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_open_logs(self):
        self.ensure_one()
        self.check_access("read")
        return {
            "type": "ir.actions.act_window",
            "name": _("Approved Operating Logs"),
            "res_model": "equipment.operation.log",
            "view_mode": "list,form,pivot,graph",
            "domain": self._period_domain() + [("state", "=", "approved")],
        }

    def action_open_equipment(self):
        self.ensure_one()
        self.check_access("read")
        return {
            "type": "ir.actions.act_window",
            "name": _("Equipment Register"),
            "res_model": "maintenance.equipment",
            "view_mode": "list,kanban,form",
            "domain": self._equipment_domain(),
        }

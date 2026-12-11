from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


EQUIPMENT_STATES = [
    ("available", "Available"),
    ("reserved", "Reserved"),
    ("preparing", "Preparing"),
    ("operating", "Operating"),
    ("standby", "Standby"),
    ("paused", "Paused"),
    ("inspection", "Under Inspection"),
    ("maintenance", "Under Maintenance"),
    ("broken", "Broken Down"),
    ("out_of_service", "Out of Service"),
    ("disposed", "Disposed"),
]


class EquipmentLocation(models.Model):
    _name = "equipment.operation.location"
    _inherit = ["equipment.operation.mixin"]
    _description = "Equipment Operating Location"
    _order = "name, id"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    active = fields.Boolean(default=True)
    parent_id = fields.Many2one(
        "equipment.operation.location", check_company=True, ondelete="restrict"
    )
    kind = fields.Selection(
        [
            ("warehouse", "Warehouse"),
            ("yard", "Yard"),
            ("project", "Project"),
            ("customer", "Customer Site"),
            ("workshop", "Workshop"),
            ("other", "Other"),
        ],
        required=True,
        default="yard",
    )
    responsible_id = fields.Many2one("res.users", check_company=True)
    _code_unique = models.Constraint(
        "UNIQUE(company_id, code)", "Location code must be unique per company."
    )

    @api.constrains("parent_id")
    def _check_parent(self):
        if self._has_cycle():
            raise ValidationError(_("Operating locations cannot form a cycle."))


class EquipmentOperationType(models.Model):
    _name = "equipment.operation.type"
    _inherit = ["equipment.operation.mixin"]
    _description = "Equipment Operation Type"
    _order = "name, id"

    name = fields.Char(required=True, translate=True)
    active = fields.Boolean(default=True)
    category_ids = fields.Many2many(
        "maintenance.equipment.category", check_company=True
    )
    qualification_required = fields.Boolean(default=True)


class EquipmentCategory(models.Model):
    _inherit = "maintenance.equipment.category"

    operation_parent_id = fields.Many2one(
        "maintenance.equipment.category", check_company=True, ondelete="restrict"
    )
    operation_uom_id = fields.Many2one("uom.uom", string="Operating Unit")
    standard_productivity = fields.Float(string="Standard Quantity per Productive Hour")
    standard_fuel_rate = fields.Float(string="Standard Fuel per Operating Hour")

    @api.constrains("operation_parent_id")
    def _check_operation_parent(self):
        if self._has_cycle("operation_parent_id"):
            raise ValidationError(_("Equipment categories cannot form a cycle."))


class Equipment(models.Model):
    _inherit = ["maintenance.equipment", "equipment.operation.mixin"]
    _name = "maintenance.equipment"

    operation_enabled = fields.Boolean(
        string="Managed in Operations", default=False, tracking=True
    )
    company_id = fields.Many2one(
        "res.company", required=False, default=lambda self: self.env.company
    )
    operation_code = fields.Char(copy=False, tracking=True, index=True)
    operation_image = fields.Image(max_width=1024, max_height=1024)
    operation_location_id = fields.Many2one(
        "equipment.operation.location",
        check_company=True,
        tracking=True,
        ondelete="restrict",
    )
    operation_state = fields.Selection(
        EQUIPMENT_STATES, required=True, default="available", copy=False, tracking=True
    )
    ownership = fields.Selection(
        [("owned", "Owned"), ("rented", "Rented In"), ("contractor", "Contractor")],
        default="owned",
        required=True,
        tracking=True,
    )
    manufacturer_id = fields.Many2one("res.partner", check_company=True)
    chassis_number = fields.Char()
    manufacturing_year = fields.Integer()
    commissioning_date = fields.Date()
    operating_capacity = fields.Float()
    maximum_load = fields.Float()
    standard_daily_hours = fields.Float(default=8)
    lock_revision = fields.Integer(default=0, readonly=True, copy=False)
    meter_ids = fields.One2many("equipment.operation.meter", "equipment_id")
    _code_unique = models.Constraint(
        "UNIQUE(company_id, operation_code)",
        "Equipment code must be unique per company.",
    )
    _hours_positive = models.Constraint(
        "CHECK(standard_daily_hours >= 0 AND standard_daily_hours <= 24)",
        "Daily hours must be between zero and 24.",
    )

    @api.model
    def _prepare_create_values(self, vals_list):
        values = super()._prepare_create_values(vals_list)
        for vals in values:
            if vals.get("operation_state") != "available":
                raise ValidationError(_("New equipment must start as available."))
        return values

    def write(self, vals):
        if "operation_state" in vals:
            raise AccessError(
                _("Use the controlled status action to change equipment status.")
            )
        if (
            set(vals)
            & {
                "company_id",
                "category_id",
                "operation_location_id",
                "operation_enabled",
            }
            and "equipment.operation.assignment" in self.env
        ):
            # The boolean existence check must include reservations hidden by site rules.
            if (
                self.env["equipment.operation.assignment"]
                .sudo()
                .search_count(
                    [
                        ("equipment_id", "in", self.ids),
                        ("state", "=", "reserved"),
                    ],
                    limit=1,
                )
            ):
                raise UserError(
                    _(
                        "Release equipment reservations before changing its company, category or site."
                    )
                )
        return super().write(vals)

    @api.constrains(
        "operation_enabled",
        "company_id",
        "operation_code",
        "category_id",
        "operation_location_id",
    )
    def _check_operation_setup(self):
        for equipment in self:
            if equipment.operation_enabled and not (
                equipment.company_id
                and equipment.operation_code
                and equipment.category_id
                and equipment.operation_location_id
            ):
                raise ValidationError(
                    _(
                        "Managed equipment requires a company, code, category and operating location."
                    )
                )
            if (
                equipment.category_id.company_id
                and equipment.category_id.company_id != equipment.company_id
            ):
                raise ValidationError(
                    _("Equipment category must belong to the equipment company.")
                )

    def _set_operation_state(self, state):
        return super().write({"operation_state": state})

    def action_set_operation_state(self, state):
        self._require_group("group_manager")
        if state not in dict(EQUIPMENT_STATES):
            raise ValidationError(_("Unknown equipment state."))
        self._lock()
        for equipment in self:
            if equipment.operation_state == "disposed":
                raise UserError(_("Disposed equipment cannot be returned to service."))
            if state in ("reserved", "preparing", "operating", "paused", "standby"):
                raise UserError(
                    _("Execution states are controlled by dispatch and operating logs.")
                )
        return self._set_operation_state(state)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_managed(self):
        if any(equipment.operation_enabled for equipment in self):
            raise UserError(
                _(
                    "Archive managed equipment instead of deleting its operational history."
                )
            )

    def action_mark_available(self):
        return self.action_set_operation_state("available")

    def action_mark_broken(self):
        return self.action_set_operation_state("broken")

    def _open_operation_records(self, model):
        self.ensure_one()
        self.check_access("read")
        links = {
            "equipment.operation.order": "assignment_ids.equipment_id",
            "equipment.operation.log": "equipment_id",
            "equipment.operation.meter": "equipment_id",
            "equipment.operation.transfer": "equipment_id",
        }
        if model not in links:
            raise AccessError(_("Unsupported equipment operation link."))
        self.env[model].check_access("read")
        return {
            "type": "ir.actions.act_window",
            "res_model": model,
            "view_mode": "list,form",
            "domain": [(links[model], "=", self.id)],
        }

    def action_open_orders(self):
        return self._open_operation_records("equipment.operation.order")

    def action_open_logs(self):
        return self._open_operation_records("equipment.operation.log")

    def action_open_meters(self):
        return self._open_operation_records("equipment.operation.meter")

    def action_open_transfers(self):
        return self._open_operation_records("equipment.operation.transfer")

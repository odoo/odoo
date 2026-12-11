from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError, UserError


class EquipmentMeter(models.Model):
    _name = "equipment.operation.meter"
    _inherit = ["equipment.operation.mixin", "mail.thread"]
    _description = "Equipment Meter"
    _order = "equipment_id, name, id"

    name = fields.Char(required=True)
    equipment_id = fields.Many2one(
        "maintenance.equipment",
        required=True,
        check_company=True,
        ondelete="restrict",
        index=True,
    )
    location_id = fields.Many2one(
        related="equipment_id.operation_location_id", store=True
    )
    kind = fields.Selection(
        [
            ("engine", "Engine Hours"),
            ("operation", "Operating Hours"),
            ("distance", "Distance"),
            ("cycle", "Cycles"),
            ("production", "Production"),
            ("other", "Other"),
        ],
        required=True,
        default="engine",
    )
    uom_id = fields.Many2one("uom.uom", required=True)
    active = fields.Boolean(default=True, tracking=True)
    replacement_reason = fields.Text()
    replaces_id = fields.Many2one(
        "equipment.operation.meter", check_company=True, ondelete="restrict"
    )
    lock_revision = fields.Integer(default=0, readonly=True, copy=False)
    reading_ids = fields.One2many("equipment.operation.meter.reading", "meter_id")
    current_value = fields.Float(compute="_compute_current")

    def _compute_current(self):
        latest = dict(
            self.env["equipment.operation.meter.reading"]._read_group(
                [("meter_id", "in", self.ids)], ["meter_id"], ["value:max"]
            )
        )
        for meter in self:
            meter.current_value = latest.get(meter, 0)

    @api.constrains("replaces_id", "equipment_id", "replacement_reason")
    def _check_replacement(self):
        if self._has_cycle("replaces_id"):
            raise ValidationError(_("Meter replacement chain cannot contain a cycle."))
        for meter in self:
            if meter.replaces_id and (
                meter.replaces_id.equipment_id != meter.equipment_id
                or not meter.replacement_reason
            ):
                raise ValidationError(
                    _(
                        "A replacement requires the same equipment and a documented reason."
                    )
                )

    def write(self, vals):
        if set(vals) & {"equipment_id", "company_id", "uom_id", "kind", "replaces_id"}:
            if self.env["equipment.operation.meter.reading"].search_count(
                [("meter_id", "in", self.ids)], limit=1
            ):
                raise UserError(
                    _(
                        "A meter with readings cannot be redefined. Create a replacement meter."
                    )
                )
        return super().write(vals)


class EquipmentMeterReading(models.Model):
    _name = "equipment.operation.meter.reading"
    _inherit = ["equipment.operation.mixin"]
    _description = "Immutable Equipment Meter Reading"
    _order = "date desc, id desc"
    _rec_name = "date"

    meter_id = fields.Many2one(
        "equipment.operation.meter",
        required=True,
        check_company=True,
        ondelete="restrict",
        index=True,
    )
    location_id = fields.Many2one(related="meter_id.location_id", store=True)
    date = fields.Datetime(required=True, default=fields.Datetime.now, index=True)
    value = fields.Float(required=True, digits=(16, 3))
    source = fields.Selection(
        [("manual", "Manual"), ("operation", "Operating Log"), ("import", "Import")],
        required=True,
        default="manual",
    )
    note = fields.Text()
    _date_unique = models.Constraint(
        "UNIQUE(meter_id, date)", "A meter reading already exists at that instant."
    )
    _nonnegative = models.Constraint(
        "CHECK(value >= 0)", "Meter readings cannot be negative."
    )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records.meter_id._lock()
        for reading in records:
            if not reading.meter_id.active:
                raise ValidationError(
                    _("Readings cannot be added to an archived meter.")
                )
            before = self.search(
                [("meter_id", "=", reading.meter_id.id), ("date", "<", reading.date)],
                order="date desc, id desc",
                limit=1,
            )
            after = self.search(
                [("meter_id", "=", reading.meter_id.id), ("date", ">", reading.date)],
                order="date, id",
                limit=1,
            )
            if (before and reading.value < before.value) or (
                after and reading.value > after.value
            ):
                raise ValidationError(
                    _("Reading must be consistent with both neighboring readings.")
                )
        return records

    def write(self, vals):
        raise AccessError(
            _(
                "Meter readings are immutable. Document a replacement or a correction request."
            )
        )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_reading(self):
        raise UserError(_("Meter readings must be retained for audit."))

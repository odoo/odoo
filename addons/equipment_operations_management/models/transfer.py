from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class EquipmentTransfer(models.Model):
    _name = "equipment.operation.transfer"
    _inherit = ["equipment.operation.document"]
    _description = "Equipment Site Handover"

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("dispatched", "In Transit"),
            ("received", "Received"),
            ("cancelled", "Cancelled"),
        ],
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
    destination_id = fields.Many2one(
        "equipment.operation.location",
        required=True,
        check_company=True,
        ondelete="restrict",
    )
    planned_date = fields.Datetime(required=True, default=fields.Datetime.now)
    dispatched_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    received_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    dispatched_at = fields.Datetime(readonly=True, copy=False)
    received_at = fields.Datetime(readonly=True, copy=False)

    @api.model
    def _prepare_create_values(self, vals_list):
        values = super()._prepare_create_values(vals_list)
        for vals in values:
            if any(
                vals.get(f)
                for f in (
                    "dispatched_by_id",
                    "received_by_id",
                    "dispatched_at",
                    "received_at",
                )
            ):
                raise AccessError(
                    _("Equipment handover evidence is action-controlled.")
                )
        return values

    @api.constrains("equipment_id", "location_id", "destination_id")
    def _check_locations(self):
        for transfer in self:
            if transfer.destination_id == transfer.location_id:
                raise ValidationError(_("Transfer source and destination must differ."))

    def write(self, vals):
        if set(vals) & {
            "dispatched_by_id",
            "received_by_id",
            "dispatched_at",
            "received_at",
        }:
            raise AccessError(_("Equipment handover evidence is action-controlled."))
        return super().write(vals)

    def action_dispatch(self):
        self._require_group("group_manager")
        self._lock()
        self.equipment_id._lock()
        for transfer in self:
            equipment = transfer.equipment_id
            if (
                transfer.state != "draft"
                or equipment.operation_state != "available"
                or equipment.operation_location_id != transfer.location_id
            ):
                raise UserError(
                    _("Dispatch available equipment from its actual source location.")
                )
            if (
                self.env["equipment.operation.assignment"]
                .sudo()
                .search_count(
                    [("equipment_id", "=", equipment.id), ("state", "=", "reserved")],
                    limit=1,
                )
            ):
                raise UserError(_("Release reservations before moving equipment."))
            equipment._set_operation_state("out_of_service")
            transfer._workflow_write(
                {
                    "state": "dispatched",
                    "dispatched_by_id": self.env.uid,
                    "dispatched_at": fields.Datetime.now(),
                }
            )
        return True

    def action_receive(self):
        self._require_group("group_manager")
        self._lock()
        self.equipment_id._lock()
        for transfer in self:
            if (
                transfer.state != "dispatched"
                or transfer.dispatched_by_id == self.env.user
            ):
                raise UserError(
                    _("An independent recipient must accept a dispatched transfer.")
                )
            transfer._workflow_write(
                {
                    "state": "received",
                    "received_by_id": self.env.uid,
                    "received_at": fields.Datetime.now(),
                }
            )
            transfer.equipment_id.write(
                {"operation_location_id": transfer.destination_id.id}
            )
            transfer.equipment_id._set_operation_state("available")
        return True

    def action_cancel(self):
        return self._transition("cancelled", {"draft"}, "group_manager")


class Equipment(models.Model):
    _inherit = "maintenance.equipment"

    transfer_ids = fields.One2many("equipment.operation.transfer", "equipment_id")

    def _set_operation_state(self, state):
        if state == "available" and self.env[
            "equipment.operation.transfer"
        ].sudo().search_count(
            [
                ("equipment_id", "in", self.ids),
                ("state", "=", "dispatched"),
            ],
            limit=1,
        ):
            raise ValidationError(
                _("Receive the equipment handover before returning it to service.")
            )
        return super()._set_operation_state(state)

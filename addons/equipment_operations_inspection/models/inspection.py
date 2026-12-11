from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class InspectionTemplate(models.Model):
    _name = "equipment.operation.inspection.template"
    _inherit = ["equipment.operation.mixin"]
    _description = "Equipment Inspection Checklist Template"

    name = fields.Char(required=True, translate=True)
    active = fields.Boolean(default=True)
    category_id = fields.Many2one(
        "maintenance.equipment.category",
        required=True,
        check_company=True,
        ondelete="restrict",
    )
    line_ids = fields.One2many(
        "equipment.operation.inspection.template.line", "template_id", copy=True
    )


class InspectionTemplateLine(models.Model):
    _name = "equipment.operation.inspection.template.line"
    _description = "Equipment Checklist Item"
    _order = "sequence, id"

    template_id = fields.Many2one(
        "equipment.operation.inspection.template", required=True, ondelete="cascade"
    )
    company_id = fields.Many2one(related="template_id.company_id", store=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(required=True, translate=True)
    critical = fields.Boolean(default=False)


class Inspection(models.Model):
    _name = "equipment.operation.inspection"
    _inherit = ["equipment.operation.document"]
    _description = "Equipment Inspection and Corrective Release"

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("submitted", "Submitted"),
            ("approved", "Reviewed"),
            ("resolved", "Corrected and Released"),
        ],
        required=True,
        default="draft",
        readonly=True,
        copy=False,
        tracking=True,
    )
    equipment_id = fields.Many2one(
        "maintenance.equipment",
        required=True,
        check_company=True,
        ondelete="restrict",
        index=True,
    )
    template_id = fields.Many2one(
        "equipment.operation.inspection.template",
        required=True,
        check_company=True,
        ondelete="restrict",
    )
    kind = fields.Selection(
        [
            ("pre", "Before Operation"),
            ("post", "After Operation"),
            ("daily", "Daily"),
            ("periodic", "Periodic"),
            ("safety", "Safety"),
            ("handover", "Handover"),
        ],
        default="pre",
        required=True,
    )
    inspector_id = fields.Many2one(
        "res.users", default=lambda self: self.env.user, required=True, readonly=True
    )
    reviewed_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    released_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    released_at = fields.Datetime(readonly=True, copy=False)
    line_ids = fields.One2many(
        "equipment.operation.inspection.line", "inspection_id", copy=False
    )
    critical_failure = fields.Boolean(compute="_compute_critical", store=True)
    maintenance_id = fields.Many2one(
        "maintenance.request",
        readonly=True,
        check_company=True,
        copy=False,
        ondelete="restrict",
    )
    corrective_action = fields.Text(tracking=True)

    @api.depends("line_ids.result", "line_ids.critical")
    def _compute_critical(self):
        for inspection in self:
            inspection.critical_failure = any(
                line.critical and line.result == "fail" for line in inspection.line_ids
            )

    @api.model
    def _prepare_create_values(self, vals_list):
        values = super()._prepare_create_values(vals_list)
        for vals in values:
            if (
                vals.get("line_ids")
                or vals.get("maintenance_id")
                or vals.get("reviewed_by_id")
                or vals.get("released_by_id")
                or vals.get("released_at")
                or vals.get("critical_failure")
            ):
                raise AccessError(
                    _(
                        "Inspection evidence is populated only through inspection actions."
                    )
                )
            if not self.env.su and vals["inspector_id"] != self.env.uid:
                raise AccessError(_("Inspections must be created in your own name."))
        return values

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        Line = self.env["equipment.operation.inspection.line"]
        for inspection in records:
            Line._snapshot(inspection)
        return records

    @api.constrains("equipment_id", "template_id", "location_id")
    def _check_template(self):
        for inspection in self:
            if (
                inspection.template_id.category_id
                != inspection.equipment_id.category_id
                or not inspection.template_id.line_ids
            ):
                raise ValidationError(
                    _("Use a nonempty checklist for this equipment category.")
                )
            if inspection.location_id != inspection.equipment_id.operation_location_id:
                raise ValidationError(
                    _("Inspection location must match the equipment site.")
                )

    def write(self, vals):
        if set(vals) & {
            "equipment_id",
            "template_id",
            "inspector_id",
            "line_ids",
            "maintenance_id",
            "reviewed_by_id",
            "released_by_id",
            "released_at",
            "critical_failure",
        }:
            raise AccessError(
                _("Checklist identity, evidence and approval actors are protected.")
            )
        if set(vals) == {"corrective_action"} and all(
            r.state in ("draft", "submitted", "approved") for r in self
        ):
            self._require_safety()
            return self._workflow_write(vals)
        return super().write(vals)

    def _require_safety(self):
        self.check_access("write")
        if not self.env.su and not self.env.user.has_group(
            "equipment_operations_inspection.group_safety"
        ):
            raise AccessError(
                _("Only safety officers may review and release inspections.")
            )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_critical(self):
        if any(record.critical_failure for record in self):
            raise UserError(
                _("A reported critical defect must retain its inspection history.")
            )

    def action_submit(self):
        if any(
            not inspection.line_ids
            or any(line.result == "pending" for line in inspection.line_ids)
            for inspection in self
        ):
            raise UserError(_("Complete every checklist item before submission."))
        return self._transition("submitted", {"draft"}, "group_operator")

    def action_approve(self):
        self._require_safety()
        self._lock()
        if any(r.state != "submitted" or r.inspector_id == self.env.user for r in self):
            raise UserError(
                _("An independent safety officer must review a submitted inspection.")
            )
        return self._workflow_write(
            {"state": "approved", "reviewed_by_id": self.env.uid}
        )

    def action_create_maintenance(self):
        self.ensure_one()
        self._require_safety()
        self._lock()
        if self.state not in ("submitted", "approved") or not any(
            line.result == "fail" for line in self.line_ids
        ):
            raise UserError(_("Submit an inspection containing a failed item first."))
        if not self.maintenance_id:
            request = self.env["maintenance.request"].create(
                {
                    "name": _("Inspection defect: %s", self.name),
                    "equipment_id": self.equipment_id.id,
                    "company_id": self.company_id.id,
                    "maintenance_type": "corrective",
                    "description": self.note,
                }
            )
            self._workflow_write({"maintenance_id": request.id})
        return {
            "type": "ir.actions.act_window",
            "res_model": "maintenance.request",
            "res_id": self.maintenance_id.id,
            "view_mode": "form",
        }

    def action_resolve(self):
        self._require_safety()
        self._lock()
        self.equipment_id._lock()
        if any(r.state != "approved" or not r.corrective_action for r in self):
            raise UserError(
                _(
                    "Review the inspection and document corrective action before release."
                )
            )
        if any(r.maintenance_id and not r.maintenance_id.stage_id.done for r in self):
            raise UserError(_("Complete linked native maintenance before release."))
        self._workflow_write(
            {
                "state": "resolved",
                "released_by_id": self.env.uid,
                "released_at": fields.Datetime.now(),
            }
        )
        for inspection in self:
            if (
                inspection.equipment_id.operation_state == "inspection"
                and not inspection.equipment_id._has_critical_defect()
            ):
                inspection.equipment_id.sudo()._set_operation_state("available")
        return True


class InspectionLine(models.Model):
    _name = "equipment.operation.inspection.line"
    _description = "Equipment Inspection Result Snapshot"
    _order = "sequence, id"

    inspection_id = fields.Many2one(
        "equipment.operation.inspection", required=True, ondelete="cascade", index=True
    )
    company_id = fields.Many2one(related="inspection_id.company_id", store=True)
    location_id = fields.Many2one(related="inspection_id.location_id", store=True)
    sequence = fields.Integer()
    name = fields.Char(required=True, readonly=True)
    critical = fields.Boolean(readonly=True)
    result = fields.Selection(
        [
            ("pending", "Pending"),
            ("pass", "Pass"),
            ("fail", "Fail"),
            ("na", "Not Applicable"),
        ],
        default="pending",
        required=True,
    )
    note = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(
            _("Checklist results are generated from the selected template.")
        )

    @api.model
    def _snapshot(self, inspection):
        return super().create(
            [
                {
                    "inspection_id": inspection.id,
                    "sequence": line.sequence,
                    "name": line.name,
                    "critical": line.critical,
                }
                for line in inspection.template_id.line_ids
            ]
        )

    def write(self, vals):
        if set(vals) - {"result", "note"} or any(
            line.inspection_id.state != "draft" for line in self
        ):
            raise AccessError(
                _("Only draft checklist results and notes may be edited.")
            )
        if vals.get("result", "fail") != "fail" and any(
            line.critical and line.result == "fail" for line in self
        ):
            raise UserError(
                _(
                    "A reported critical failure requires corrective release; it cannot be overwritten."
                )
            )
        self.inspection_id.equipment_id._lock()
        result = super().write(vals)
        for line in self.filtered(lambda r: r.critical and r.result == "fail"):
            # A reported critical defect immediately blocks service, before review.
            line.inspection_id.equipment_id.sudo()._set_operation_state("inspection")
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_except_result(self):
        raise UserError(_("Checklist evidence cannot be deleted."))


class Equipment(models.Model):
    _inherit = "maintenance.equipment"

    inspection_ids = fields.One2many("equipment.operation.inspection", "equipment_id")

    def _has_critical_defect(self):
        # Existence-only safety check must see defects hidden by departmental rules.
        return bool(
            self.env["equipment.operation.inspection"]
            .sudo()
            .search_count(
                [
                    ("equipment_id", "in", self.ids),
                    ("state", "!=", "resolved"),
                    ("critical_failure", "=", True),
                ],
                limit=1,
            )
        )

    def _set_operation_state(self, state):
        if state == "available" and self._has_critical_defect():
            raise ValidationError(
                _("A critical defect requires safety release before return to service.")
            )
        return super()._set_operation_state(state)


class Assignment(models.Model):
    _inherit = "equipment.operation.assignment"

    def _validate_reservation(self):
        result = super()._validate_reservation()
        if self.equipment_id._has_critical_defect():
            raise ValidationError(
                _("An unresolved critical inspection defect prevents operation.")
            )
        return result

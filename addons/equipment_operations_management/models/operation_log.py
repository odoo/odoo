from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class OperationLog(models.Model):
    _name = "equipment.operation.log"
    _inherit = ["equipment.operation.document"]
    _description = "Equipment Operating Shift Log"

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("running", "Running"),
            ("paused", "Waiting / Stopped"),
            ("finished", "Finished"),
            ("submitted", "Submitted"),
            ("approved", "Approved"),
        ],
        required=True,
        readonly=True,
        default="draft",
        copy=False,
        tracking=True,
        index=True,
    )
    assignment_id = fields.Many2one(
        "equipment.operation.assignment",
        required=True,
        check_company=True,
        ondelete="restrict",
        index=True,
    )
    order_id = fields.Many2one(related="assignment_id.order_id", store=True)
    equipment_id = fields.Many2one(related="assignment_id.equipment_id", store=True)
    operator_id = fields.Many2one(related="assignment_id.operator_id", store=True)
    date = fields.Date(required=True, default=fields.Date.context_today, index=True)
    actual_start = fields.Datetime(readonly=True, copy=False, index=True)
    actual_end = fields.Datetime(readonly=True, copy=False)
    segment_ids = fields.One2many(
        "equipment.operation.time.segment", "log_id", copy=False
    )
    completed_quantity = fields.Float(tracking=True, aggregator=False)
    uom_id = fields.Many2one(related="order_id.request_id.uom_id", store=True)
    trips = fields.Integer()
    downtime_reason = fields.Selection(
        [
            ("technical", "Technical Failure"),
            ("planned", "Planned Maintenance"),
            ("fuel", "Fuel Shortage"),
            ("operator", "Operator Unavailable"),
            ("goods", "Waiting for Goods"),
            ("customer", "Waiting for Customer"),
            ("site", "Site Conditions"),
            ("safety", "Safety Conditions"),
            ("other", "Other"),
        ]
    )
    productive_hours = fields.Float(
        compute="_compute_hours", store=True, aggregator="sum"
    )
    nonproductive_hours = fields.Float(
        compute="_compute_hours", store=True, aggregator="sum"
    )
    waiting_hours = fields.Float(compute="_compute_hours", store=True, aggregator="sum")
    downtime_hours = fields.Float(
        compute="_compute_hours", store=True, aggregator="sum"
    )
    operating_hours = fields.Float(
        compute="_compute_hours", store=True, aggregator="sum"
    )
    elapsed_hours = fields.Float(compute="_compute_hours", store=True, aggregator="sum")
    productivity = fields.Float(compute="_compute_hours", store=True, aggregator=False)
    productivity_defined = fields.Boolean(compute="_compute_hours", store=True)
    meter_id = fields.Many2one(
        "equipment.operation.meter", check_company=True, ondelete="restrict"
    )
    start_value = fields.Float(digits=(16, 3))
    end_value = fields.Float(digits=(16, 3))
    approved_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    approved_at = fields.Datetime(readonly=True, copy=False)
    _quantities = models.Constraint(
        "CHECK(completed_quantity >= 0 AND trips >= 0 AND start_value >= 0 AND end_value >= 0)",
        "Quantities, trips and readings cannot be negative.",
    )
    _actual_period = models.Constraint(
        "CHECK(actual_end IS NULL OR actual_end >= actual_start)",
        "Actual end cannot precede actual start.",
    )

    @api.depends(
        "segment_ids.start", "segment_ids.end", "segment_ids.kind", "completed_quantity"
    )
    def _compute_hours(self):
        for log in self:
            hours = {
                kind: 0.0
                for kind in ("productive", "nonproductive", "waiting", "downtime")
            }
            for segment in log.segment_ids:
                if segment.end:
                    hours[segment.kind] += (
                        segment.end - segment.start
                    ).total_seconds() / 3600
            log.productive_hours = hours["productive"]
            log.nonproductive_hours = hours["nonproductive"]
            log.waiting_hours = hours["waiting"]
            log.downtime_hours = hours["downtime"]
            log.operating_hours = hours["productive"] + hours["nonproductive"]
            log.elapsed_hours = sum(hours.values())
            log.productivity_defined = hours["productive"] > 0
            log.productivity = (
                log.completed_quantity / hours["productive"]
                if hours["productive"]
                else 0
            )

    @api.model
    def _prepare_create_values(self, vals_list):
        values = super()._prepare_create_values(vals_list)
        for vals in values:
            if any(
                vals.get(field)
                for field in (
                    "actual_start",
                    "actual_end",
                    "approved_by_id",
                    "approved_at",
                    "segment_ids",
                )
            ):
                raise AccessError(
                    _(
                        "Execution times, segments and approval evidence are action-controlled."
                    )
                )
            assignment = self.env["equipment.operation.assignment"].browse(
                vals["assignment_id"]
            )
            assignment.check_access("read")
            if not self.env.su and assignment.operator_id != self.env.user:
                raise AccessError(
                    _("Only the assigned operator can create the operating log.")
                )
            if assignment.state != "reserved":
                raise ValidationError(_("The assignment is no longer active."))
            vals["location_id"] = assignment.location_id.id
            vals["company_id"] = assignment.company_id.id
        return values

    def write(self, vals):
        if set(vals) & {
            "assignment_id",
            "actual_start",
            "actual_end",
            "approved_by_id",
            "approved_at",
            "segment_ids",
        }:
            raise AccessError(
                _("Assignment, execution times and approval evidence are protected.")
            )
        editable = {
            "completed_quantity",
            "trips",
            "downtime_reason",
            "note",
            "end_value",
        }
        if set(vals) <= editable and all(
            log.state in ("draft", "running", "paused", "finished") for log in self
        ):
            self.check_access("write")
            return self._workflow_write(vals)
        return super().write(vals)

    @api.constrains("meter_id", "assignment_id", "location_id", "company_id")
    def _check_meter(self):
        for log in self:
            if log.meter_id and log.meter_id.equipment_id != log.equipment_id:
                raise ValidationError(
                    _("The meter must belong to the assigned equipment.")
                )
            if (
                log.location_id != log.assignment_id.location_id
                or log.company_id != log.assignment_id.company_id
            ):
                raise ValidationError(
                    _("Operating log must retain the assignment company and location.")
                )

    def _check_operator(self):
        self._require_group("group_operator")
        if not self.env.su and any(log.operator_id != self.env.user for log in self):
            raise AccessError(_("Only the assigned operator can execute this log."))

    def _record_meter(self, date, value):
        self.ensure_one()
        if self.meter_id:
            # Fixed, validated meter and values from this operator's assignment.
            # Operators cannot otherwise create immutable metering evidence.
            self.env["equipment.operation.meter.reading"].sudo().create(
                {
                    "meter_id": self.meter_id.id,
                    "company_id": self.company_id.id,
                    "date": date,
                    "value": value,
                    "source": "operation",
                    "operation_log_id": self.id,
                }
            )

    def action_start(self):
        self._check_operator()
        self._lock()
        if any(log.state != "draft" for log in self):
            raise UserError(_("Only draft logs can be started."))
        now = fields.Datetime.now()
        self.assignment_id._validate_reservation()
        for log in self:
            if log.order_id.state != "running":
                raise UserError(_("The supervisor must start the work order first."))
            if (
                not log.assignment_id.planned_start
                <= now
                < log.assignment_id.planned_end
            ):
                raise UserError(
                    _("Operation must start within the authorized assignment period.")
                )
            # Existence-only lookup prevents hidden site records bypassing actual overlap protection.
            if self.sudo().search_count(
                [
                    ("id", "!=", log.id),
                    ("actual_start", "!=", False),
                    "|",
                    ("actual_end", "=", False),
                    ("actual_end", ">", now),
                    "|",
                    ("equipment_id", "=", log.equipment_id.id),
                    ("operator_id", "=", log.operator_id.id),
                ],
                limit=1,
            ):
                raise ValidationError(
                    _("Equipment or operator already has an overlapping execution log.")
                )
            log._workflow_write(
                {
                    "state": "running",
                    "actual_start": now,
                    "date": fields.Datetime.context_timestamp(log, now).date(),
                }
            )
            log._record_meter(now, log.start_value)
            self.env["equipment.operation.time.segment"]._start_segment(
                log, now, "productive"
            )
            # A validated operator action may change only this equipment's status.
            log.equipment_id.sudo()._set_operation_state("operating")
        return True

    def _change_segment(self, kind, target):
        self._check_operator()
        self._lock()
        if any(log.state not in ("running", "paused") for log in self):
            raise UserError(_("This operating log is not active."))
        now = fields.Datetime.now()
        for log in self:
            if kind == "productive":
                log.assignment_id._validate_reservation()
            if now >= log.assignment_id.planned_end:
                raise UserError(_("The authorized period has ended. Finish the log."))
            log.segment_ids.filtered(lambda segment: not segment.end)._close_segment(
                now
            )
            self.env["equipment.operation.time.segment"]._start_segment(log, now, kind)
            log._workflow_write({"state": target})
            log.equipment_id.sudo()._set_operation_state(
                "operating" if target == "running" else "paused"
            )
        return True

    def action_pause(self):
        if any(log.state != "running" for log in self):
            raise UserError(_("Only running logs can be paused."))
        return self._change_segment("waiting", "paused")

    def action_resume(self):
        if any(log.state != "paused" for log in self):
            raise UserError(_("Only paused logs can be resumed."))
        return self._change_segment("productive", "running")

    def action_record_downtime(self):
        if any(not log.downtime_reason for log in self):
            raise ValidationError(_("Choose a downtime reason first."))
        return self._change_segment("downtime", "paused")

    def action_finish(self):
        self._check_operator()
        self._lock()
        self.equipment_id._lock()
        if any(log.state not in ("running", "paused") for log in self):
            raise UserError(_("Only active logs can be finished."))
        now = fields.Datetime.now()
        for log in self:
            if log.meter_id and log.end_value < log.start_value:
                raise ValidationError(
                    _("End reading cannot be lower than start reading.")
                )
            log.segment_ids.filtered(lambda segment: not segment.end)._close_segment(
                now
            )
            log._record_meter(now, log.end_value)
            log._workflow_write({"state": "finished", "actual_end": now})
            # A failure reported during execution must not be cleared by finishing.
            if log.equipment_id.operation_state in ("operating", "paused"):
                log.equipment_id.sudo()._set_operation_state("available")
        return True

    def action_submit(self):
        self._check_operator()
        return self._transition("submitted", {"finished"}, "group_operator")

    def action_approve(self):
        self._require_group("group_supervisor")
        self._lock()
        if any(log.state != "submitted" for log in self):
            raise UserError(_("Only submitted logs can be approved."))
        if any(log.operator_id == self.env.user for log in self):
            raise UserError(_("Operators cannot approve their own execution logs."))
        return self._workflow_write(
            {
                "state": "approved",
                "approved_by_id": self.env.uid,
                "approved_at": fields.Datetime.now(),
            }
        )


class TimeSegment(models.Model):
    _name = "equipment.operation.time.segment"
    _description = "Immutable Equipment Time Segment"
    _order = "start, id"
    _check_company_auto = True

    log_id = fields.Many2one(
        "equipment.operation.log", required=True, ondelete="cascade", index=True
    )
    company_id = fields.Many2one(related="log_id.company_id", store=True)
    location_id = fields.Many2one(related="log_id.location_id", store=True)
    operator_id = fields.Many2one(related="log_id.operator_id", store=True)
    start = fields.Datetime(required=True, index=True)
    end = fields.Datetime()
    kind = fields.Selection(
        [
            ("productive", "Productive"),
            ("nonproductive", "Nonproductive Operation"),
            ("waiting", "Waiting"),
            ("downtime", "Downtime"),
        ],
        required=True,
    )
    reason = fields.Char(readonly=True)
    _period = models.Constraint(
        'CHECK("end" IS NULL OR "end" >= start)',
        "Time segments cannot have negative duration.",
    )
    _start_unique = models.Constraint(
        "UNIQUE(log_id, start)", "Duplicate time segment start."
    )

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_("Time segments are created only by operating controls."))

    @api.model
    def _start_segment(self, log, start, kind):
        return super().create(
            {
                "log_id": log.id,
                "start": start,
                "kind": kind,
                "reason": log.downtime_reason if kind == "downtime" else False,
            }
        )

    def write(self, vals):
        raise AccessError(_("Time segments are action-controlled."))

    def _close_segment(self, end):
        if len(self) != 1 or self.end or end <= self.start:
            raise ValidationError(
                _("A single open segment and a later end time are required.")
            )
        return super().write({"end": end})

    @api.ondelete(at_uninstall=False)
    def _unlink_except_segment(self):
        raise UserError(_("Time segments are audit evidence and cannot be deleted."))


class OrderLogIntegration(models.Model):
    _inherit = "equipment.operation.order"

    log_ids = fields.One2many("equipment.operation.log", "order_id")
    completed_quantity = fields.Float(compute="_compute_approved_logs", store=True)
    productive_hours = fields.Float(compute="_compute_approved_logs", store=True)
    operating_hours = fields.Float(compute="_compute_approved_logs", store=True)

    @api.depends(
        "log_ids.state",
        "log_ids.completed_quantity",
        "log_ids.productive_hours",
        "log_ids.operating_hours",
    )
    def _compute_approved_logs(self):
        for order in self:
            approved = order.log_ids.filtered(lambda log: log.state == "approved")
            order.completed_quantity = sum(approved.mapped("completed_quantity"))
            order.productive_hours = sum(approved.mapped("productive_hours"))
            order.operating_hours = sum(approved.mapped("operating_hours"))

    def action_complete(self):
        self._require_group("group_supervisor")
        self._lock()
        for order in self:
            assignments = order.assignment_ids.filtered(lambda a: a.state == "reserved")
            if (
                order.state != "running"
                or not assignments
                or not order.log_ids
                or any(log.state != "approved" for log in order.log_ids)
            ):
                raise UserError(
                    _("Complete execution and approve all operating logs first.")
                )
            if assignments - order.log_ids.assignment_id:
                raise UserError(
                    _("Every assignment requires an approved operating log.")
                )
            order._workflow_write(
                {
                    "state": "completed",
                    "actual_end": max(order.log_ids.mapped("actual_end")),
                }
            )
            assignments._release("completed")
            request = order.request_id
            request._lock()
            if all(
                o.state in ("completed", "cancelled", "closed")
                for o in request.order_ids
            ):
                quantity = sum(request.order_ids.mapped("completed_quantity"))
                if quantity >= request.target_quantity:
                    request._workflow_write({"state": "completed"})
        return True

    def action_close(self):
        return self._transition("closed", {"completed"}, "group_supervisor")


class ReadingLogIntegration(models.Model):
    _inherit = "equipment.operation.meter.reading"

    operation_log_id = fields.Many2one(
        "equipment.operation.log", check_company=True, ondelete="restrict", index=True
    )

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class EquipmentCost(models.Model):
    _name = "equipment.operation.cost"
    _inherit = ["equipment.operation.document", "analytic.mixin"]
    _description = "Equipment Cost Estimate and Posted Expense Allocation"

    state = fields.Selection(
        [("draft", "Draft"), ("approved", "Approved"), ("reversed", "Reversed")],
        required=True,
        default="draft",
        readonly=True,
        tracking=True,
    )
    date = fields.Date(required=True, default=fields.Date.context_today, index=True)
    equipment_id = fields.Many2one(
        "maintenance.equipment",
        required=True,
        check_company=True,
        ondelete="restrict",
        index=True,
    )
    order_id = fields.Many2one(
        "equipment.operation.order", check_company=True, ondelete="restrict", index=True
    )
    basis = fields.Selection(
        [
            ("estimate", "Estimated"),
            ("standard", "Standard"),
            ("actual", "Posted Actual"),
        ],
        required=True,
        default="estimate",
        tracking=True,
    )
    kind = fields.Selection(
        [
            ("fuel", "Fuel / Energy"),
            ("labor", "Labor"),
            ("maintenance", "Maintenance"),
            ("rental", "Rental"),
            ("transport", "Transport"),
            ("depreciation", "Depreciation"),
            ("insurance", "Insurance"),
            ("overhead", "Allocated Overhead"),
            ("other", "Other"),
        ],
        required=True,
        default="other",
    )
    currency_id = fields.Many2one(related="company_id.currency_id", store=True)
    estimated_amount = fields.Monetary(currency_field="currency_id")
    source_line_id = fields.Many2one(
        "account.move.line", check_company=True, ondelete="restrict", index=True
    )
    allocation_ratio = fields.Float(required=True, default=1, digits=(16, 6))
    actual_amount = fields.Monetary(
        compute="_compute_actual", store=True, currency_field="currency_id"
    )
    allocation_key = fields.Char(compute="_compute_actual", store=True)
    reversal_reason = fields.Text(tracking=True)
    _ratio = models.Constraint(
        "CHECK(allocation_ratio > 0 AND allocation_ratio <= 1)",
        "Allocation ratio must be greater than zero and at most one.",
    )
    _estimate = models.Constraint(
        "CHECK(estimated_amount >= 0)", "Estimated cost cannot be negative."
    )
    _allocation_unique = models.Constraint(
        "UNIQUE(allocation_key)",
        "This expense is already allocated to this equipment and order.",
    )

    @api.model
    def _prepare_create_values(self, vals_list):
        values = super()._prepare_create_values(vals_list)
        if any("actual_amount" in vals or "allocation_key" in vals for vals in values):
            raise AccessError(
                _(
                    "Actual amounts and allocation identity are computed from accounting."
                )
            )
        return values

    @api.depends(
        "source_line_id",
        "source_line_id.balance",
        "source_line_id.parent_state",
        "basis",
        "allocation_ratio",
        "equipment_id",
        "order_id",
        "state",
    )
    def _compute_actual(self):
        for record in self:
            posted = (
                record.basis == "actual"
                and record.source_line_id.parent_state == "posted"
            )
            record.actual_amount = (
                record.currency_id.round(
                    record.source_line_id.balance * record.allocation_ratio
                )
                if posted
                else 0
            )
            record.allocation_key = (
                f"{record.source_line_id.id}:{record.equipment_id.id}:{record.order_id.id or 0}"
                if record.source_line_id and record.state != "reversed"
                else False
            )

    @api.constrains(
        "basis", "source_line_id", "equipment_id", "order_id", "location_id"
    )
    def _check_source(self):
        for record in self:
            if (record.basis == "actual") != bool(record.source_line_id):
                raise ValidationError(
                    _(
                        "Actual costs require a journal source; estimates and standards must not use one."
                    )
                )
            if (
                record.source_line_id
                and record.source_line_id.account_id.account_type
                not in ("expense", "expense_depreciation", "expense_direct_cost")
            ):
                raise ValidationError(
                    _(
                        "Allocate an expense journal line, not tax, payable, cash or revenue."
                    )
                )
            if (
                record.order_id
                and record.equipment_id
                not in record.order_id.assignment_ids.equipment_id
            ):
                raise ValidationError(
                    _("Equipment is not assigned to this work order.")
                )

    def write(self, vals):
        if set(vals) & {"actual_amount", "allocation_key", "currency_id"}:
            raise AccessError(
                _(
                    "Actual amounts and allocation identity are computed from accounting."
                )
            )
        if set(vals) == {"reversal_reason"}:
            self._require_finance()
            return self._workflow_write(vals)
        return super().write(vals)

    def _require_finance(self):
        self.check_access("write")
        if not self.env.su and not self.env.user.has_group(
            "equipment_operations_account.group_finance"
        ):
            raise AccessError(
                _("Only equipment cost accountants may approve or reverse allocations.")
            )

    @api.model
    def _read_group(
        self,
        domain,
        groupby=(),
        aggregates=(),
        having=(),
        offset=0,
        limit=None,
        order=None,
    ):
        monetary = any(
            a.startswith(("actual_amount:", "estimated_amount:")) for a in aggregates
        )
        if monetary and not {"company_id", "currency_id"}.intersection(groupby):
            currencies = super()._read_group(domain, ["currency_id"])
            if len(currencies) > 1:
                raise UserError(
                    _(
                        "Filter one currency or group by company/currency before summing costs."
                    )
                )
        return super()._read_group(
            domain, groupby, aggregates, having, offset, limit, order
        )

    def action_approve(self):
        self._require_finance()
        self._lock()
        self.source_line_id._lock_equipment_allocation()
        for record in self:
            if record.state != "draft":
                raise UserError(_("Only draft cost records can be approved."))
            if record.basis == "actual":
                if record.source_line_id.parent_state != "posted":
                    raise UserError(
                        _("Only posted accounting entries are actual financial costs.")
                    )
                # Check all allocations of the validated source, including hidden sites.
                allocated = sum(
                    self.sudo()
                    .search(
                        [
                            ("source_line_id", "=", record.source_line_id.id),
                            ("state", "=", "approved"),
                        ]
                    )
                    .mapped("allocation_ratio")
                )
                if allocated + record.allocation_ratio > 1.000001:
                    raise ValidationError(
                        _(
                            "Total allocation of this journal line would exceed 100 percent."
                        )
                    )
                amounts = sum(
                    self.sudo()
                    .search(
                        [
                            ("source_line_id", "=", record.source_line_id.id),
                            ("state", "=", "approved"),
                        ]
                    )
                    .mapped("actual_amount")
                )
                if (
                    abs(amounts + record.actual_amount)
                    > abs(record.source_line_id.balance)
                    + record.currency_id.rounding / 2
                ):
                    raise ValidationError(
                        _(
                            "Rounded allocations exceed the source expense. Adjust the allocation ratios."
                        )
                    )
            record._workflow_write({"state": "approved"})
        return True

    def action_reverse(self):
        self._require_finance()
        self._lock()
        self.source_line_id._lock_equipment_allocation()
        if any(
            record.state != "approved" or not record.reversal_reason for record in self
        ):
            raise UserError(
                _("Reverse an approved allocation with a documented reason.")
            )
        return self._workflow_write({"state": "reversed"})


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    equipment_operation_equipment_id = fields.Many2one(
        "maintenance.equipment", check_company=True, ondelete="restrict", index=True
    )
    equipment_operation_order_id = fields.Many2one(
        "equipment.operation.order", check_company=True, ondelete="restrict", index=True
    )
    equipment_allocation_revision = fields.Integer(default=0, readonly=True, copy=False)

    def _lock_equipment_allocation(self):
        if not self:
            return
        self.check_access("read")
        self.flush_recordset()
        self.env.cr.execute(
            "SELECT id FROM account_move_line WHERE id IN %s ORDER BY id FOR NO KEY UPDATE",
            (tuple(self.ids),),
        )
        self.env.cr.execute(
            "UPDATE account_move_line SET equipment_allocation_revision = equipment_allocation_revision + 1 WHERE id IN %s",
            (tuple(self.ids),),
        )
        self.invalidate_recordset()

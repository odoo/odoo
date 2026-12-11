from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import float_compare


BILLING_BASES = [
    ("operating", "Operating Hours"),
    ("productive", "Productive Hours"),
    ("quantity", "Approved Output Quantity"),
    ("fixed", "Fixed Operation"),
]


class OperationLog(models.Model):
    _inherit = "equipment.operation.log"

    service_product_id = fields.Many2one(
        "product.product",
        check_company=True,
        groups="equipment_operations_commercial.group_commercial",
    )
    billing_basis = fields.Selection(
        BILLING_BASES,
        default="operating",
        required=True,
        groups="equipment_operations_commercial.group_commercial",
    )
    sale_line_ids = fields.One2many(
        "sale.order.line",
        "equipment_operation_log_id",
        readonly=True,
        groups="equipment_operations_commercial.group_commercial",
    )

    def write(self, vals):
        if set(vals) <= {"service_product_id", "billing_basis"}:
            self._require_commercial()
            if any(log.sale_line_ids for log in self):
                raise UserError(
                    _("Commercial source data is frozen after quotation creation.")
                )
            return self._workflow_write(vals)
        return super().write(vals)

    def _require_commercial(self):
        self.check_access("write")
        if not self.env.su and not self.env.user.has_group(
            "equipment_operations_commercial.group_commercial"
        ):
            raise AccessError(
                _("Only equipment commercial officers can prepare billable services.")
            )

    def _billable_quantity(self, product, basis):
        self.ensure_one()
        if (
            self.state != "approved"
            or product.type != "service"
            or product.invoice_policy != "order"
        ):
            raise ValidationError(
                _(
                    "Use an approved log and an ordered-quantity invoiced service product."
                )
            )
        expected_uom = (
            self.uom_id
            if basis == "quantity"
            else self.env.ref("uom.product_uom_hour")
            if basis in ("operating", "productive")
            else product.uom_id
        )
        if product.uom_id != expected_uom:
            raise ValidationError(
                _("Service unit must match the approved billing basis.")
            )
        qty = {
            "operating": self.operating_hours,
            "productive": self.productive_hours,
            "quantity": self.completed_quantity,
            "fixed": 1.0,
        }.get(basis, 0)
        if qty <= 0:
            raise ValidationError(_("Approved billable quantity must be positive."))
        return qty

    def action_prepare_sale(self):
        self.ensure_one()
        self._require_commercial()
        self._lock()
        if self.sale_line_ids:
            sale = self.sale_line_ids.order_id
        else:
            if not self.order_id.request_id.customer_id:
                raise UserError(
                    _(
                        "External services require a customer. Internal work is not external revenue."
                    )
                )
            if not self.service_product_id:
                raise UserError(_("Select the service product and billing basis."))
            quantity = self._billable_quantity(
                self.service_product_id, self.billing_basis
            )
            self.order_id._lock()
            sale = self.env["sale.order"].search(
                [("equipment_operation_order_id", "=", self.order_id.id)], limit=1
            )
            if not sale:
                sale = self.env["sale.order"].create(
                    {
                        "partner_id": self.order_id.request_id.customer_id.id,
                        "company_id": self.company_id.id,
                        "equipment_operation_order_id": self.order_id.id,
                        "origin": self.order_id.name,
                    }
                )
            if sale.state not in ("draft", "sent"):
                raise UserError(
                    _("Prepare all billable logs before confirming the quotation.")
                )
            self.env["sale.order.line"].create(
                {
                    "order_id": sale.id,
                    "product_id": self.service_product_id.id,
                    "product_uom_qty": quantity,
                    "product_uom_id": self.service_product_id.uom_id.id,
                    "equipment_operation_log_id": self.id,
                    "equipment_billing_basis": self.billing_basis,
                }
            )
        return {
            "type": "ir.actions.act_window",
            "res_model": "sale.order",
            "res_id": sale.id,
            "view_mode": "form",
        }


class SaleOrder(models.Model):
    _inherit = "sale.order"

    equipment_operation_order_id = fields.Many2one(
        "equipment.operation.order",
        check_company=True,
        ondelete="restrict",
        copy=False,
        index=True,
    )
    _equipment_order_unique = models.Constraint(
        "UNIQUE(equipment_operation_order_id)",
        "A work order already has a service quotation.",
    )


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    equipment_operation_log_id = fields.Many2one(
        "equipment.operation.log",
        check_company=True,
        ondelete="restrict",
        copy=False,
        index=True,
    )
    equipment_billing_basis = fields.Selection(
        BILLING_BASES, default="operating", required=True
    )
    _equipment_log_unique = models.Constraint(
        "UNIQUE(equipment_operation_log_id)",
        "This approved operating log has already been billed or quoted.",
    )

    @api.model
    def _prepare_create_values(self, vals_list):
        values = super()._prepare_create_values(vals_list)
        if any(vals.get("equipment_operation_log_id") for vals in values):
            if not self.env.su and not self.env.user.has_group(
                "equipment_operations_commercial.group_commercial"
            ):
                raise AccessError(
                    _(
                        "Only equipment commercial officers can allocate approved log billing."
                    )
                )
        return values

    @api.constrains(
        "equipment_operation_log_id",
        "equipment_billing_basis",
        "product_id",
        "product_uom_qty",
        "order_id",
        "company_id",
    )
    def _check_equipment_billing(self):
        for line in self.filtered("equipment_operation_log_id"):
            log = line.equipment_operation_log_id
            expected = log._billable_quantity(
                line.product_id, line.equipment_billing_basis
            )
            if (
                line.order_id.equipment_operation_order_id != log.order_id
                or line.order_id.partner_id != log.order_id.request_id.customer_id
            ):
                raise ValidationError(
                    _(
                        "Service sale must match the work order and its external customer."
                    )
                )
            if float_compare(
                line.product_uom_qty,
                expected,
                precision_rounding=line.product_uom_id.rounding,
            ):
                raise ValidationError(
                    _("Sale quantity must equal the approved log billing basis.")
                )

    def write(self, vals):
        if (
            vals.get("equipment_operation_log_id")
            and not self.env.su
            and not self.env.user.has_group(
                "equipment_operations_commercial.group_commercial"
            )
        ):
            raise AccessError(
                _(
                    "Only equipment commercial officers can allocate approved log billing."
                )
            )
        if set(vals) & {
            "equipment_operation_log_id",
            "equipment_billing_basis",
            "product_id",
            "product_uom_qty",
            "product_uom_id",
            "order_id",
        } and self.filtered("equipment_operation_log_id"):
            raise UserError(
                _(
                    "Do not alter approved operating quantities. Use documented commercial correction procedures."
                )
            )
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_equipment_billing(self):
        if self.filtered("equipment_operation_log_id"):
            raise UserError(
                _(
                    "Retain operating billing allocations for audit. Cancel the quotation instead."
                )
            )

    def _prepare_invoice_line(self, **optional_values):
        vals = super()._prepare_invoice_line(**optional_values)
        if self.equipment_operation_log_id:
            vals.update(
                equipment_operation_equipment_id=self.equipment_operation_log_id.equipment_id.id,
                equipment_operation_order_id=self.equipment_operation_log_id.order_id.id,
            )
        return vals


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    equipment_operation_equipment_id = fields.Many2one(
        "maintenance.equipment", check_company=True, ondelete="restrict"
    )
    equipment_rental_start = fields.Datetime()
    equipment_rental_end = fields.Datetime()
    equipment_minimum_hours = fields.Float()
    equipment_fuel_responsibility = fields.Selection(
        [("supplier", "Supplier"), ("company", "Company")]
    )
    equipment_maintenance_responsibility = fields.Selection(
        [("supplier", "Supplier"), ("company", "Company")]
    )
    _equipment_rental_period = models.Constraint(
        "CHECK(equipment_rental_end IS NULL OR equipment_rental_start IS NULL OR equipment_rental_end > equipment_rental_start)",
        "Rental end must follow rental start.",
    )
    _equipment_minimum_hours = models.Constraint(
        "CHECK(equipment_minimum_hours >= 0)",
        "Minimum rental hours cannot be negative.",
    )

    def _prepare_account_move_line(self, move=False):
        vals = super()._prepare_account_move_line(move=move)
        if self.equipment_operation_equipment_id:
            vals["equipment_operation_equipment_id"] = (
                self.equipment_operation_equipment_id.id
            )
        return vals

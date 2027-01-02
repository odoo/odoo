# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.fields import Domain


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    is_delivery = fields.Boolean(string="Is a Delivery", default=False)
    product_qty = fields.Float(
        string="Product Qty", compute="_compute_product_qty", digits="Product Unit"
    )
    recompute_delivery_price = fields.Boolean(related="order_id.recompute_delivery_price")

    def _can_be_invoiced_alone(self):
        return super()._can_be_invoiced_alone() and not self.is_delivery

    @api.depends("product_id", "product_uom_id", "product_uom_qty")
    def _compute_product_qty(self):
        for line in self:
            if not line.product_id or not line.product_uom_id or not line.product_uom_qty:
                line.product_qty = 0.0
                continue
            line.product_qty = line.product_uom_id._compute_quantity(
                line.product_uom_qty, line.product_id.uom_id
            )

    @api.ondelete(at_uninstall=False)
    def _unlink_remove_carrier(self):
        self.filtered("is_delivery").order_id.carrier_id = False

    def _is_delivery(self):
        self.ensure_one()
        return self.is_delivery

    def _prepare_invoice_line(self, **optional_values):
        res = super()._prepare_invoice_line(**optional_values)
        delivery_account = self.is_delivery and self.company_id.delivery_account_id
        if delivery_account and "account_id" not in optional_values:
            res["account_id"] = self.order_id.fiscal_position_id.map_account(delivery_account).id
        return res

    def _get_accrual_domain(self, date=False):
        """Reused by account.accrued.orders.wizard and stock_account's
        Stock Valuation report."""
        domain = super()._get_accrual_domain(date)
        return Domain.AND([domain, [("is_delivery", "=", False)]])

    def _get_invalid_delivery_weight_lines(self):
        """Retrieve lines containing physical products with no weight defined."""
        return self.filtered(
            lambda line: (
                line.product_qty > 0
                and line.product_id.type not in ("service", "combo")
                and line.product_id.weight == 0
            )
        )

    # override to allow deletion of delivery line in a confirmed order
    def _check_line_unlink(self):
        """
        Extend the allowed deletion policy of SO lines.

        Lines that are delivery lines can be deleted from a confirmed order.

        :rtype: recordset sale.order.line
        :returns: set of lines that cannot be deleted
        """
        undeletable_lines = super()._check_line_unlink()
        return undeletable_lines.filtered(lambda line: not line.is_delivery)

    def _compute_pricelist_item_id(self):
        delivery_lines = self.filtered("is_delivery")
        super(SaleOrderLine, self - delivery_lines)._compute_pricelist_item_id()
        delivery_lines.pricelist_item_id = False

    def _compute_price_unit(self):
        """Override of `sale` to keep the price that the delivery method set on delivery lines."""
        delivery_lines = self.filtered("is_delivery")
        super(SaleOrderLine, self - delivery_lines)._compute_price_unit()

    def _compute_tax_ids(self):
        """Override of `sale` to apply the taxes of the delivery method on delivery lines."""
        delivery_lines = self.filtered(lambda line: line.is_delivery and not line.product_id)
        super(SaleOrderLine, self - delivery_lines)._compute_tax_ids()
        # Keep the taxes set by marketplaces on orders without delivery method
        for line in delivery_lines.filtered("order_id.carrier_id"):
            line.tax_ids = line.order_id._get_delivery_line_taxes(line.order_id.carrier_id)

    def _compute_invoice_policy(self):
        """Override of `sale` to invoice delivery lines on ordered quantities, as nothing ever sets
        their delivered quantity."""
        delivery_lines = self.filtered("is_delivery")
        super(SaleOrderLine, self - delivery_lines)._compute_invoice_policy()
        delivery_lines.invoice_policy = "order"

    def _search_invoice_policy(self, operator, value):
        if operator != "in":
            return NotImplemented
        domain = Domain("is_delivery", "=", False) & super()._search_invoice_policy(operator, value)
        if "order" in value:
            domain |= Domain("is_delivery", "=", True)
        return domain

from odoo import api, fields, models


ALLOCATED_VALUE_FIELDS = {"eid_available_value", "eid_reserved_value"}


class StockQuant(models.Model):
    _inherit = "stock.quant"

    eid_available_value = fields.Monetary(
        string="Allocated Free Stock Value", currency_field="currency_id",
        compute="_compute_eid_allocated_values", compute_sudo=False,
        groups="stock.group_stock_manager",
        help="Current native quant value less its proportion allocated to reservations. "
             "This is a current-cost allocation, not reservation-specific or historical valuation.",
    )
    eid_reserved_value = fields.Monetary(
        string="Allocated Reserved Stock Value", currency_field="currency_id",
        compute="_compute_eid_allocated_values", compute_sudo=False,
        groups="stock.group_stock_manager",
        help="Current native quant value divided by its quantity, multiplied by reserved quantity. "
             "Native product/lot valuation is retained; no independent revaluation is performed.",
    )

    @api.depends("value", "quantity", "reserved_quantity")
    def _compute_eid_allocated_values(self):
        for quant in self:
            if not quant.quantity:
                # Native quant valuation is zero at zero quantity. Avoid a
                # zero denominator without inventing a unit cost.
                quant.eid_reserved_value = 0.0
                quant.eid_available_value = 0.0
                continue
            reserved_value = quant.value * quant.reserved_quantity / quant.quantity
            quant.eid_reserved_value = reserved_value
            # Do not clamp negative balances or over-reservation exceptions;
            # the two allocations must reconcile to native current value.
            quant.eid_available_value = quant.value - reserved_value

    def _read_group_select(self, aggregate_spec, query):
        field_name, _, aggregator = aggregate_spec.partition(":")
        if field_name in ALLOCATED_VALUE_FIELDS and aggregator in {"sum", "sum_currency"}:
            self._check_field_access(self._fields[field_name], "read")
            # Native stock.quant.value uses this same recordset aggregation
            # pattern to sum computed native valuations under normal access.
            return super()._read_group_select("id:recordset", query)
        return super()._read_group_select(aggregate_spec, query)

    def _read_group_postprocess_aggregate(self, aggregate_spec, raw_values):
        field_name, _, aggregator = aggregate_spec.partition(":")
        if field_name in ALLOCATED_VALUE_FIELDS and aggregator in {"sum", "sum_currency"}:
            column = super()._read_group_postprocess_aggregate("id:recordset", raw_values)
            return (sum(records.mapped(field_name)) for records in column)
        return super()._read_group_postprocess_aggregate(aggregate_spec, raw_values)

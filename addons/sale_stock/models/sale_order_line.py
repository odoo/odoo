# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, time, timedelta
from collections import defaultdict

from odoo import api, fields, models, _
from odoo.fields import Domain
from odoo.tools import float_compare, float_is_zero
from odoo.exceptions import UserError


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    qty_delivered_method = fields.Selection(selection_add=[('stock_move', 'Stock Moves')])
    route_ids = fields.Many2many('stock.route', string='Routes', domain=[('sale_selectable', '=', True)], ondelete='restrict')
    move_ids = fields.One2many('stock.move', 'sale_line_id', string='Stock Moves')
    forecast_expected_date = fields.Datetime(compute='_compute_qty_at_date')
    free_qty_today = fields.Float(compute='_compute_qty_at_date', digits='Product Unit')
    warehouse_id = fields.Many2one('stock.warehouse', compute='_compute_warehouse_id', store=True)
    qty_to_deliver = fields.Float(compute='_compute_qty_to_deliver', digits='Product Unit')
    is_mto = fields.Boolean(compute='_compute_is_mto')
    display_qty_widget = fields.Boolean(compute='_compute_qty_to_deliver')
    customer_lead = fields.Integer(store=True, readonly=False, inverse='_inverse_customer_lead')

    @api.depends('route_ids', 'order_id.warehouse_id', 'product_id')
    def _compute_warehouse_id(self):
        for line in self:
            line.warehouse_id = line.order_id.warehouse_id
            if line.route_ids:
                domain = [
                    ('location_dest_id', 'in', line.order_id.partner_shipping_id.property_stock_customer.ids),
                    ('action', '!=', 'push'),
                ]
                # prefer rules on the route itself even if they pull from a different warehouse than the SO's
                rules = sorted(
                    self.env['stock.rule'].search(
                        domain=Domain.AND([[('route_id', 'in', line.route_ids.ids)], domain]),
                        order='route_sequence, sequence'
                    ),
                    # if there are multiple rules on the route, prefer those that pull from the SO's warehouse
                    # or those that are not warehouse specific
                    key=lambda rule: 0 if rule.location_src_id.warehouse_id in (False, line.order_id.warehouse_id) else 1
                )
                if rules:
                    line.warehouse_id = rules[0].location_src_id.warehouse_id

    @api.depends('is_storable', 'product_uom_qty', 'qty_delivered', 'state', 'move_ids', 'product_uom_id')
    def _compute_qty_to_deliver(self):
        """Compute the visibility of the inventory widget."""
        for line in self:
            line.qty_to_deliver = line.product_uom_qty - line.qty_delivered
            if line.state in ('draft', 'sent', 'sale') and line.is_storable and line.product_uom_id and line.qty_to_deliver > 0:
                if line.state == 'sale' and all(m.state in ['done', 'cancel'] for m in line.move_ids):
                    line.display_qty_widget = False
                else:
                    line.display_qty_widget = True
            else:
                line.display_qty_widget = False

    def _read_qties(self, date, wh_id):
        # sudo needed in case cross company warehouse
        return self.mapped('product_id').with_context(to_date=date, warehouse_id=wh_id).sudo().read([
            'qty_available',
            'free_qty',
            'virtual_available',
        ])

    @api.depends(
        'product_id', 'customer_lead', 'product_uom_qty', 'product_uom_id', 'order_id.commitment_date',
        'move_ids', 'move_ids.forecast_expected_date', 'move_ids.forecast_availability',
        'warehouse_id')
    def _compute_qty_at_date(self):
        """ Compute the quantity forecasted of product at delivery date. There are
        two cases:
         1. The quotation has a commitment_date, we take it as delivery date
         2. The quotation hasn't commitment_date, we compute the estimated delivery
            date based on lead time"""
        treated = self.browse()
        all_move_ids = {
            move.id
            for line in self
            if line.state == 'sale'
            for move in line.move_ids | self.env['stock.move'].browse(line.move_ids._rollup_move_origs())
            if move.product_id == line.product_id
        }
        all_moves = self.env['stock.move'].browse(all_move_ids)
        forecast_expected_date_per_move = dict(all_moves.mapped(lambda m: (m.id, m.forecast_expected_date)))
        # If the state is already in sale the picking is created and a simple forecasted quantity isn't enough
        # Then used the forecasted data of the related stock.move
        for line in self.filtered(lambda l: l.state == 'sale'):
            if not line.display_qty_widget:
                continue
            moves = line.move_ids | self.env['stock.move'].browse(line.move_ids._rollup_move_origs())
            moves = moves.filtered(
                lambda m: m.product_id == line.product_id and m.state not in ('cancel', 'done'))
            line.forecast_expected_date = max(
                (
                    forecast_expected_date_per_move[move.id]
                    for move in moves
                    if forecast_expected_date_per_move[move.id]
                ),
                default=False,
            )
            line.qty_available_today = 0
            line.free_qty_today = 0
            for move in moves:
                line.qty_available_today += move.uom_id._compute_quantity(move.quantity, line.product_uom_id)
                line.free_qty_today += move.product_id.uom_id._compute_quantity(move.forecast_availability, line.product_uom_id)
            line.scheduled_date = line.order_id.commitment_date or line._expected_date()
            line.virtual_available_at_date = False
            treated |= line

        qty_processed_per_product = defaultdict(lambda: 0)
        grouped_lines = defaultdict(lambda: self.env['sale.order.line'])
        # We first loop over the SO lines to group them by warehouse and schedule
        # date in order to batch the read of the quantities computed field.
        for line in self.filtered(lambda l: l.state in ('draft', 'sent')):
            if not (line.product_id and line.display_qty_widget):
                continue
            grouped_lines[line.warehouse_id, line.order_id.commitment_date or line._expected_date()] |= line

        for (warehouse, scheduled_date), lines in grouped_lines.items():
            product_qties = lines._read_qties(scheduled_date, warehouse.id)
            qties_per_product = {
                product['id']: (product['qty_available'], product['free_qty'], product['virtual_available'])
                for product in product_qties
            }
            for line in lines:
                line.scheduled_date = scheduled_date
                qty_available_today, free_qty_today, virtual_available_at_date = qties_per_product[line.product_id.id]
                line.qty_available_today = qty_available_today - qty_processed_per_product[line.product_id.id]
                line.free_qty_today = free_qty_today - qty_processed_per_product[line.product_id.id]
                line.virtual_available_at_date = virtual_available_at_date - qty_processed_per_product[line.product_id.id]
                line.forecast_expected_date = False
                product_qty = line.product_uom_qty
                if line.product_uom_id and line.product_id.uom_id and line.product_uom_id != line.product_id.uom_id:
                    line.qty_available_today = line.product_id.uom_id._compute_quantity(line.qty_available_today, line.product_uom_id)
                    line.free_qty_today = line.product_id.uom_id._compute_quantity(line.free_qty_today, line.product_uom_id)
                    line.virtual_available_at_date = line.product_id.uom_id._compute_quantity(line.virtual_available_at_date, line.product_uom_id)
                    product_qty = line.product_uom_id._compute_quantity(product_qty, line.product_id.uom_id)
                qty_processed_per_product[line.product_id.id] += product_qty
            treated |= lines
        remaining = (self - treated)
        remaining.virtual_available_at_date = False
        remaining.scheduled_date = False
        remaining.forecast_expected_date = False
        remaining.free_qty_today = False
        remaining.qty_available_today = False

    @api.depends('product_id', 'route_ids', 'warehouse_id', 'product_id.route_ids')
    def _compute_is_mto(self):
        """ Verify the route of the product based on the warehouse
            set 'is_available' at True if the product availability in stock does
            not need to be verified, which is the case in MTO, Drop-Shipping
        """
        self.is_mto = False
        for line in self:
            if not line.display_qty_widget:
                continue
            product = line.product_id
            product_routes = line.route_ids or (product.route_ids + product.categ_id.total_route_ids)

            # Check MTO. sudo needed in case cross-company warehouse
            mto_route = line.warehouse_id.sudo().mto_pull_id.route_id
            if not mto_route:
                try:
                    mto_route = self.env['stock.warehouse']._find_or_create_global_route('stock.route_warehouse0_mto', _('Replenish on Order (MTO)'), create=False)
                except UserError:
                    # if route MTO not found in ir_model_data, we treat the product as in MTS
                    pass

            if mto_route and mto_route in product_routes:
                line.is_mto = True
            else:
                line.is_mto = False

    def _get_consu_qty_delivered_method(self):
        return 'stock_move'

    @api.depends('move_ids.state', 'move_ids.location_dest_usage', 'move_ids.quantity', 'move_ids.uom_id')
    def _compute_qty_delivered(self):
        super()._compute_qty_delivered()

    def _prepare_qty_delivered(self):
        delivered_qties = super()._prepare_qty_delivered()
        for line in self:  # TODO: maybe one day, this should be done in SQL for performance sake
            if line.qty_delivered_method == 'stock_move':
                qty = 0.
                if line.order_id.sudo().warehouse_id.company_id != self.order_id.company_id:
                    # If the selected warehouse belongs to another company, need to fetch their moves regardless.
                    line = line.sudo()
                outgoing_moves, incoming_moves = line._get_outgoing_incoming_moves()
                for move in outgoing_moves:
                    if move.state != 'done':
                        continue
                    qty += move.uom_id._compute_quantity(move.quantity, line.product_uom_id, rounding_method='HALF-UP')
                for move in incoming_moves:
                    # An unlinked move coming from a customer is still a real return, only skip unlinked non-returns (dropship receipts).
                    if move.state != 'done' or (
                        not move.origin_returned_move_id
                        and not move.location_id._is_outgoing()
                        and line.product_uom_qty > 0
                        and not move.picking_id.return_id
                    ):
                        continue
                    qty -= move.uom_id._compute_quantity(move.quantity, line.product_uom_id, rounding_method='HALF-UP')

                delivered_qties[line] += qty
        return delivered_qties

    def _compute_invoice_status(self):
        def check_moves_state(moves):
            # All moves states are either 'done' or 'cancel', and there is at least one 'done'
            at_least_one_done = False
            for move in moves:
                if move.state not in ['done', 'cancel']:
                    return False
                at_least_one_done = at_least_one_done or move.state == 'done'
            return at_least_one_done
        super()._compute_invoice_status()
        precision = self.env['decimal.precision'].precision_get('Product Unit')
        for line in self:
            # We handle the following specific situation: a physical product is partially delivered,
            # but we would like to set its invoice status to 'Fully Invoiced'. The use case is for
            # products sold by weight, where the delivered quantity rarely matches exactly the
            # quantity ordered.
            if (
                line.state == 'sale'
                and line.invoice_status == 'no'
                and line.product_id.type in ['consu', 'product']
                and line.product_id.invoice_policy == 'delivery'
                and line.move_ids
                and check_moves_state(line.move_ids)
                and not float_is_zero(line.qty_delivered, precision_digits=precision)
            ):
                line.invoice_status = 'invoiced'

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.filtered(
            lambda line: line.state == 'sale' and line.product_id.type == 'consu'
        )._action_launch_stock_rule()
        return lines

    def write(self, vals):
        lines = self.env['sale.order.line']
        if 'product_uom_qty' in vals:
            lines = self.filtered(lambda r: r.state == 'sale' and not r.is_expense)

        previous_product_uom_qty = {line.id: line.product_uom_qty for line in lines}
        res = super().write(vals)
        if lines:
            lines._action_launch_stock_rule(previous_product_uom_qty=previous_product_uom_qty)
        return res

    @api.depends('move_ids', 'move_ids.value', 'move_ids.picking_id.state')
    def _compute_purchase_price(self):
        line_ids_to_pass = set()
        for line in self:
            line = line.with_company(line.company_id)
            product = line.product_id
            if not line.has_valued_move_ids():
                line_ids_to_pass.add(line.id)
            elif line.product_id and line.product_id.categ_id and line.product_id.categ_id.property_cost_method != 'standard':
                # don't overwrite any existing value unless non-standard cost method
                qty_from_delivery = line.qty_delivered
                done_moves = line.move_ids.filtered(lambda m: m.state == 'done')
                if qty_from_delivery <= 0 or not any(move.is_out or move.is_dropship for move in done_moves):
                    purch_price = product.standard_price
                else:
                    price_unit_from_delivery = done_moves._get_price_unit_delivery(product=product)
                    price_unit_from_delivery = line.product_id.uom_id._compute_price(price_unit_from_delivery, product.uom_id)
                    qty_from_std_price = max(line.product_uom_qty - qty_from_delivery, 0)
                    purch_price = (qty_from_delivery * price_unit_from_delivery + qty_from_std_price * product.standard_price) / (qty_from_delivery + qty_from_std_price)
                purch_price_uom = line.product_id.uom_id._compute_price(purch_price, line.product_uom_id)
                line.purchase_price = line._convert_to_sol_currency(
                    purch_price_uom,
                    product.cost_currency_id,
                )
            elif not line.product_uom_qty and line.qty_delivered:
                # if line added from delivery and standard price, pass to super
                line_ids_to_pass.add(line.id)
        return super(SaleOrderLine, self.browse(line_ids_to_pass))._compute_purchase_price()

    @api.depends('move_ids')
    def _compute_product_updatable(self):
        super()._compute_product_updatable()
        for line in self:
            if line.move_ids.filtered(lambda m: m.state != 'cancel'):
                line.product_updatable = False

    @api.onchange('product_uom_qty', 'product_uom_id')
    def _onchange_product_uom_qty_warning(self):
        if whole_qty := self.product_id._get_whole_serial_quantity(self.product_uom_qty, self.product_uom_id):
            self.product_uom_qty = whole_qty
            return {
                'warning': {
                    'title': self.env._("Fractional quantity"),
                    'message': self.env._("Products tracked by serial numbers cannot be sold in fractional amounts."
                                          " The quantity has been rounded up."),
                }
            }

    def _inverse_customer_lead(self):
        for line in self:
            if line.state == 'sale' and not line.order_id.commitment_date:
                # Propagate deadline on related stock move
                line.move_ids.date_deadline = line.order_id.date_order + timedelta(days=line.customer_lead or 0.0)

    def _prepare_procurement_values(self):
        """ Prepare specific key for moves or other components that will be created from a stock rule
        coming from a sale order line. This method could be override in order to add other custom key that could
        be used in move/po creation.
        """
        values = super()._prepare_procurement_values()
        self.ensure_one()
        # Use the delivery date if there is else use date_order and lead time
        date_deadline = self.order_id.commitment_date or self._expected_date()
        if not self.order_id.commitment_date and self.order_id.picking_policy == 'one':
            date_deadline = self.order_id.expected_date
        date_planned = date_deadline - timedelta(days=self.order_id.company_id.security_lead)
        values.update({
            'origin': self.order_id.name,
            'reference_ids': self.order_id.stock_reference_ids,
            'sale_line_id': self.id,
            'date_planned': date_planned,
            'date_deadline': date_deadline,
            'route_ids': self.route_ids,
            'warehouse_id': self.sudo().warehouse_id,  # sudo() in case cross-company warehouse
            'partner_id': self.order_id.partner_shipping_id.id,
            'forecasted_location_id': self._get_location_final(),
            'product_description_variants': self.with_context(lang=self.order_id.partner_id.lang)._get_sale_order_line_multiline_description_variants().strip(),
            'company_id': self.sudo().warehouse_id.company_id or self.order_id.company_id,  # sudo() in case cross-company warehouse
            'sequence': self.sequence,
            'never_product_template_attribute_value_ids': self.product_no_variant_attribute_value_ids,
            'packaging_uom_id': self.product_uom_id,
        })
        return values

    def _get_location_final(self):
        # Can be overriden for inter-company transactions.
        self.ensure_one()
        return self.order_id.partner_shipping_id.property_stock_customer

    def _get_qty_procurement(self, previous_product_uom_qty=False):
        self.ensure_one()
        qty = 0.0
        outgoing_moves, incoming_moves = self._get_outgoing_incoming_moves(strict=False)
        for move in outgoing_moves:
            qty_to_compute = move.quantity if move.state == 'done' else move.product_uom_qty
            qty += move.uom_id._compute_quantity(qty_to_compute, self.product_uom_id, rounding_method='HALF-UP')
        for move in incoming_moves:
            qty_to_compute = move.quantity if move.state == 'done' else move.product_uom_qty
            qty -= move.uom_id._compute_quantity(qty_to_compute, self.product_uom_id, rounding_method='HALF-UP')
        return qty

    def _get_remaining_qty_for_step(self, step_key, excluded_moves=None):
        """ Quantity (product uom) still to deliver / to return at the step
        `step_key` (see `stock.move._get_order_remaining_qty`). """
        self.ensure_one()
        ordered = self.product_uom_id._compute_quantity(self.product_uom_qty, self.product_id.uom_id)
        return self.move_ids._get_order_remaining_qty(ordered, step_key, ('to', 'customer'), excluded_moves)

    def _get_linked_delivery_move_vals(self, step_key):
        """ Values making a move of the delivery flow linked by hand to the
        line (Source Document of the transfer) look like the moves of its
        procurements, at every step (pick, pack, delivery):
        a quantity added later on the line, or the moves pushed from it to the
        next step, are then merged with the existing moves instead of adding
        new lines in the transfer (see `_prepare_merge_moves_distinct_fields`).
        Returns are left as they are.
        """
        self.ensure_one()
        values = self._prepare_procurement_values()
        location_final = self._get_location_final()
        rule = self.env['stock.rule']._get_rule(self.product_id, location_final, values)
        if not rule or step_key == ('from', 'customer'):
            return {}
        date_deadline = values.get('date_deadline') and (
            fields.Datetime.to_datetime(values['date_deadline']) - timedelta(days=rule.delay or 0))
        vals = {
            'forecasted_location_id': location_final.id,
            'date_deadline': date_deadline or False,
        }
        if step_key == ('to', 'customer'):
            vals['propagate_cancel'] = rule.propagate_cancel
        return vals

    def _get_outgoing_incoming_moves(self, strict=True):
        """ Return the outgoing and incoming moves of the sale order line.
            @param strict: If True, only consider the moves that are strictly delivered to the customer (old behavior).
                           If False, consider the moves that were created through the initial rule of the delivery route,
                           to support the new push mechanism.
        """
        outgoing_moves_ids = set()
        incoming_moves_ids = set()

        moves = self.move_ids.filtered(lambda m: m.location_dest_usage != 'inventory' and self.product_id == m.product_id)
        if moves and not strict:
            # The first move created was the one created from the intial rule that started it all.
            # Look at every move ever created for this line, including cancelled ones: if the
            # triggering move gets cancelled later on (e.g. SO cancellation), the rule that started
            # the chain must stay the same, otherwise remaining done moves get wrongly re-classified.
            sorted_moves = moves.sorted('id')
            triggering_rule_ids = []
            seen_wh_ids = set()
            for move in sorted_moves:
                # A move without warehouse (created by a rule without warehouse) does not start a new chain
                if move.warehouse_id.id not in seen_wh_ids and move.rule_id and (move.warehouse_id or not triggering_rule_ids):
                    triggering_rule_ids.append(move.rule_id.id)
                    seen_wh_ids.add(move.warehouse_id.id)
        moves = moves.filtered(lambda m: m.state != 'cancel')
        if self.env.context.get('accrual_entry_date'):
            accrual_date = fields.Date.from_string(self.env.context['accrual_entry_date'])
            moves = moves.filtered(lambda r: fields.Date.context_today(r, r.date) <= accrual_date)

        for move in moves:
            # Interco transit to interco transit is both a dropship and a dropship return
            if (not move._is_dropshipped_returned() or (move._is_dropshipped() and not move._is_return())) and (
                (strict and move.location_dest_id._is_outgoing()) or (
                not strict and move.rule_id.id in triggering_rule_ids and
                (move.forecasted_location_id or move.location_dest_id)._is_outgoing()
            ) or (
                # Moves linked by hand to the line (Source Document of the
                # transfer) have no rule: count the ones delivering the customer
                not strict and not move.rule_id and move.location_dest_id._is_outgoing()
            )):
                if not move.origin_returned_move_id or (move.origin_returned_move_id and move.to_refund):
                    outgoing_moves_ids.add(move.id)
            elif move.to_refund and (
                (strict and move._is_incoming() or move.location_id._is_outgoing()) or (
                not strict and move.rule_id.id in triggering_rule_ids and
                (move.forecasted_location_id or move.location_dest_id).usage == 'internal'
            )):
                incoming_moves_ids.add(move.id)

        return self.env['stock.move'].browse(outgoing_moves_ids), self.env['stock.move'].browse(incoming_moves_ids)

    def _prepare_reference_vals(self):
        return {
            'name': self.order_id.name,
            'sale_ids': [(4, self.order_id.id)],
        }

    def _create_procurements(self, product_qty, procurement_uom, values):
        self.ensure_one()
        origin = self.order_id.name
        if self.order_id.company_id != self.sudo().warehouse_id.company_id:
            origin += f" ({self.order_id.company_id.name})"
        return [self.env['stock.rule'].Procurement(
            self.product_id, product_qty, procurement_uom, self._get_location_final(),
            self.product_id.display_name, origin, self.order_id.company_id, values)]

    def _action_launch_stock_rule(self, *, previous_product_uom_qty=False):
        """
        Launch procurement run method with required/custom fields generated by a
        sale order line. procurement will launch '_run_pull', '_run_buy' or '_run_manufacture'
        depending on the sale order line product rule.
        """
        if self.env.context.get("skip_procurement"):
            return True
        precision = self.env['decimal.precision'].precision_get('Product Unit')
        procurements = []
        for line in self:
            line = line.with_company(line.company_id)
            if line.state != 'sale' or line.order_id.locked or line.product_id.type != 'consu':
                continue
            qty = line._get_qty_procurement(previous_product_uom_qty)
            if float_compare(qty, line.product_uom_qty, precision_digits=precision) == 0:
                continue

            references = line.order_id.stock_reference_ids
            if not references:
                self.env['stock.reference'].create(line._prepare_reference_vals())

            values = line._prepare_procurement_values()
            product_qty = line.product_uom_qty - qty

            line_uom = line.product_uom_id
            quant_uom = line.product_id.uom_id
            product_qty, procurement_uom = line_uom._adjust_uom_quantities(product_qty, quant_uom)
            procurements += line._create_procurements(product_qty, procurement_uom, values)
        if procurements:
            self.env['stock.rule'].run(procurements)

        # This next block is currently needed only because the scheduler trigger is done by picking confirmation rather than stock.move confirmation
        orders = self.mapped('order_id')
        for order in orders:
            pickings_to_confirm = order.picking_ids.filtered(lambda p: p.state not in ['cancel', 'done'])
            if pickings_to_confirm:
                # Trigger the Scheduler for Pickings
                pickings_to_confirm.action_confirm()
        return True

    def _update_line_quantity(self, values):
        precision = self.env['decimal.precision'].precision_get('Product Unit')
        line_products = self.filtered(lambda l: l.product_id.type == 'consu')
        if line_products.mapped('qty_delivered') and float_compare(values['product_uom_qty'], max(line_products.mapped('qty_delivered')), precision_digits=precision) == -1:
            raise UserError(_('The ordered quantity of a sale order line cannot be decreased below the amount already delivered. Instead, create a return in your inventory.'))
        super(SaleOrderLine, self)._update_line_quantity(values)

    #=== HOOKS ===#

    def _get_product_catalog_lines_data(self, *args, **kwargs) -> dict:
        """Override of `sale` to add the delivered quantity."""
        return {
            **super()._get_product_catalog_lines_data(*args, **kwargs),
            "deliveredQty": sum(
                self.mapped(
                    lambda line: line.product_uom_id._compute_quantity(
                        qty=line.qty_delivered, to_unit=self._get_product_uom()
                    )
                )
            ),
        }

    def _is_returnable(self):
        """Return whether this line contains a product eligible for return."""
        self.ensure_one()
        return (
            self.product_type == "consu"
            and self._is_product_line()
            and self.has_valued_move_ids()
            and not self.combo_item_id
        )

    def has_valued_move_ids(self):
        return any(move.state not in ('cancel', 'draft') for move in self.move_ids)

    def _get_accrual_domain(self, date=False):
        """ Override of `sale` to also match lines whose delivery (stock moves) settled after
        `date`: nothing left to accrue today, but there was a delivery-side mismatch back then.
        """
        domain = super()._get_accrual_domain(date)
        if date:
            # `self._get_accrual_domain()` (no date) gives the same eligibility restrictions
            # `domain` was built with, without the OR'd candidate-matching; ANDing the stock
            # move check onto it, then OR'ing that onto `domain`, extends the OR'd candidates
            # with a delivery-side one without duplicating the eligibility restrictions here.
            domain |= self._get_accrual_domain() & Domain([
                ("move_ids.date", ">", datetime.combine(date, time.max)),
            ])
        return domain

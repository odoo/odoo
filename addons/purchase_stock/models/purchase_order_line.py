# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, time
from dateutil.relativedelta import relativedelta

from odoo import SUPERUSER_ID, api, Command, fields, models, _
from odoo.fields import Domain
from odoo.tools import SQL
from odoo.exceptions import UserError


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    def _ondelete_stock_moves(self):
        modified_fields = ['qty_received_manual', 'qty_received_method']
        self.flush_recordset(fnames=['qty_received', *modified_fields])
        self.invalidate_recordset(fnames=modified_fields, flush=False)
        query = SQL('''
            UPDATE %s
            SET qty_received_manual = qty_received, qty_received_method = 'manual'
            WHERE id IN %s
        ''', SQL.identifier(self._table), self._ids or (None,))
        self.env.execute_query(query)
        self.modified(modified_fields)

    qty_received_method = fields.Selection(selection_add=[('stock_moves', 'Stock Moves')],
                                           ondelete={'stock_moves': _ondelete_stock_moves})

    move_ids = fields.One2many('stock.move', 'purchase_line_id', string='Reservation', readonly=True, copy=False)
    orderpoint_id = fields.Many2one('stock.warehouse.orderpoint', 'Orderpoint', copy=False, index='btree_not_null', ondelete='set null')
    move_dest_ids = fields.Many2many('stock.move', 'stock_move_created_purchase_line_rel', 'created_purchase_line_id', 'move_id', 'Downstream moves alt')
    product_description_variants = fields.Char('Custom Description')
    propagate_cancel = fields.Boolean('Propagate cancellation', default=True)
    forecasted_issue = fields.Boolean(compute='_compute_forecasted_issue')
    is_storable = fields.Boolean(related='product_id.is_storable')
    forecasted_location_id = fields.Many2one('stock.location', 'Forecasted Location', help='Location used in the computation of the forecast.')
    date_promised = fields.Datetime('Promised Date', help="Delivery Date promised by the vendor. If the vendor delivers products after this date, their On-Time rate will be negatively impacted.")

    def _compute_qty_received_method(self):
        super(PurchaseOrderLine, self)._compute_qty_received_method()
        for line in self.filtered(lambda l: not l.display_type):
            if line.product_id.type == 'consu':
                line.qty_received_method = 'stock_moves'

    def _get_po_line_moves(self):
        self.ensure_one()
        moves = self.move_ids.filtered(lambda m: m.product_id == self.product_id)
        if self.env.context.get('accrual_entry_date'):
            accrual_date = fields.Date.from_string(self.env.context['accrual_entry_date'])
            moves = moves.filtered(lambda r: fields.Date.context_today(r, r.date) <= accrual_date)
        return moves

    def _set_date_promised(self):
        for line in self:
            line.date_promised = line.date_planned

    @api.depends('move_ids.state', 'move_ids.uom_id', 'move_ids.quantity')
    def _compute_qty_received(self):
        super()._compute_qty_received()

    def _prepare_qty_received(self):
        from_stock_lines = self.filtered(lambda order_line: order_line.qty_received_method == 'stock_moves')
        received_qties = super(PurchaseOrderLine, self - from_stock_lines)._prepare_qty_received()
        for line in self:
            if line.qty_received_method == 'stock_moves':
                total = 0.0
                # In case of a BOM in kit, the products delivered do not correspond to the products in
                # the PO. Therefore, we can skip them since they will be handled later on.
                for move in line._get_po_line_moves():
                    if move.state == 'done':
                        if move._is_purchase_return():
                            if not move.origin_returned_move_id or move.to_refund:
                                total -= move.uom_id._compute_quantity(move.quantity, line.uom_id, rounding_method='HALF-UP')
                        elif move.origin_returned_move_id and move.origin_returned_move_id._is_dropshipped() and not move._is_dropshipped_returned():
                            # Edge case: the dropship is returned to the stock, no to the supplier.
                            # In this case, the received quantity on the PO is set although we didn't
                            # receive the product physically in our stock. To avoid counting the
                            # quantity twice, we do nothing.
                            pass
                        elif move.origin_returned_move_id and move.origin_returned_move_id._is_purchase_return() and not move.to_refund or not move._should_count_for_quantity_received():
                            pass
                        else:
                            total += move.uom_id._compute_quantity(move.quantity, line.uom_id, rounding_method='HALF-UP')
                line._track_qty_received(total)
                received_qties[line] = total
        return received_qties

    @api.depends('product_uom_qty', 'date_planned')
    def _compute_forecasted_issue(self):
        for line in self:
            warehouse = line.order_id.sudo().picking_type_id.warehouse_id  # sudo() in case of multi-company
            line.forecasted_issue = False
            if line.product_id:
                virtual_available = line.product_id.sudo().with_context(warehouse_id=warehouse.id, to_date=line.date_planned).virtual_available
                if line.state == 'draft':
                    virtual_available += line.product_uom_qty
                if virtual_available < 0:
                    line.forecasted_issue = True

    @api.onchange('product_qty', 'uom_id')
    def _onchange_product_qty_warning(self):
        # The `uom_id` field is empty for unsaved records if UoMs are disabled.
        uom = self.uom_id or self.product_id.uom_id
        if whole_qty := self.product_id._get_whole_serial_quantity(self.product_qty, uom):
            self.product_qty = whole_qty
            return {
                'warning': {
                    'title': self.env._("Fractional quantity"),
                    'message': self.env._("Products tracked by serial numbers cannot be purchased in fractional amounts."
                                          " The quantity has been rounded up."),
                }
            }

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        confirmed_lines = lines.filtered(lambda l: l.order_id.state == 'purchase' and not l.display_type)
        if not self.env.context.get('bypass_move_update'):
            confirmed_lines._create_or_update_picking()
        confirmed_lines._set_date_promised()
        return lines

    def write(self, vals):
        values = vals
        if 'product_id' in values and any(
            line.product_id.id != values['product_id'] and any(move.state == 'done' for move in line.move_ids)
            for line in self
        ):
            raise UserError(_("You cannot change the product of a purchase order line linked to completed stock moves."))
        if values.get('date_planned') or values.get('date_promised'):
            new_date_planned = values.get('date_planned')
            new_date_promised = values.get('date_promised')
            self.filtered(lambda line: not line.display_type)._update_move_dates(new_date_planned, new_date_promised)

        lines = self.filtered(lambda l: l.order_id.state == 'purchase'
                                        and not l.display_type)

        previous_product_uom_qty = {line.id: line.product_uom_qty for line in lines}
        previous_product_qty = {line.id: line.product_qty for line in lines}
        result = super().write(values)
        if 'price_unit' in values or 'discount' in values:
            for line in lines:
                # Avoid updating kit components' stock.move
                moves = line.move_ids.filtered(lambda s: s.state not in ('cancel', 'done') and s.product_id == line.product_id)
                moves.write({'price_unit': line._get_stock_move_price_unit()})
        if 'product_qty' in values:
            lines = lines.filtered(lambda l: l.uom_id.compare(previous_product_qty[l.id], l.product_qty) != 0)
            lines.with_context(previous_product_qty=previous_product_uom_qty)._create_or_update_picking()
        valuation_trigger = ['price_unit', 'discount', 'tax_ids', 'product_qty', 'uom_id']
        if any(field in valuation_trigger for field in values):
            self.move_ids.filtered(lambda m: m.is_valued)._set_value()
        return result

    def action_product_forecast_report(self):
        self.ensure_one()
        action = self.product_id.action_product_forecast_report()
        action['context'] = {
            'active_id': self.product_id.id,
            'active_model': 'product.product',
            'move_to_match_ids': self.move_ids.filtered(lambda m: m.product_id == self.product_id).ids,
            'purchase_line_to_match_id': self.id,
        }
        if supplier := self.selected_seller_id:
            action['context']['forecast_supplier_id'] = supplier.id
        warehouse = self.order_id.picking_type_id.warehouse_id
        if warehouse:
            action['context']['warehouse_id'] = warehouse.id
        return action

    def unlink(self):
        self.move_ids._action_cancel()

        # Unlink move_dests that have other created_purchase_line_ids instead of cancelling them
        for line in self:
            moves_to_unlink = line.move_dest_ids.filtered(lambda m: len(m.created_purchase_line_ids.ids) > 1)
            if moves_to_unlink:
                moves_to_unlink.created_purchase_line_ids = [Command.unlink(line.id)]

        ppg_cancel_lines = self.filtered(lambda line: line.propagate_cancel)
        ppg_cancel_lines.move_dest_ids._action_cancel()

        not_ppg_cancel_lines = self.filtered(lambda line: not line.propagate_cancel)
        not_ppg_cancel_lines.move_dest_ids.write({'procure_method': 'make_to_stock'})
        not_ppg_cancel_lines.move_dest_ids._recompute_state()

        return super().unlink()

    # --------------------------------------------------
    # Business methods
    # --------------------------------------------------

    def _update_move_dates(self, date_planned=False, date_promised=False):
        """ Updates corresponding move picking line deadline dates or dates scheduled that are not yet completed. """
        if not date_planned and not date_promised:
            return False
        moves_to_update = self.move_ids.filtered(lambda m: m.state not in ('done', 'cancel'))
        if not moves_to_update:
            moves_to_update = self.move_dest_ids.filtered(lambda m: m.state not in ('done', 'cancel'))
        for move in moves_to_update:
            if date_planned:
                if move.picking_id.picking_type_code == "incoming":
                    move.date = date_planned
                else:
                    move.date_deadline = date_planned
            if date_promised and move.picking_id.picking_type_code == "incoming":
                move.date_deadline = date_promised

    def _create_or_update_picking(self):
        for line in self:
            if line.product_id and line.product_id.type == 'consu':
                if line.uom_id.compare(line.product_qty, line.qty_invoiced) < 0 and line.invoice_lines:
                    # If the quantity is now below the invoiced quantity, create an activity on the vendor bill
                    # inviting the user to create a refund.
                    line.invoice_lines[0].move_id.activity_schedule(
                        'mail.mail_activity_data_warning',
                        note=_('The quantities on your purchase order indicate less than billed. You should ask for a refund.'),
                        user_id=self.env.uid,
                    )

                # If the user increased quantity of existing line or created a new line
                # Give priority to the pickings related to the line
                moves_to_assign = line.order_id.picking_ids.move_ids.filtered(lambda m: not m.purchase_line_id and line.product_id == m.product_id)
                moves_to_assign.purchase_line_id = line.id
                previous_qty = self.env.context['previous_product_qty'][line.id] if 'previous_product_qty' in self.env.context else 0
                diff_qty = line.product_qty - previous_qty
                line_pickings = line.move_ids.picking_id.filtered(lambda p: p.state not in ('done', 'cancel') and p.location_dest_id.usage in ('internal', 'transit', 'customer'))
                if line_pickings:
                    picking = line_pickings[0]
                else:
                    pickings = line.order_id.picking_ids.filtered(lambda x: x.state not in ('done', 'cancel') and x.location_dest_id.usage in ('internal', 'transit', 'customer'))
                    picking = pickings and pickings[0] or False

                # if no picking was found we look for OUT picking in case of -ve qty update before creating a new picking
                if not picking and diff_qty < 0:
                    out_pickings = line.move_ids.picking_id.filtered(lambda p: p.state not in ('done', 'cancel') and p.location_dest_id.usage in ('supplier'))
                    picking = out_pickings[-1:] or False

                if not picking and not line.product_qty > line.qty_received and line.product_qty > 0:
                    continue
                move = line._create_stock_moves(picking)

                if diff_qty < 0 and move.location_dest_id.usage == 'supplier':
                    move.product_uom_qty *= -1
                    move.location_id = picking.location_id
                    move.location_dest_id = move.forecasted_location_id = picking.location_dest_id
                move.with_context(move_picking_partner_id=line.partner_id)._action_confirm()._action_assign()

    def _get_move_dests_initial_demand(self, move_dests):
        return self.product_id.uom_id._compute_quantity(
            sum(move_dests.filtered(lambda m: m.state != 'cancel' and m.location_dest_id.usage != 'supplier').mapped('product_qty')),
            self.uom_id, rounding_method='HALF-UP')

    def _prepare_stock_moves(self, picking=False):
        """ Prepare the stock moves data for one order line. This function returns a list of
        dictionary ready to be used in stock.move's create()
        """
        self.ensure_one()
        res = []
        if self.product_id.type != 'consu':
            return res

        price_unit = self._get_stock_move_price_unit()
        qty = self._get_qty_procurement()

        move_dests = self.move_dest_ids or self.move_ids.move_dest_ids
        move_dests = move_dests.filtered(lambda m: m.state != 'cancel' and not m._is_purchase_return())

        qty_to_push = self.product_qty - qty
        move_dests_initial_demand = self._get_move_dests_initial_demand(move_dests)
        if not move_dests:
            qty_to_attach = 0
        else:
            qty_to_attach = move_dests_initial_demand - qty

        if self.uom_id.compare(qty_to_attach, 0.0) > 0:
            qty_to_push = self.product_qty - move_dests_initial_demand
            product_uom_qty, product_uom = self.uom_id._adjust_uom_quantities(qty_to_attach, self.product_id.uom_id)
            res.append(self._prepare_stock_move_vals(picking, price_unit, product_uom_qty, product_uom))
        if not self.uom_id.is_zero(qty_to_push):
            product_uom_qty, product_uom = self.uom_id._adjust_uom_quantities(qty_to_push, self.product_id.uom_id)
            extra_move_vals = self._prepare_stock_move_vals(picking, price_unit, product_uom_qty, product_uom)
            extra_move_vals['move_dest_ids'] = False  # don't attach
            res.append(extra_move_vals)
        return res

    def _get_remaining_qty_for_step(self, step_key, excluded_moves=None):
        """ Quantity (product uom) still to receive / to return at the step
        `step_key` (see `stock.move._get_order_remaining_qty`). """
        self.ensure_one()
        return self.move_ids._get_order_remaining_qty(self.product_uom_qty, step_key, ('from', 'supplier'), excluded_moves)

    def _get_stock_move_price_unit(self, at_date=False):
        self.ensure_one()
        if not at_date:
            at_date = fields.Date.today()
        order = self.order_id
        price_unit = self.price_unit_discounted
        if self.tax_ids:
            qty = self.product_qty or 1
            price_unit = self.tax_ids.compute_all(
                price_unit,
                currency=self.order_id.currency_id,
                quantity=qty,
                product=self.product_id,
                partner=self.order_id.partner_id,
                rounding_method="round_globally",
            )['total_void']
            price_unit = price_unit / qty
        if self.uom_id.id != self.product_id.uom_id.id:
            price_unit /= self.uom_id.factor
            price_unit *= self.product_id.uom_id.factor
        if order.currency_id != order.company_id.currency_id:
            price_unit = order.currency_id._convert(
                price_unit, order.company_id.currency_id, self.company_id, at_date, round=False)
        return price_unit

    def _get_qty_procurement(self):
        self.ensure_one()
        qty = 0.0
        outgoing_moves, incoming_moves = self._get_outgoing_incoming_moves()
        for move in outgoing_moves:
            qty_to_compute = move.quantity if move.state == 'done' else move.product_uom_qty
            qty -= move.uom_id._compute_quantity(qty_to_compute, self.uom_id, rounding_method='HALF-UP')
        for move in incoming_moves:
            qty_to_compute = move.quantity if move.state == 'done' else move.product_uom_qty
            qty += move.uom_id._compute_quantity(qty_to_compute, self.uom_id, rounding_method='HALF-UP')
        return qty

    def _check_orderpoint_picking_type(self):
        warehouse_loc = self.order_id.picking_type_id.warehouse_id.view_location_id
        dest_loc = self.move_dest_ids.location_id or self.orderpoint_id.location_id
        if warehouse_loc and dest_loc and dest_loc.warehouse_id and not dest_loc[0]._child_of(warehouse_loc):
            raise UserError(_('The warehouse of operation type (%(operation_type)s) is inconsistent with location (%(location)s) of reordering rule (%(reordering_rule)s) for product %(product)s. Change the operation type or cancel the request for quotation.',
                              product=self.product_id.display_name, operation_type=self.order_id.picking_type_id.display_name, location=self.orderpoint_id.location_id.display_name, reordering_rule=self.orderpoint_id.display_name))

    def _prepare_stock_move_vals(self, picking, price_unit, product_uom_qty, product_uom):
        self.ensure_one()
        purchase_line = self
        if self.company_id != self.order_id.sudo().picking_type_id.company_id:
            # Multi-company purchase order, need to sudo in some places.
            purchase_line = purchase_line.sudo()
        purchase_line._check_orderpoint_picking_type()
        if not self.order_id.reference_ids:
            self.order_id.reference_ids = self.order_id.reference_ids.create(self.order_id._prepare_reference_vals())
        if not self.order_id.partner_id.property_stock_supplier.id:
            raise UserError(_("You must set a Vendor Location for partner %(partner_name)s", partner_name=self.partner_id.name))
        location_dest = picking.location_dest_id if picking else self.env['stock.location'].browse(self.order_id._get_destination_location())
        location_final = self.forecasted_location_id or purchase_line.order_id._get_final_location_record()
        if location_final and location_final._child_of(location_dest):
            location_dest = location_final
        date_planned = self.date_planned or self.order_id.date_planned
        origin = f"{self.order_id.name} - {self.order_id.partner_ref}" if self.order_id.partner_ref else self.order_id.name
        if self.order_id.company_id != self.order_id.sudo().picking_type_id.company_id:
            origin += f" ({self.order_id.company_id.name})"
        date_deadline = date_planned
        picking_type = picking.picking_type_id if picking else self.order_id.picking_type_id
        if picking_type.code == 'incoming' and self.date_promised:
            date_deadline = self.date_promised
        return {
            'product_id': self.product_id.id,
            'date': date_planned,
            'date_deadline': date_deadline,
            'location_id': picking.location_id.id if picking else self.order_id.partner_id.property_stock_supplier.id,
            'location_dest_id': location_dest.id,
            'forecasted_location_id': location_final.id,
            'picking_id': picking.id if picking else False,
            'partner_id': self.order_id.dest_address_id.id or self.order_id.partner_id.id,
            'move_dest_ids': [(4, x) for x in self.move_dest_ids.ids],
            'state': 'draft',
            'purchase_line_id': self.id,
            'company_id': self.order_id.company_id.id,
            'price_unit': price_unit,
            'picking_type_id': self.order_id.picking_type_id.id,
            'priority': self.order_id.priority,
            'reference_ids': [Command.set(self.order_id.reference_ids.ids)],
            'origin': origin,
            'propagate_cancel': self.propagate_cancel,
            'warehouse_id': self.order_id.picking_type_id.warehouse_id.id,
            'product_uom_qty': product_uom_qty,
            'uom_id': product_uom.id,
            'never_product_template_attribute_value_ids': self.product_no_variant_attribute_value_ids,
            'sequence': self.sequence,
        }

    def _prepare_account_move_line(self, move=False):
        res = super()._prepare_account_move_line(move=move)
        if 'balance' not in res:
            total_wo_tax = self.tax_ids.with_context(round=False, round_base=False).compute_all(
                self.price_unit_discounted,
                currency=self.order_id.currency_id,
                quantity=self.qty_to_invoice,
                product=self.product_id
            )['total_excluded']
            res['balance'] = self.currency_id._convert(
                total_wo_tax,
                self.company_id.currency_id,
                round=False,
            )
        return res

    @api.model
    def _prepare_purchase_order_line_from_procurement(self, product_id, product_qty, product_uom, location_dest_id, name, origin, company_id, values, po):
        line_description = ''
        if values.get('product_description_variants'):
            line_description = values['product_description_variants']
        seller_info = values.get('supplier')
        if not values.get('force_uom') and seller_info and seller_info['uom_id'] != product_uom:
            product_qty = product_uom._compute_quantity(product_qty, seller_info['uom_id'])
            product_uom = seller_info['uom_id']
        partner = values.get('procurement_partner')
        res = self.with_context(procurement_values=values)._prepare_purchase_order_line(product_id, product_qty, product_uom, company_id, partner, po)
        # We need to keep the vendor name set in _prepare_purchase_order_line. To avoid redundancy
        # in the line name, we add the line_description only if different from the product name.
        # This way, we shoud not lose any valuable information.
        if line_description and product_id.name != line_description:
            res['name'] = (res['name'] + '\n' + line_description).strip()
        res['date_planned'] = fields.Datetime.to_datetime(values.get('date_planned'))
        # The date must be day before or equal at the supplier target day
        if po.partner_id.group_rfq == 'week' and po.partner_id.group_on != 'default':
            delta_days = (7 + int(po.partner_id.group_on) - res['date_planned'].isoweekday()) % 7
            res['date_planned'] = res['date_planned'] + relativedelta(days=delta_days)
            if not po.date_planned or po.date_planned >= res['date_planned']:
                # date_order was computed based on procurement date_planned. If the PO date_planned is
                # shifted, we also need to shift the date_order.
                po.date_order = fields.Datetime.to_datetime(po.date_order) + relativedelta(days=delta_days)
        res['move_dest_ids'] = [(4, x.id) for x in values.get('move_dest_ids', [])]
        res['forecasted_location_id'] = location_dest_id.id
        res['orderpoint_id'] = values.get('orderpoint_id', False) and values.get('orderpoint_id').id
        res['propagate_cancel'] = values.get('propagate_cancel')
        res['product_description_variants'] = values.get('product_description_variants')
        res['product_no_variant_attribute_value_ids'] = values.get('never_product_template_attribute_value_ids')
        return res

    def _create_stock_moves(self, picking=False):
        values = []
        for line in self.filtered(lambda l: not l.display_type):
            for val in line._prepare_stock_moves(picking):
                if line.order_id.picking_type_id.company_id != line.order_id.company_id:
                    if line.order_id.partner_id.company_id and line.order_id.partner_id.company_id != line.order_id.picking_type_id.company_id:
                        raise UserError(self.env._(
                            "There is a mismatch between the company the Vendor is restricted to and the company receiving the purchased products. "
                            "Please ensure the company is the same or that the Contact has no company restriction set."
                            ))
                    val['company_id'] = line.order_id.picking_type_id.company_id.id
                values.append(val)

        return self.env['stock.move'].create(values)

    def _find_candidate(self, product_id, product_qty, product_uom, location_id, name, origin, company_id, values):
        """ Return the record in self where the procument with values passed as
        args can be merged. If it returns an empty record then a new line will
        be created.
        """
        description_picking = ''
        if values.get('product_description_variants'):
            description_picking = values['product_description_variants']
        has_temp_manual_orderpoint = (
            values.get('orderpoint_id')
            and values['orderpoint_id'].create_uid.id == SUPERUSER_ID
            and values['orderpoint_id'].trigger == 'manual'
        )
        lines = self.filtered(
            lambda l: l.propagate_cancel == values['propagate_cancel']
            and (l.orderpoint_id in [values['orderpoint_id'], False] if values['orderpoint_id']
            and not values['move_dest_ids'] and not has_temp_manual_orderpoint else True)
            and (l.uom_id == product_uom if values.get('force_uom') else True)
        )

        # In case 'product_description_variants' is in the values, we also filter on the PO line
        # name. This way, we can merge lines with the same description. To do so, we need the
        # product name in the context of the PO partner.
        if lines and values.get('product_description_variants'):
            partner = self.mapped('order_id.partner_id')[:1]
            product_lang = product_id.with_context(
                lang=partner.lang,
                partner_id=partner.id,
            )
            name = product_lang.display_name
            if product_lang.description_purchase:
                name += '\n' + product_lang.description_purchase
            lines = lines.filtered(lambda l: (l.label == name + '\n' + description_picking) or (values.get('product_description_variants') in (product_lang.name, product_id.with_user(SUPERUSER_ID).name) and l.name == name))
        return lines and lines.sorted(lambda l: l.orderpoint_id)[0] or self.env['purchase.order.line']

    def _get_outgoing_incoming_moves(self):
        outgoing_moves = self.env['stock.move']
        incoming_moves = self.env['stock.move']

        for move in self.move_ids.filtered(lambda r: r.state != 'cancel' and r.location_dest_usage != 'inventory' and self.product_id == r.product_id):
            if move._is_purchase_return() and (move.to_refund or not move.origin_returned_move_id):
                outgoing_moves |= move
            elif move.location_dest_id.usage != "supplier" and move._should_count_for_quantity_received():
                # Only the moves from the vendor: the next steps of a multi-steps
                # receipt (quality control, storage) are linked to the line too
                if not move.origin_returned_move_id or (move.origin_returned_move_id and move.to_refund):
                    incoming_moves |= move

        return outgoing_moves, incoming_moves

    def _update_date_planned(self, updated_date):
        move_to_update = self.move_ids.filtered(lambda m: m.state not in ['done', 'cancel'])
        if not self.move_ids or move_to_update:  # Only change the date if there is no move done or none
            super()._update_date_planned(updated_date)
        if move_to_update:
            self._update_move_dates(date_planned=updated_date)

    @api.model
    def _update_qty_received_method(self):
        """Update qty_received_method for old PO before install this module."""
        self.search(['!', ('state', '=', 'purchase')])._compute_qty_received_method()

    def _merge_po_line(self, rfq_line):
        super()._merge_po_line(rfq_line)
        self.move_dest_ids += rfq_line.move_dest_ids

    def _get_accrual_domain(self, date=False):
        """ Override of `purchase` to also match lines whose receipt (stock moves) settled
        after `date`: nothing left to accrue today, but there was a receipt-side mismatch
        back then.
        """
        domain = super()._get_accrual_domain(date)
        if date:
            # `self._get_accrual_domain()` (no date) gives the same eligibility restrictions
            # `domain` was built with, without the OR'd candidate-matching; ANDing the stock
            # move check onto it, then OR'ing that onto `domain`, extends the OR'd candidates
            # with a receipt-side one without duplicating the eligibility restrictions here.
            domain |= self._get_accrual_domain() & Domain([
                ('move_ids.date', '>', datetime.combine(date, time.max)),
            ])
        return domain

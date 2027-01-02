# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_is_zero

from itertools import groupby
from collections import defaultdict


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    pos_session_id = fields.Many2one('pos.session', index=True)
    pos_order_id = fields.Many2one('pos.order', index=True)

    def _prepare_picking_vals(self, partner, picking_type, location_id, location_dest_id):
        return {
            'partner_id': partner.id if partner else False,
            'user_id': False,
            'picking_type_id': picking_type.id,
            'move_type': 'direct',
            'location_id': location_id,
            'location_dest_id': location_dest_id,
            'state': 'draft',
        }


    @api.model
    def _create_picking_from_pos_order_lines(self, location_dest_id, lines, picking_type, partner=False):
        """We'll create some picking based on order_lines"""

        pickings = self.env['stock.picking']
        stockable_lines = lines.filtered(lambda l: l.product_id.type == 'consu' and not l.product_id.uom_id.is_zero(l.qty))
        if not stockable_lines:
            return pickings
        positive_lines = stockable_lines.filtered(lambda l: l.qty > 0)
        negative_lines = stockable_lines - positive_lines
        session_id = stockable_lines.order_id.session_id

        if positive_lines:
            location_id = picking_type.default_location_src_id.id
            positive_picking = self.env['stock.picking'].create({
                **self._prepare_picking_vals(partner, picking_type, location_id, location_dest_id),
                'pos_session_id': session_id.id,
            })

            positive_picking._create_move_from_pos_order_lines(positive_lines)
            try:
                with self.env.cr.savepoint():
                    positive_picking._action_done()
            except (UserError, ValidationError):
                pass

            pickings |= positive_picking
        if negative_lines:
            refunded_order = negative_lines.mapped('refunded_orderline_id.order_id')
            if len(refunded_order) == 1:
                refundable_lines = refunded_order.lines.filtered(
                    lambda l: l.product_id.type == 'consu' and not l.product_uom_id.is_zero(l.qty)
                )
                is_full_refund = all(
                    float_is_zero(
                        line.qty - line.refunded_qty,
                        precision_rounding=line.product_uom_id.rounding,
                    )
                    for line in refundable_lines
                )
                pickings_to_cancel = refunded_order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel'))
                has_done_pickings = refunded_order.picking_ids.filtered(lambda p: p.state == 'done')

                if is_full_refund and pickings_to_cancel and not has_done_pickings:
                    # Full refund before delivery: cancel the picking
                    pickings_to_cancel.action_cancel()
                    return pickings
                elif not is_full_refund and pickings_to_cancel and not has_done_pickings:
                    # Partial refund before delivery: reduce the picking quantities
                    moves_to_reassign = self.env['stock.move']
                    for negative_line in negative_lines:
                        refunded_line = negative_line.refunded_orderline_id
                        moves = pickings_to_cancel.move_ids.filtered(
                            lambda m: m.product_id == refunded_line.product_id
                            and m.never_product_template_attribute_value_ids.ids == refunded_line.attribute_value_ids.ids
                        )
                        cancel_qty = abs(negative_line.qty)
                        for move in moves:
                            new_qty = max(0, move.product_uom_qty - cancel_qty)
                            if float_is_zero(new_qty, precision_rounding=move.product_uom.rounding):
                                move._action_cancel()
                                move.unlink()
                            else:
                                move.product_uom_qty = new_qty
                                moves_to_reassign |= move
                    # Lowering the demand unreserves the move (chained moves then fall
                    # back to 'waiting'); re-reserve so the picking stays 'ready'.
                    moves_to_reassign._action_assign()
                    self.env.flush_all()
                    # Skip creating a return picking since nothing was delivered
                    return pickings
            if picking_type.return_picking_type_id:
                return_picking_type = picking_type.return_picking_type_id
                return_location_id = return_picking_type.default_location_dest_id.id
            else:
                return_picking_type = picking_type
                return_location_id = picking_type.default_location_src_id.id

            negative_picking = self.env['stock.picking'].create({
                **self._prepare_picking_vals(partner, return_picking_type, location_dest_id, return_location_id),
                'pos_session_id': session_id.id,
            })
            negative_picking._create_move_from_pos_order_lines(negative_lines)
            try:
                with self.env.cr.savepoint():
                    negative_picking._action_done()
            except (UserError, ValidationError):
                pass
            pickings |= negative_picking
        return pickings

    def _prepare_stock_move_vals(self, first_line, order_lines):
        return {
            'product_uom': first_line.product_id.uom_id.id,
            'picking_id': self.id,
            'picking_type_id': self.picking_type_id.id,
            'product_id': first_line.product_id.id,
            'product_uom_qty': abs(sum(order_lines.mapped('qty'))),
            'location_id': self.location_id.id,
            'location_dest_id': self.location_dest_id.id,
            'company_id': self.company_id.id,
            'never_product_template_attribute_value_ids': first_line.attribute_value_ids.filtered(lambda a: a.attribute_id.create_variant == 'no_variant'),
            'origin_returned_move_id': order_lines.mapped(
                'refunded_orderline_id.order_id.picking_ids.move_ids'
            ).filtered(
                lambda m: m.product_id == first_line.product_id
                and m.state == 'done'
                and m.picking_type_id.code == 'outgoing'
            )[:1].id or False,
        }

    def _create_move_from_pos_order_lines(self, lines):
        self.ensure_one()

        def get_grouping_key(line):
            return (line.product_id.id, tuple(sorted(line.attribute_value_ids.ids)))

        lines_by_product_and_attrs = groupby(sorted(lines, key=get_grouping_key), key=get_grouping_key)
        move_vals = []
        for _product, olines in lines_by_product_and_attrs:
            order_lines = self.env['pos.order.line'].concat(*olines)
            move_vals.append(self._prepare_stock_move_vals(order_lines[0], order_lines))
        moves = self.env['stock.move'].create(move_vals)
        confirmed_moves = moves._action_confirm()
        confirmed_moves._add_mls_related_to_order(lines, are_qties_done=True)
        confirmed_moves.picked = True
        self._link_owner_on_return_picking(lines)

    def _link_owner_on_return_picking(self, lines):
        """This method tries to retrieve the owner of the returned product"""
        if lines and lines[0].order_id.refunded_order_id.picking_ids:
            returned_lines_picking = lines[0].order_id.refunded_order_id.picking_ids
            returnable_qty_by_product = {}
            for move_line in returned_lines_picking.move_line_ids:
                returnable_qty_by_product[(move_line.product_id.id, move_line.owner_id.id or 0)] = move_line.quantity
            for move in self.move_line_ids:
                for keys in returnable_qty_by_product:
                    if move.product_id.id == keys[0] and keys[1] and returnable_qty_by_product[keys] > 0:
                        move.write({'owner_id': keys[1]})
                        returnable_qty_by_product[keys] -= move.quantity


    def _send_confirmation_email(self):
        # Over the counter sales need no Mail/SMS confirmation
        pickings = self.filtered(lambda p:
            p.picking_type_id != p.picking_type_id.warehouse_id.pos_type_id
            and not (p.pos_session_id and not p.pos_order_id.shipping_date)
        )
        return super(StockPicking, pickings)._send_confirmation_email()


class StockPickingType(models.Model):
    _name = 'stock.picking.type'
    _inherit = ['stock.picking.type', 'pos.load.mixin']

    has_stock_reports_to_print = fields.Boolean(compute='_compute_has_stock_reports_to_print')

    @api.depends(
        'auto_print_delivery_slip',
        'auto_print_return_slip',
        'auto_print_reception_report',
        'auto_print_reception_report_labels',
        'auto_print_product_labels',
        'auto_print_lot_labels',
        'auto_print_packages',
    )
    def _compute_has_stock_reports_to_print(self):
        for record in self:
            record.has_stock_reports_to_print = (
                record.auto_print_delivery_slip
                or record.auto_print_return_slip
                or record.auto_print_reception_report
                or record.auto_print_reception_report_labels
                or record.auto_print_product_labels
                or record.auto_print_lot_labels
                or record.auto_print_packages
            )

    @api.depends('warehouse_id')
    def _compute_hide_reservation_method(self):
        super()._compute_hide_reservation_method()
        for picking_type in self:
            if picking_type == picking_type.warehouse_id.pos_type_id:
                picking_type.hide_reservation_method = True

    @api.constrains('active')
    def _check_active(self):
        for picking_type in self:
            if picking_type.active:
                continue
            pos_config = self.env['pos.config'].sudo().search([('picking_type_id', '=', picking_type.id)], limit=1)
            if pos_config:
                raise ValidationError(_("You cannot archive '%(picking_type)s' as it is used by POS configuration '%(config)s'.", picking_type=picking_type.name, config=pos_config.name))

    @api.model
    def _load_pos_data_domain(self, data, config):
        return [('id', '=', config.picking_type_id.id)]

    @api.model
    def _load_pos_data_fields(self, config):
        return ['id', 'use_create_lots', 'use_existing_lots', 'has_stock_reports_to_print']


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _get_new_picking_values(self):
        vals = super()._get_new_picking_values()
        orders = self.reference_ids.pos_order_ids
        if orders:
            order = orders.filtered(lambda o: o.is_refund and o.state == 'paid')[:1] or orders[:1]
            vals['pos_session_id'] = order.session_id.id
            vals['pos_order_id'] = order.id
        return vals

    def _key_assign_picking(self):
        keys = super(StockMove, self)._key_assign_picking()
        return keys + (self.reference_ids.pos_order_ids,)

    @api.model
    def _prepare_lines_data_dict(self, order_lines):
        lines_data = defaultdict(dict)
        for product_id, olines in groupby(sorted(order_lines, key=lambda l: l.product_id.id), key=lambda l: l.product_id.id):
            lines_data[product_id].update({'order_lines': self.env['pos.order.line'].concat(*olines)})
        return lines_data

    def _create_production_lots_for_pos_order(self, lines):
        ''' Search for existing lots and create missing ones.

            :param lines: pos order lines with pack lot ids.
            :type lines: pos.order.line recordset.

            :return stock.lot recordset.
        '''
        valid_lots = self.env['stock.lot']
        moves = self.filtered(lambda m: m.picking_type_id.use_existing_lots)
        # Already called in self._action_confirm() but just to be safe when coming from _launch_stock_rule_from_pos_order_lines.
        self._check_company()
        if moves:
            moves_product_ids = set(moves.mapped('product_id').ids)
            lots = lines.pack_lot_ids.filtered(lambda l: l.lot_name and l.product_id.id in moves_product_ids)
            lots_data = set(lots.mapped(lambda l: (l.product_id.id, l.lot_name)))
            existing_lots = self.env['stock.lot'].with_context(skip_preprocess_gs1=True).search([
                '|', ('company_id', '=', False), ('company_id', '=', moves[0].picking_type_id.company_id.id),
                ('product_id', 'in', lines.product_id.ids),
                ('name', 'in', lots.mapped('lot_name')),
            ])
            #The previous search may return (product_id.id, lot_name) combinations that have no matching in lines.pack_lot_ids.
            for lot in existing_lots:
                if (lot.product_id.id, lot.name) in lots_data:
                    valid_lots |= lot
                    lots_data.remove((lot.product_id.id, lot.name))
            moves = moves.filtered(lambda m: m.picking_type_id.use_create_lots)
            if moves:
                moves_product_ids = set(moves.mapped('product_id').ids)
                missing_lot_values = []
                for lot_product_id, lot_name in filter(lambda l: l[0] in moves_product_ids, lots_data):
                    missing_lot_values.append({'company_id': self.company_id.id, 'product_id': lot_product_id, 'name': lot_name})
                valid_lots |= self.env['stock.lot'].create(missing_lot_values)
        return valid_lots

    def _add_mls_related_to_order(self, related_order_lines, are_qties_done=True):
        lines_data = self._prepare_lines_data_dict(related_order_lines)
        # Moves with product_id not in related_order_lines. This can happend e.g. when product_id has a phantom-type bom.
        moves_to_assign = self.filtered(lambda m: m.product_id.id not in lines_data or m.product_id.tracking == 'none'
                                                  or (not m.picking_type_id.use_existing_lots and not m.picking_type_id.use_create_lots))

        # Check for any conversion issues in the moves before setting quantities
        uoms_with_issues = set()
        for move in moves_to_assign.filtered(lambda m: m.product_uom_qty and m.product_uom != m.product_id.uom_id):
            converted_qty = move.product_uom._compute_quantity(
                move.product_uom_qty,
                move.product_id.uom_id,
                rounding_method='HALF-UP'
            )
            if not converted_qty:
                uoms_with_issues.add(
                    (move.product_uom.name, move.product_id.uom_id.name)
                )

        if uoms_with_issues:
            error_message_lines = [
                _("Conversion Error: The following unit of measure conversions result in a zero quantity due to rounding:")
            ]
            for uom_from, uom_to in uoms_with_issues:
                error_message_lines.append(_(' - From "%(uom_from)s" to "%(uom_to)s"', uom_from=uom_from, uom_to=uom_to))

            error_message_lines.append(
                _("\nThis issue occurs because the quantity becomes zero after rounding during the conversion. "
                "To fix this, adjust the conversion factors or rounding method to ensure that even the smallest quantity in the original unit "
                "does not round down to zero in the target unit.")
            )

            raise UserError('\n'.join(error_message_lines))

        for move in moves_to_assign:
            refunded_moves = move.product_id.tracking != 'none' and move._get_pos_refunded_moves(related_order_lines)
            if refunded_moves:
                move._add_mls_from_refunded_moves(refunded_moves)
            else:
                move.quantity = move.product_uom_qty
        moves_remaining = self - moves_to_assign
        existing_lots = moves_remaining._create_production_lots_for_pos_order(related_order_lines)
        move_lines_to_create = []
        if are_qties_done:
            for move in moves_remaining:
                move.move_line_ids.unlink()
                for line in lines_data[move.product_id.id]['order_lines']:
                    for lot in line.pack_lot_ids.filtered(lambda l: l.lot_name):
                        qty = self._get_lot_line_qty(line, move, lines_data)
                        if existing_lots:
                            existing_lot = existing_lots.filtered_domain([('product_id', '=', line.product_id.id), ('name', '=', lot.lot_name)])
                            quants = self.env['stock.quant']
                            if existing_lot:
                                quants = self.env['stock.quant'].search(
                                    [('lot_id', '=', existing_lot.id), ('quantity', '>', '0.0'), ('location_id', 'child_of', move.location_id.id)],
                                    order='id desc',
                                )
                            qty_left_to_assign = qty
                            for quant in quants:
                                if qty_left_to_assign <= 0:
                                    break
                                qty_chg = min(qty_left_to_assign, quant.quantity)
                                ml_vals = dict(move._prepare_move_line_vals(qty_chg))
                                qty_left_to_assign -= qty_chg
                                ml_vals.update({
                                    'quant_id': quant.id,
                                })
                                move_lines_to_create.append(ml_vals)
                            if qty_left_to_assign > 0:
                                ml_vals = dict(move._prepare_move_line_vals(qty_left_to_assign))
                                ml_vals.update({
                                    'lot_name': existing_lot.name,
                                    'lot_id': existing_lot.id,
                                })
                                move_lines_to_create.append(ml_vals)
                        else:
                            ml_vals = dict(move._prepare_move_line_vals(qty))
                            ml_vals.update({'lot_name': lot.lot_name})
                            move_lines_to_create.append(ml_vals)

            self.env['stock.move.line'].create(move_lines_to_create)
        else:
            for move in moves_remaining:
                for line in lines_data[move.product_id.id]['order_lines']:
                    for lot in line.pack_lot_ids.filtered(lambda l: l.lot_name):
                        qty = self._get_lot_line_qty(line, move, lines_data)
                        if existing_lots:
                            existing_lot = existing_lots.filtered_domain([('product_id', '=', line.product_id.id), ('name', '=', lot.lot_name)])
                            if existing_lot:
                                move._update_reserved_quantity(qty, move.location_id, lot_id=existing_lot)
                                continue

    def _get_pos_refunded_moves(self, order_lines):
        """ Return the done deliveries of the order lines refunded by this move. When the stock was
            updated at closing, the refunded orders were delivered by their session's picking.
        """
        self.ensure_one()
        refunded_lines = order_lines.filtered(
            lambda l: l.product_id == self.product_id
            and l.attribute_value_ids.filtered(lambda a: a.attribute_id.create_variant == 'no_variant') == self.never_product_template_attribute_value_ids
        ).refunded_orderline_id
        pickings = self.env['stock.picking']
        for order in refunded_lines.order_id:
            pickings |= order.picking_ids or order.session_id.picking_ids.filtered(lambda p: not p.pos_order_id)
        return pickings.move_ids.filtered(
            lambda m: m.product_id == self.product_id
            and m.never_product_template_attribute_value_ids == self.never_product_template_attribute_value_ids
            and m.state == 'done'
            and m.picking_type_id.code == 'outgoing'
        )

    def _add_mls_from_refunded_moves(self, refunded_moves):
        """ Return the lots taken by the refunded moves, minus what previous returns already brought back.
            Used when the lots are not encoded in the PoS, so the refund has no other way to know them.
        """
        self.ensure_one()
        qty_by_lot = defaultdict(float)
        for ml in refunded_moves.move_line_ids.filtered('lot_id'):
            qty_by_lot[ml.lot_id] += ml.quantity_product_uom
        previous_returns = (refunded_moves.returned_move_ids - self).filtered(lambda m: m.state == 'done')
        for ml in previous_returns.move_line_ids:
            qty_by_lot[ml.lot_id] -= ml.quantity_product_uom

        uom = self.product_id.uom_id
        qty_left = self.product_uom._compute_quantity(self.product_uom_qty, uom)
        move_lines_vals = []
        for lot, lot_qty in qty_by_lot.items():
            if not lot or uom.compare(lot_qty, 0) <= 0 or uom.compare(qty_left, 0) <= 0:
                continue
            qty = min(lot_qty, qty_left)
            qty_left -= qty
            move_lines_vals.append({**self._prepare_move_line_vals(qty), 'lot_id': lot.id})
        if uom.compare(qty_left, 0) > 0:
            move_lines_vals.append(self._prepare_move_line_vals(qty_left))
        self.move_line_ids.unlink()
        self.env['stock.move.line'].create(move_lines_vals)

    def _get_lot_line_qty(self, line, move, lines_data):
        return 1 if line.product_id.tracking == 'serial' else abs(line.qty)

    @api.depends("product_id")
    def _compute_description_picking(self):
        super()._compute_description_picking()
        seen = set()
        for move in self:
            if not (pos_order := move.reference_ids.pos_order_ids) or move.description_picking_manual:
                continue

            product = move.product_id
            line = pos_order.lines.filtered(
                lambda l: l.product_id == product
                and l.id not in seen
                and any(av.attribute_id.create_variant == "no_variant" or av.is_custom for av in l.attribute_value_ids)
            )[:1]

            if line and move.description_picking == product.display_name:
                never_values = line.attribute_value_ids.filtered(
                    lambda av: av.attribute_id.create_variant == 'no_variant' and not av.is_custom
                )
                descriptions = never_values.mapped("display_name")
                for custom_value in line.custom_attribute_value_ids:
                    descriptions.append(f"{custom_value.display_name}")

                move.description_picking = "\n".join(descriptions) if descriptions else ""
                seen.add(line.id)

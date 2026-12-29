# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import deque

from odoo import api, Command, fields, models, _
from odoo.fields import Domain
from odoo.tools.sql import SQL


class StockMove(models.Model):
    _inherit = 'stock.move'

    purchase_line_id = fields.Many2one(
        'purchase.order.line', 'Purchase Order Line',
        ondelete='set null', index='btree_not_null', readonly=True)
    created_purchase_line_ids = fields.Many2many(
        'purchase.order.line', 'stock_move_created_purchase_line_rel',
        'move_id', 'created_purchase_line_id', 'Created Purchase Order Lines', copy=False)

    @api.model
    def _prepare_merge_moves_distinct_fields(self):
        distinct_fields = super(StockMove, self)._prepare_merge_moves_distinct_fields()
        distinct_fields += ['purchase_line_id', 'created_purchase_line_ids']
        return distinct_fields

    @api.model
    def _prepare_merge_negative_moves_excluded_distinct_fields(self):
        return super()._prepare_merge_negative_moves_excluded_distinct_fields() + ['created_purchase_line_ids']

    @api.depends('company_id', 'purchase_line_id', 'purchase_line_id.company_id')
    def _compute_origin_company_id(self):
        super()._compute_origin_company_id()
        for move in self:
            if move.purchase_line_id and move.purchase_line_id.company_id != move.company_id:
                move.origin_company_id = move.purchase_line_id.company_id

    @api.depends('purchase_line_id', 'purchase_line_id.uom_id')
    def _compute_packaging_uom_id(self):
        super()._compute_packaging_uom_id()
        for move in self:
            if move.purchase_line_id:
                move.packaging_uom_id = move.purchase_line_id.uom_id

    def _compute_partner_id(self):
        # dropshipped moves should have their partner_ids directly set
        not_dropshipped_moves = self.filtered(lambda m: not m._is_dropshipped())
        super(StockMove, not_dropshipped_moves)._compute_partner_id()

    @api.depends('purchase_line_id.name')
    def _compute_description_picking(self):
        super()._compute_description_picking()
        for move in self:
            # A dropship delivery slip is read by the end customer: no vendor data on it.
            if move.purchase_line_id and not move.description_picking_manual and not move._is_dropshipped():
                current_description = move.description_picking
                seller = move.purchase_line_id.sudo().selected_seller_id
                vendor_reference = f'[{seller.product_code}]' if seller.product_code else ''
                vendor_reference += f' {seller.product_name}' if seller.product_name else ''
                if current_description and vendor_reference.strip() in current_description:
                    vendor_reference = ''
                product = move.product_id.with_context(lang=move._get_lang())
                has_receipt_description = bool(product._get_picking_description(move.picking_type_id))
                no_variant_attributes = ''
                if has_receipt_description:
                    no_variant_attributes = '\n'.join(f'{attribute.attribute_id.name}: {attribute.name}' for attribute in move.purchase_line_id.sudo().product_no_variant_attribute_value_ids)
                move.description_picking = '\n'.join(part for part in (no_variant_attributes, vendor_reference, current_description) if part).strip()

    def write(self, vals):
        res = super().write(vals)
        if vals.get('date') and vals.get('state') != "done":
            self._set_date_planned(vals.get('date'))
        return res

    def _get_description(self):
        return self.purchase_line_id.name if self.purchase_line_id else super()._get_description()

    def _action_synch_order(self):
        purchase_order_lines_vals = []
        for move in self:
            purchase_order = move.picking_id.purchase_id or move.picking_id.return_id.purchase_id
            # Creates new PO line only when pickings linked to a purchase order and
            # for moves with qty. done and not already linked to a PO line.
            if not purchase_order \
                or (move.location_id.usage not in ['supplier', 'transit'] and not (move.location_dest_id.usage == 'supplier' and move.to_refund)) \
                or move.purchase_line_id \
                or not move.picked:
                continue
            product = move.product_id
            if line := purchase_order.order_line.filtered(lambda l: l.product_id == product):
                move.purchase_line_id = line[:1]
                continue
            quantity = move.quantity
            if move.location_dest_id.usage in ['supplier', 'transit']:
                quantity *= -1
            po_line_vals = {
                'move_ids': [Command.link(move.id)],
                'order_id': purchase_order.id,
                'product_id': product.id,
                'product_qty': 0,
                'uom_id': move.uom_id.id,
                'qty_received': quantity
            }
            if product.purchase_method == 'purchase':
                # No unit price if the product is purchased on the ordered qty.
                po_line_vals['price_unit'] = 0
            purchase_order_lines_vals.append(po_line_vals)
        if purchase_order_lines_vals:
            self.env['purchase.order.line'].with_context(bypass_move_update=True).create(purchase_order_lines_vals)
        return super()._action_synch_order()

    def _should_ignore_pol_price(self):
        self.ensure_one()
        return self.origin_returned_move_id or not self.purchase_line_id or not self.product_id.id

    def _prepare_move_split_vals(self, uom_qty):
        vals = super(StockMove, self)._prepare_move_split_vals(uom_qty)
        # when backordering an mto move link the bakcorder to the purchase order
        if self.procure_method == 'make_to_order' and self.created_purchase_line_ids:
            vals['created_purchase_line_ids'] = [Command.set(self.created_purchase_line_ids.ids)]
        vals['purchase_line_id'] = self.purchase_line_id.id
        return vals

    def _clean_merged(self):
        super(StockMove, self)._clean_merged()
        self.sudo().write({'created_purchase_line_ids': [Command.clear()]})

    def _get_upstream_documents_and_responsibles(self, visited):
        created_pl = self.created_purchase_line_ids.filtered(lambda cpl: cpl.state != 'cancel' and (cpl.state != 'draft' or self.env.context.get('include_draft_documents')))
        if created_pl:
            return [(pl.order_id, pl.order_id.user_id, visited) for pl in created_pl]
        elif self.purchase_line_id and self.purchase_line_id.state != 'cancel':
            return[(self.purchase_line_id.order_id, self.purchase_line_id.order_id.user_id, visited)]
        else:
            return super(StockMove, self)._get_upstream_documents_and_responsibles(visited)

    def _get_origin_company_domains(self, operator, value):
        domains = super()._get_origin_company_domains(operator, value)
        domains.append(Domain.AND([
            Domain.custom(
                to_sql=lambda table: SQL(
                    "%(move_company_id)s != %(pol_company_id)s",
                    move_company_id=table.company_id,
                    pol_company_id=table._join('purchase_line_id').company_id,
                ),
            ),
            Domain('purchase_line_id.company_id', operator, value),
        ]))
        return domains

    def _get_source_document(self):
        res = super()._get_source_document()
        return self.purchase_line_id.order_id or res

    def _is_purchase_return(self):
        self.ensure_one()
        return self.location_dest_id.usage == "supplier"\
            or self.origin_returned_move_id and (
                self.location_dest_id == self.env.ref('stock.stock_location_inter_company', raise_if_not_found=False) or
                self.origin_returned_move_id.location_usage == "supplier"
            )

    def _get_purchase_line_and_partner_from_chain(self):
        moves_to_check = deque(self)
        seen_moves = set()
        while moves_to_check:
            current_move = moves_to_check.popleft()
            if current_move.purchase_line_id:
                return current_move.purchase_line_id.id, current_move.picking_id.partner_id.id
            seen_moves.add(current_move)
            moves_to_check.extend(
                [move for move in current_move.move_orig_ids if move not in moves_to_check and move not in seen_moves]
            )
        return None, None

    def _set_date_planned(self, date_planned):
        already_set_ids = self.env.context.get('date_planned_set_ids', set())
        for move in self:
            if move.picking_id.picking_type_code != 'incoming' or move.picking_id.state in ('done', 'cancel') or move.purchase_line_id.id in already_set_ids:
                continue
            already_set_ids.update(move.purchase_line_id.ids)
            move.with_context(date_planned_set_ids=already_set_ids).purchase_line_id.date_planned = date_planned

    # --------------------------------------------------------
    # Valuation
    # --------------------------------------------------------

    def _get_value_from_account_move(self, quantity):
        valuation_data = super()._get_value_from_account_move(quantity)
        if not self.purchase_line_id:
            return valuation_data

        aml_quantity = 0
        value = 0
        aml_ids = set()
        for aml in self.purchase_line_id.invoice_lines:
            if aml.move_id.state != 'posted':
                continue
            aml_ids.add(aml.id)
            if aml.move_type == 'in_invoice':
                aml_quantity += self._get_quantity_from_bill(aml, quantity)
                value += self._get_value_from_bill(aml)
            elif aml.move_type == 'in_refund':
                aml_quantity -= self._get_quantity_from_bill(aml, quantity)
                value -= self._get_value_from_bill(aml)

        if aml_quantity <= 0:
            return valuation_data

        other_candidates_qty = 0
        for move in self.purchase_line_id.move_ids:
            if move == self:
                continue
            if move.product_id != self.product_id:
                continue
            if move.date > self.date or (move.date == self.date and move.id > self.id):
                continue
            if move.is_in or move.is_dropship:
                other_candidates_qty += move._get_valued_qty()
            elif move.is_out:
                other_candidates_qty -= -move._get_valued_qty()

        if self.uom_id.compare(aml_quantity, other_candidates_qty) <= 0:
            return valuation_data

        # Remove quantity from prior moves.
        value = value * ((aml_quantity - other_candidates_qty) / aml_quantity)
        aml_quantity = aml_quantity - other_candidates_qty

        if quantity >= aml_quantity:
            valuation_data['quantity'] = aml_quantity
            valuation_data['value'] = value
        else:
            valuation_data['quantity'] = quantity
            valuation_data['value'] = quantity * value / aml_quantity
        account_moves = self.env['account.move.line'].browse(aml_ids).move_id
        valuation_data['description'] = self.env._('%(value)s for %(quantity)s %(unit)s from %(bills)s',
            value=self.company_currency_id.format(value), quantity=aml_quantity, unit=self.product_id.uom_id.name,
            bills=account_moves.mapped('display_name'))
        return valuation_data

    def _get_value_from_bill(self, aml):
        self.ensure_one()
        value = aml.price_subtotal
        if aml.tax_ids:
            value = aml.tax_ids.compute_all(
                aml.price_unit * (1 - (aml.discount or 0.0) / 100.0),
                currency=aml.currency_id,
                quantity=aml.quantity,
                product=aml.product_id,
                partner=aml.partner_id,
                rounding_method="round_globally",
            )['total_void']
        return aml.company_id.currency_id.round(value / aml.currency_rate)

    def _get_quantity_from_bill(self, aml, quantity):
        self.ensure_one()
        return aml.product_uom_id._compute_quantity(aml.quantity, self.product_id.uom_id)

    def _get_cost_ratio(self, quantity):
        self.ensure_one()
        return quantity

<<<<<<< 3922f16449af070692533d1cbae84f8e12743e95
    def _get_value_from_quotation(self, quantity):
||||||| 36cee5b835abdcf37d885e9850ebc0d432e8bb9c
    def _get_value_from_quotation(self, quantity, at_date=None):
=======
    def _get_price_unit_dropshipped(self):
        """ Value the moves linked to a purchase line at the purchase line's price. """
        purchase_moves = self.filtered('purchase_line_id')
        other_moves = self - purchase_moves
        total_value = 0.0
        total_qty = 0.0
        for move in purchase_moves:
            qty = move.uom_id._compute_quantity(move.quantity, move.product_id.uom_id)
            if not qty:
                continue
            price_unit = move.purchase_line_id.with_context(conversion_date=move.date)._get_stock_move_price_unit()
            total_value += price_unit * qty
            total_qty += qty
        if other_moves:
            other_qty = sum(
                move.uom_id._compute_quantity(move.quantity, move.product_id.uom_id)
                for move in other_moves
            )
            total_value += super(StockMove, other_moves)._get_price_unit_dropshipped() * other_qty
            total_qty += other_qty
        return total_value / total_qty if total_qty else 0

    def _get_value_from_quotation(self, quantity, at_date=None):
>>>>>>> 07a0754bd9bef30b2d7e1b5ae51dc3a523a2232a
        # TODO: Start from global value
        if not self.purchase_line_id:
            return super()._get_value_from_quotation(quantity)
        price_unit = self.purchase_line_id._get_stock_move_price_unit(self.date)
        quantity = min(quantity, self.uom_id._compute_quantity(self.quantity, self.product_id.uom_id))
        cost_ratio = self._get_cost_ratio(quantity)
        value = price_unit * cost_ratio
        return {
            'value': value,
            'quantity': quantity,
            'description': self.env._('%(value)s for %(quantity)s %(unit)s from %(quotation)s (not billed)',
                value=self.company_currency_id.format(value), quantity=quantity, unit=self.product_id.uom_id.name,
                quotation=self.purchase_line_id.order_id.display_name),
        }

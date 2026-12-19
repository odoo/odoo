# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import api, fields, models, Command
from odoo.fields import Domain
from odoo.tools.sql import SQL


class StockRoute(models.Model):
    _inherit = "stock.route"
    sale_selectable = fields.Boolean("Selectable on Sales Order Line")


class StockMove(models.Model):
    _inherit = "stock.move"
    sale_line_id = fields.Many2one('sale.order.line', 'Sale Line', index='btree_not_null')

    @api.depends('sale_line_id.invoice_lines.parent_state', 'is_valued')
    def _compute_cogs_aml_ids(self):
        super()._compute_cogs_aml_ids()
        amls = self.env['account.move.line'].search([
            ('cogs_origin_id', 'in', self.sale_line_id.invoice_lines.ids),
        ])
        aml_ids_by_sale_line = defaultdict(set)
        for aml in amls:
            for so_line in aml.cogs_origin_id.sale_line_ids:
                aml_ids_by_sale_line[so_line].add(aml.id)
        move_by_sale_order_line = defaultdict(set)
        for move in self:
            if not move.is_valued:
                continue
            move_by_sale_order_line[move.sale_line_id].add(move.id)
        for sale_order_line_id, aml_ids in aml_ids_by_sale_line.items():
            moves = self.env['stock.move'].browse(move_by_sale_order_line[sale_order_line_id])
            moves.cogs_aml_ids = self.env['account.move.line'].browse(aml_ids)

    @api.depends('company_id', 'sale_line_id', 'sale_line_id.company_id')
    def _compute_origin_company_id(self):
        super()._compute_origin_company_id()
        for move in self:
            if move.sale_line_id and move.sale_line_id.company_id != move.company_id:
                move.origin_company_id = move.sale_line_id.company_id

    @api.depends('company_id', 'sale_line_id', 'sale_line_id.company_id', 'sale_line_id.company_id.partner_id')
    def _compute_order_partner_id(self):
        super()._compute_order_partner_id()
        for move in self:
            if move.sale_line_id and move.sale_line_id.company_id != move.company_id:
                move.order_partner_id = move.sale_line_id.company_id.partner_id

    def _compute_sql_order_partner_id(self, table):
        sol_alias = table._make_alias('sale_order_line')
        company_alias = sol_alias._make_alias('res_company')
        table._query.add_join(
            'LEFT JOIN',
            sol_alias,
            self.env['sale.order.line']._table,
            SQL("%s = %s", table.sale_line_id, sol_alias.id)
        )
        table._query.add_join(
            'LEFT JOIN',
            company_alias,
            self.env['res.company']._table,
            SQL("%s = %s", sol_alias.company_id, company_alias.id)
        )
        return SQL(
            "CASE WHEN %(move_company)s != %(sol_company)s THEN %(company_partner)s ELSE %(move_partner)s END",
            move_company=table.company_id,
            sol_company=sol_alias.company_id,
            company_partner=company_alias.partner_id,
            move_partner=table.partner_id
        )

    @api.depends('sale_line_id', 'sale_line_id.product_uom_id')
    def _compute_packaging_uom_id(self):
        super()._compute_packaging_uom_id()
        for move in self:
            if move.sale_line_id:
                move.packaging_uom_id = move.sale_line_id.product_uom_id

    @api.depends('sale_line_id')
    def _compute_description_picking(self):
        super()._compute_description_picking()
        for move in self:
            if move.sale_line_id and not move.description_picking_manual:
                sale_line_id = move.sale_line_id.with_context(lang=move.sale_line_id.order_id.partner_id.lang)
                multiline_description = sale_line_id._get_sale_order_line_multiline_description_variants()
                if move.description_picking == move.product_id.display_name and multiline_description:
                    move.description_picking = ''
                move.description_picking = (multiline_description + '\n' + move.description_picking).strip()

    def _action_synch_order(self):
        sale_order_lines_vals = []
        for move in self:
            sale_order = move.picking_id.sale_id
            # Creates new SO line only when pickings linked to a sale order and
            # for moves with qty. done and not already linked to a SO line.
            if not sale_order or move.sale_line_id or not move.picked or not (
                (move.location_dest_id.usage in ['customer', 'transit'] and not move.move_dest_ids)
                or (move.location_id.usage == 'customer' and move.to_refund)
            ):
                continue

            product = move.product_id

            if line := sale_order.order_line.filtered(lambda l: l.product_id == product):
                move.sale_line_id = line[:1]
                continue

            quantity = move.quantity
            if move.location_id.usage in ['customer', 'transit']:
                quantity *= -1

            so_line_vals = {
                'move_ids': [(4, move.id, 0)],
                'name': product.with_context(
                    lang=sale_order.partner_id.lang
                ).get_product_multiline_description_sale(with_display_name=False),
                'order_id': sale_order.id,
                'product_id': product.id,
                'product_uom_qty': 0,
                'qty_delivered': quantity,
                'product_uom_id': move.uom_id.id,
            }
            so_line = sale_order.order_line.filtered(lambda sol: sol.product_id == product)
            if product.invoice_policy == 'delivery':
                # Check if there is already a SO line for this product to get
                # back its unit price (in case it was manually updated).
                so_line = sale_order.order_line.filtered(lambda sol: sol.product_id == product)
                if so_line:
                    so_line_vals['price_unit'] = so_line[0].price_unit
            elif product.invoice_policy == 'order':
                # No unit price if the product is invoiced on the ordered qty.
                so_line_vals['price_unit'] = 0
            # New lines should be added at the bottom of the SO (higher sequence number)
            if not so_line:
                so_line_vals['sequence'] = (
                    max(sale_order.order_line.mapped('sequence'), default=0) + len(sale_order_lines_vals) + 1
                )
            sale_order_lines_vals.append(so_line_vals)

        if sale_order_lines_vals:
            self.env['sale.order.line'].with_context(skip_procurement=True).create(sale_order_lines_vals)
        return super()._action_synch_order()

    @api.model
    def _prepare_merge_moves_distinct_fields(self):
        distinct_fields = super()._prepare_merge_moves_distinct_fields()
        distinct_fields.append('sale_line_id')
        return distinct_fields

    def _get_moves_by_invoice(self):
        moves_by_invoice = defaultdict(lambda: self.env['stock.move'])
        for move in self:
            for invoice in move.sale_line_id.invoice_lines.move_id:
                if invoice.state != 'posted':
                    continue
                moves_by_invoice[invoice] |= move
        return moves_by_invoice

    def _get_origin_company_domains(self, operator, value):
        domains = super()._get_origin_company_domains(operator, value)
        domains.append(Domain.AND([
            Domain.custom(
                to_sql=lambda table: SQL(
                    "%(move_company_id)s != %(sol_company_id)s",
                    move_company_id=table.company_id,
                    sol_company_id=table._join('sale_line_id').company_id,
                ),
            ),
            Domain('sale_line_id.company_id', operator, value),
        ]))
        return domains

    def _get_source_document(self):
        res = super()._get_source_document()
        return self.sale_line_id._filtered_access('read').order_id or res

    def _get_sale_order_lines(self):
        """ Return all possible sale order lines for one stock move. """
        self.ensure_one()
        return (self + self.browse(self._rollup_move_origs() | self._rollup_move_dests())).sale_line_id

    def _assign_picking_post_process(self, new=False):
        super(StockMove, self)._assign_picking_post_process(new=new)
        if new:
            picking_id = self.mapped('picking_id')
            sale_order_ids = self.mapped('sale_line_id.order_id')
            for sale_order_id in sale_order_ids:
                picking_id.message_post_with_source(
                    'mail.message_origin_link',
                    render_values={'self': picking_id, 'origin': sale_order_id},
                    subtype_xmlid='mail.mt_note',
                )

    def write(self, vals):
        res = super().write(vals)
        if 'product_id' in vals:
            for move in self:
                if move.sale_line_id and move.product_id != move.sale_line_id.product_id and move.sale_line_id.order_id.state != 'draft':
                    move.sale_line_id = False
        return res

    def _prepare_procurement_values(self):
        res = super()._prepare_procurement_values()
        # to pass sale_line_id fom SO to MO in mto
        if self.sale_line_id:
            res['sale_line_id'] = self.sale_line_id.id
            if self.sale_line_id.analytic_distribution:
                res['analytic_distribution'] = self.sale_line_id.analytic_distribution
        return res

    def _get_order_chain_key(self):
        if self.sale_line_id:
            return self.sale_line_id, ('to', 'customer')
        return super()._get_order_chain_key()

    def _reassign_sale_lines(self, sale_order):
        """ Link the moves to the lines of `sale_order`, matching them by
        product and packaging (see `_match_order_lines`). Moves that do not
        match any line get a new (0 ordered) line, whose delivered quantity is
        computed from the move.
        """
        if not self:
            return
        current_order = self.sale_line_id.order_id
        # Already linked to this order (e.g. lines copied by the onchange, or
        # the same order selected again): keep the current links. Moves of
        # several orders (merged transfer) are left as they are.
        if len(current_order) > 1 or current_order == sale_order:
            return
        if not sale_order:
            self.sale_line_id = False
            return
        lines = sale_order.order_line.filtered(lambda l: not l.display_type and l.product_id in self.product_id)
        # The moves of a transfer are all at the same step (same locations / type)
        step_key = self[:1]._get_order_step_key()

        def get_remaining_qty(line):
            return line._get_remaining_qty_for_step(step_key, excluded_moves=self)

        matching = self._match_order_lines(lines, lambda l: l.product_uom_id, get_remaining_qty)
        for move in self:
            move.sale_line_id = matching.get(move, False)
            if move.sale_line_id and move.state not in ('done', 'cancel'):
                move.write(move.sale_line_id._get_linked_delivery_move_vals(step_key))
        (self - self.env["stock.move"].concat(matching))._create_sale_lines(sale_order)

    def _create_sale_lines(self, sale_order):
        """ Create a sale line (0 ordered) for each move of `self`. """
        vals_list = []
        sequence = max(sale_order.order_line.mapped('sequence'), default=0)
        for move in self.filtered(lambda m: m.product_id.type == 'consu' and m.state != 'cancel'):
            product = move.product_id
            vals = {
                'move_ids': [Command.link(move.id)],
                'name': product.display_name,
                'order_id': sale_order.id,
                'product_id': product.id,
                'product_uom_qty': 0,
                'product_uom_id': move._get_matching_packaging().id,
            }
            same_product_lines = sale_order.order_line.filtered(lambda sol: sol.product_id == product)
            if product.invoice_policy == 'delivery':
                if same_product_lines:
                    vals['price_unit'] = same_product_lines[0].price_unit
            elif product.invoice_policy == 'order':
                vals['price_unit'] = 0
            sequence += 1
            vals['sequence'] = sequence
            vals_list.append(vals)
        # Same price logic as the standard lines created at delivery (_action_done).
        # skip_procurement: the goods are already in a transfer, the new line
        # must not create another delivery.
        lines = self.env['sale.order.line'].with_context(skip_procurement=True).create(vals_list)
        # qty_delivered is computed at creation, before the moves are linked
        self.env.add_to_compute(lines._fields['qty_delivered'], lines)
        return lines

    def _prepare_return_data(self):
        """Get return line data for the portal return label flow.

        :return: A dict with the move id, picking name, remaining returnable quantity, and lot name.
        :rtype: dict
        """
        self.ensure_one()
        returned_qty = sum(rm.quantity for rm in self.returned_move_ids if rm.state == "done")
        return {
            "move_id": self.id,
            "picking_name": self.picking_id.name,
            "remaining_delivered_qty": self.quantity - returned_qty,
            "lot_name": ", ".join(self.lot_ids.mapped("name")),
        }


class StockMoveLine(models.Model):
    _inherit = "stock.move.line"

    def _should_show_lot_in_invoice(self):
        return 'customer' in {self.location_id.usage, self.location_dest_id.usage} or self.env.ref('stock.stock_location_inter_company') in (self.location_id, self.location_dest_id)


class StockRule(models.Model):
    _inherit = 'stock.rule'

    def _get_custom_move_fields(self):
        fields = super(StockRule, self)._get_custom_move_fields()
        fields += ['sale_line_id', 'partner_id', 'sequence', 'to_refund']
        return fields


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    allow_spontaneous_returns = fields.Boolean(related="company_id.allow_spontaneous_returns")
    sale_id = fields.Many2one('sale.order', compute="_compute_sale_id", inverse="_set_sale_id", string="Sales Order", store=True, index='btree_not_null', init_storage=lambda model: None)
    # init_storage: Since group_id.sale_id is created in this module, no need for an UPDATE statement.
    return_reason_id = fields.Many2one("return.reason")

    @api.depends('reference_ids.sale_ids', 'move_ids.sale_line_id.order_id')
    def _compute_sale_id(self):
        for picking in self:
            # picking and move should have a link to the SO to see the picking on the stat button.
            # This will filter the move chain to the delivery moves only.
            sales_order = picking.move_ids.sale_line_id.order_id
            picking.sale_id = sales_order[0] if sales_order else False

    @api.depends('move_ids.sale_line_id')
    def _compute_move_type(self):
        super()._compute_move_type()
        for picking in self:
            sale_orders = picking.move_ids.sale_line_id.order_id
            if sale_orders:
                if any(so.picking_policy == "direct" for so in sale_orders):
                    picking.move_type = "direct"
                else:
                    picking.move_type = "one"

    @api.model
    def _get_order_reference_models(self):
        return super()._get_order_reference_models() + ['sale.order']

    @api.model
    def _get_order_reference_domain(self, model, picking_type_code=False, partner_id=False, company_id=False):
        domain = super()._get_order_reference_domain(model, picking_type_code, partner_id, company_id)
        if model == 'sale.order':
            domain &= Domain('state', '=', 'sale')
        return domain

    @api.model
    def _get_order_reference_date_field(self, model):
        if model == 'sale.order':
            return 'date_order'
        return super()._get_order_reference_date_field(model)

    def _get_order_reference(self):
        return self.sale_id or super()._get_order_reference()

    def _link_order_reference(self, order):
        super()._link_order_reference(order)
        if order and order._name == 'sale.order':
            self.sale_id = order
        elif self.sale_id:
            self.sale_id = False

    def _set_sale_id(self):
        for picking in self:
            sale_order = picking.sale_id
            references = sale_order.stock_reference_ids
            # Destination moves still link this picking to its original supply chain.
            chain_references = picking.move_ids.move_dest_ids.reference_ids
            picking._remove_reference(picking.reference_ids.filtered('sale_ids') - references - chain_references)
            if sale_order and not picking.partner_id:
                # Needed for the procurements of the SO to find the transfer
                picking.partner_id = picking._get_order_reference_partner(sale_order)
            if sale_order and not picking.move_ids:
                # Empty transfer: fill it with what remains to be done on the order lines
                picking._copy_sale_order_lines(sale_order)
            if sale_order:
                if not references:
                    references = self.env['stock.reference'].sudo().create({
                        'sale_ids': [Command.link(sale_order.id)],
                        'name': sale_order.sudo().name,
                    })
                picking._add_reference(references)
            picking.move_ids._reassign_sale_lines(sale_order)

    def _get_order_reference_partner(self, order):
        if order._name != 'sale.order':
            return super()._get_order_reference_partner(order)
        return order.partner_shipping_id

    def _get_order_reference_copy_vals(self, order):
        if order._name != 'sale.order':
            return super()._get_order_reference_copy_vals(order)
        return self._prepare_sale_order_copy_vals(order)

    def _prepare_sale_order_copy_vals(self, sale_order):
        """ Values of a move per goods line of `sale_order`, for the quantity
        not covered yet at the step of the picking (0 if the line is
        already fully covered: e.g. a new return of a fully returned order).
        Also sets the picking contact if empty. """
        self.ensure_one()
        if not self.partner_id:
            self.partner_id = sale_order.partner_shipping_id
        step_key = self._get_order_step_key()
        vals_list = []
        for line in sale_order.order_line.filtered(lambda l: not l.display_type and l.product_id.type == 'consu'):
            # Lines already fully covered are copied too, with a 0 quantity
            remaining = max(line._get_remaining_qty_for_step(step_key), 0)
            vals_list.append({
                'product_id': line.product_id.id,
                'product_uom_qty': line.product_id.uom_id._compute_quantity(remaining, line.product_uom_id),
                'uom_id': line.product_uom_id.id,
                'location_id': self.location_id.id,
                'location_dest_id': self.location_dest_id.id,
                'partner_id': sale_order.partner_shipping_id.id,
                'sale_line_id': line.id,
                'warehouse_id': sale_order.warehouse_id.id,
                'sequence': line.sequence,
                **line._get_linked_delivery_move_vals(step_key),
            })
        return vals_list

    def _copy_sale_order_lines(self, sale_order):
        """ Create a move per goods line of `sale_order` in the (empty) picking. """
        vals_list = self._prepare_sale_order_copy_vals(sale_order)
        return self.env['stock.move'].create([dict(vals, picking_id=self.id) for vals in vals_list])

    def _action_done(self):
        res = super()._action_done()
        sale_order_lines_vals = []
        for move in self.move_ids:
            ref_sale = move.picking_id.reference_ids.sale_ids
            sale_order = ref_sale and ref_sale[0] or move.sale_line_id.order_id
            # Creates new SO line only when pickings linked to a sale order and
            # for moves with qty. done and not already linked to a SO line.
            if not sale_order or move.sale_line_id or not move.picked or not (
                (move.location_dest_id.usage in ['customer', 'transit'] and not move.move_dest_ids)
                or (move.location_id.usage == 'customer' and move.to_refund)
            ):
                continue
            product = move.product_id
            quantity = move.quantity
            if move.location_id.usage in ['customer', 'transit']:
                quantity *= -1

            so_line_vals = {
                'move_ids': [(4, move.id, 0)],
                'name': product.display_name,
                'order_id': sale_order.id,
                'product_id': product.id,
                'product_uom_qty': 0,
                'qty_delivered': quantity,
                'product_uom_id': move.uom_id.id,
            }
            so_line = sale_order.order_line.filtered(lambda sol: sol.product_id == product)
            if product.invoice_policy == 'delivery':
                # Check if there is already a SO line for this product to get
                # back its unit price (in case it was manually updated).
                if so_line:
                    so_line_vals['price_unit'] = so_line[0].price_unit
            elif product.invoice_policy == 'order':
                # No unit price if the product is invoiced on the ordered qty.
                so_line_vals['price_unit'] = 0
            # New lines should be added at the bottom of the SO (higher sequence number)
            if not so_line:
                so_line_vals['sequence'] = (
                    max(sale_order.order_line.mapped('sequence'), default=0) + len(sale_order_lines_vals) + 1
                )
            sale_order_lines_vals.append(so_line_vals)

        if sale_order_lines_vals:
            self.env['sale.order.line'].with_context(skip_procurement=True).create(sale_order_lines_vals)
        return res

    def _create_return(self):
        return_picking = super()._create_return()
        return_reason_id = self.env.context.get("return_reason_id")
        if (
            return_reason_id
            and return_reason_id.isdigit()
            and self.env['return.reason'].browse(int(return_reason_id)).exists()
        ):
            return_picking.return_reason_id = int(return_reason_id)

        return return_picking

    def action_view_sale_order(self):
        self.ensure_one()
        if self.sale_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'sale.order',
                'res_id': self.sale_id.id,
                'view_mode': 'form',
            }
        return False

    def _log_less_quantities_than_expected(self, moves):
        """ Log an activity on sale order that are linked to moves. The
        note summarize the real processed quantity and promote a
        manual action.

        :param dict moves: a dict with a move as key and tuple with
        new and old quantity as value. eg: {move_1 : (4, 5)}
        """

        def _keys_in_groupby(sale_line):
            """ group by order_id and the sale_person on the order """
            return (sale_line.order_id, sale_line.order_id.user_id)

        def _render_note_exception_quantity(moves_information):
            """ Generate a note with the picking on which the action
            occurred and a summary on impacted quantity that are
            related to the sale order where the note will be logged.

            :param moves_information dict:
            {'move_id': ['sale_order_line_id', (new_qty, old_qty)], ..}

            :return: an html string with all the information encoded.
            :rtype: str
            """
            origin_moves = self.env['stock.move'].browse([move.id for move_orig in moves_information.values() for move in move_orig[0]])
            origin_picking = origin_moves.mapped('picking_id')
            values = {
                'origin_moves': origin_moves,
                'origin_picking': origin_picking,
                'moves_information': moves_information.values(),
            }
            return self.env['ir.qweb']._render('sale_stock.exception_on_picking', values)

        documents = self.sudo()._log_activity_get_documents(moves, 'sale_line_id', 'DOWN', _keys_in_groupby)
        self._log_activity(_render_note_exception_quantity, documents)

        return super(StockPicking, self)._log_less_quantities_than_expected(moves)

    def _prepare_return_move_default_values(self, move_id):
        vals = super()._prepare_return_move_default_values(move_id)
        if move_id.sale_line_id:
            vals['sale_line_id'] = move_id.sale_line_id.id
        return vals

    def _prepare_return_picking_default_values(self):
        vals = super()._prepare_return_picking_default_values()
        if self.sale_id:
            vals['sale_id'] = self.sale_id.id
        return vals

    def _get_related_account_moves(self):
        return self.move_ids.sale_line_id.invoice_lines.move_id or super()._get_related_account_moves()


class StockLot(models.Model):
    _inherit = 'stock.lot'

    sale_order_ids = fields.Many2many('sale.order', string="Sales Orders", compute='_compute_sale_order_ids')
    sale_order_count = fields.Integer('Sale order count', compute='_compute_sale_order_ids')

    @api.depends('name')
    def _compute_sale_order_ids(self):
        sale_orders = defaultdict(set)
        move_lines = self.env['stock.move.line'].search([
            ('lot_id', 'in', self.ids),
            ('state', '=', 'done'),
            ('move_id.sale_line_id.order_id', '!=', False),
            ('move_id.picking_id.location_dest_id.usage', 'in', ('customer', 'transit')),
        ])
        for ml in move_lines:
            so = ml.move_id.sale_line_id.order_id
            if so.with_user(self.env.user).has_access('read'):
                sale_orders[ml.lot_id.id].add(so.id)
        for lot in self:
            so_ids = sale_orders.get(lot.id, set())
            lot.sale_order_ids = [Command.set(list(so_ids))]
            lot.sale_order_count = len(so_ids)

    def action_view_so(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("sale.action_orders")
        action['domain'] = [('id', 'in', self.mapped('sale_order_ids.id'))]
        action['context'] = dict(self.env.context, create=False)
        return action

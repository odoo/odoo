"""
Link a transfer to an order (SO / PO / MO) from its Source Document (POC).

Overview (the detailed reasons are in the docstrings of each method):

- UI: the `order_reference` widget on `origin` (static/src/fields/order_reference)
  keeps the Source Document a free text, but also proposes the orders of every
  reference model in one flat list: orders of the transfer contact first, then
  the other ones, the most relevant model first (`_get_order_reference_flow`)
  and the most recent first. Selecting one writes `origin` + `order_reference`.

- `order_reference` (computed, not stored) is set through its inverse, which
  delegates to the order modules (`_link_order_reference`): sale_stock sets
  `sale_id`, purchase_stock the PO references, mrp the production group.

- Linking a transfer to an order:
    * empty transfer: one move per goods line of the order is copied, for the
      quantity not done yet at the step of the transfer (0 when already fully
      covered: the lines are always copied). The copy is also done by an
      onchange so that the lines show up before saving.
    * transfer with moves: the moves are matched with the order lines by
      product and packaging (`stock.move._match_order_lines`), even if the
      delivered / received quantity then exceeds the ordered one (product
      decision: simpler than splitting moves). Moves whose product is not on
      the SO / PO get a new 0-ordered line. A MO is never changed.

- Multi-steps flows: every move of a chain shares the same order line, so the
  quantity already covered is computed per step (`_compute_order_step_key`),
  and returns are deducted at the partner steps (`_get_order_remaining_qty`).
  Moves linked by hand are chained with the not yet chained moves of the
  previous / next step of the same line (`_chain_order_step_moves`), so that
  the standard push does not create duplicated moves.

- Moves linked by hand are made to look like the moves created by the
  procurements (origin, forecasted location, deadline: see sale_stock), so
  that later quantity changes on the order merge into them.

Known limits / decisions:
- On master, the next steps of a delivery are pushed when the previous step is
  done: before that, the coverage of a later step (e.g. an empty OUT linked
  while the PICK is not done) does not see the future pushed moves.
- A receipt recreated by hand for a MTO PO is not chained to the SO delivery:
  the standard `_trigger_assign` already reserves first the moves sharing a
  reference with the received goods (soft priority, accepted).
- MO: only "Pick Components" / "Store Finished Product" transfers are copied /
  chained (see mrp `_set_production`); other transfers only get the reference.
"""
from collections import defaultdict

from odoo import api, fields, models
from odoo.fields import Command
from odoo.fields import Domain


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    order_reference = fields.Reference(
        selection='_selection_order_reference', string="Order Reference",
        compute='_compute_order_reference', inverse='_inverse_order_reference',
        readonly=False,
        help="Sales, purchase or manufacturing order this transfer is linked to. "
             "Changing it re-links the operations to the lines of the selected order.")

    # ------------------------------------------------------------------
    # Hooks to be extended by the order modules (sale_stock, purchase_stock, mrp)
    # ------------------------------------------------------------------

    @api.model
    def _get_order_reference_models(self):
        """ Return the order models that can be used as reference, in the
        default display order.

        :return: list of model names
        """
        return []

    @api.model
    def _get_order_reference_domain(self, model, picking_type_code=False, partner_id=False, company_id=False):
        """ Domain used to search the records of `model` proposed in the reference widget. """
        domain = Domain.TRUE
        if company_id and 'company_id' in self.env[model]._fields:
            domain &= Domain('company_id', 'in', [company_id, False])
        return domain

    # Order of the reference models for each flow, the most relevant first.
    # Kept in stock (with the models of the other modules) to have the whole
    # product rule in one place; models not installed are simply skipped.
    _ORDER_REFERENCE_FLOW_MODELS = {
        'sale': ['sale.order', 'mrp.production', 'purchase.order'],
        'purchase': ['purchase.order', 'sale.order', 'mrp.production'],
        'production': ['mrp.production', 'sale.order', 'purchase.order'],
        False: ['sale.order', 'purchase.order', 'mrp.production'],
    }

    @api.model
    def _get_order_reference_type_flows(self, warehouse):
        """ Flow of the operation types of `warehouse` used in multi-steps routes.

        :return: dict {stock.picking.type: 'sale' | 'purchase' | 'production'}
        """
        return {
            warehouse.pick_type_id: 'sale',
            warehouse.pack_type_id: 'sale',
            warehouse.store_type_id: 'purchase',
            warehouse.qc_type_id: 'purchase',
        }

    @api.model
    def _get_order_reference_flow(self, picking_type, location, location_dest):
        """ Guess the flow of a transfer, to list the most relevant orders first:
            1. to Customers (or a child, even internal): delivery -> 'sale',
            2. to Vendors (or a child): vendor return -> 'purchase',
            3. from Vendors (or a child): receipt -> 'purchase',
            4. from Customers (or a child): customer return -> 'sale',
            5. intermediate step of a warehouse route, from its operation type:
               pick / pack -> 'sale', storage / quality control -> 'purchase',
               (mrp) pick components / store finished product -> 'production',
            6. otherwise (custom internal types): False.
        The location rules apply whatever the operation type, custom ones included.
        """
        customers = self.env.ref('stock.stock_location_customers', raise_if_not_found=False)
        vendors = self.env.ref('stock.stock_location_suppliers', raise_if_not_found=False)

        def is_in(loc, root, usage):
            return loc and (loc.usage == usage or (root and loc._child_of(root)))

        if is_in(location_dest, customers, 'customer'):
            return 'sale'
        if is_in(location_dest, vendors, 'supplier') or is_in(location, vendors, 'supplier'):
            return 'purchase'
        if is_in(location, customers, 'customer'):
            return 'sale'
        if picking_type.warehouse_id:
            return self._get_order_reference_type_flows(picking_type.warehouse_id).get(picking_type, False)
        return False

    @api.model
    def _get_order_reference_model_order(self, picking_type, location, location_dest):
        """ Reference models, the most relevant first for the flow of the transfer. """
        flow = self._get_order_reference_flow(picking_type, location, location_dest)
        preferred = self._ORDER_REFERENCE_FLOW_MODELS.get(flow, self._ORDER_REFERENCE_FLOW_MODELS[False])
        rank = {model: i for i, model in enumerate(preferred)}
        return sorted(self._get_order_reference_models(), key=lambda model: rank.get(model, len(rank)))

    @api.model
    def _get_order_reference_date_field(self, model):
        """ Date of the orders of `model`: the most recent orders are listed first. """
        return 'create_date'

    @api.model
    def _selection_order_reference(self):
        return [
            (model, self.env['ir.model']._get(model).name)
            for model in self._get_order_reference_models()
        ]

    @api.model
    def _compute_order_step_key(self, location, location_dest, picking_type):
        """ Identify the step of a flow, to know which part of an order line is
        already covered at that step. In multi-steps flows, every move of the
        chain shares the same order line (e.g. pick / pack / ship moves all have
        the same sale_line_id), so the covered quantity must be computed per step:
            - the step towards / from the partner (delivery, receipt, returns) is
              identified by the partner location usage, whatever the operation
              type used (a manual delivery covers what a cancelled one did not),
            - the intermediate steps by their operation type.
        """
        if location_dest.usage in ('customer', 'supplier'):
            return ('to', location_dest.usage)
        if location.usage in ('customer', 'supplier'):
            return ('from', location.usage)
        return ('type', picking_type.id)

    def _get_order_step_key(self):
        self.ensure_one()
        return self._compute_order_step_key(self.location_id, self.location_dest_id, self.picking_type_id)

    def _get_order_reference(self):
        """ Return the order (SO/PO/MO) currently linked to the picking. """
        self.ensure_one()
        return False

    def _get_order_reference_partner(self, order):
        """ Contact set on the transfer linked to `order` when it has none. """
        return self.env['res.partner']

    def _get_order_reference_copy_vals(self, order):
        """ Values of the moves to create when the empty picking is linked to
        `order` (without `picking_id`): one per goods line of the order. Also
        used by the onchange, so that the lines appear before saving.
        Each order module returns the values for its own model.

        :return: list of stock.move values
        """
        self.ensure_one()
        return []

    @api.onchange('order_reference')
    def _onchange_order_reference(self):
        """ Transfer linked to an order: set the order contact if empty and,
        if the transfer is empty, show the order lines right away.
        They are created with their link to the order lines, so saving only
        has to add the references. """
        order = self.order_reference
        if order and not self.partner_id:
            self.partner_id = self._get_order_reference_partner(order)
        if order and not self.move_ids:
            vals_list = self._get_order_reference_copy_vals(order)
            if vals_list:
                self.move_ids = [Command.create(vals) for vals in vals_list]

    def _link_order_reference(self, order):
        """ Link the picking (and its moves) to `order`, or unlink it from its
        current order(s) of the other types when `order` has another model.

        Each order module unlinks its own model when `order` is not of that
        model, and links + matches the moves when it is.
        """
        self.ensure_one()

    # ------------------------------------------------------------------
    # Compute / inverse
    # ------------------------------------------------------------------

    def _compute_order_reference(self):
        for picking in self:
            order = picking._get_order_reference()
            picking.order_reference = f'{order._name},{order.id}' if order else False

    def _inverse_order_reference(self):
        for picking in self:
            order = picking.order_reference
            # No shortcut when the order looks unchanged: the moves may already
            # be linked to its lines (copied by the onchange) while the
            # references are not set yet. Linking again is harmless.
            if order and not picking.origin:
                picking.origin = order.display_name
            picking._link_order_reference(order or False)
            if order:
                # Moves pushed from these moves to a next step take their
                # origin, which is added to the Source Document of the next
                # transfer: the order name, not the name of this transfer.
                picking.move_ids.filtered(lambda m: not m.origin).origin = order.display_name
                picking.move_ids._chain_order_step_moves()

    # ------------------------------------------------------------------
    # Widget
    # ------------------------------------------------------------------

    @api.model
    def search_order_references(self, name='', picking_type_id=False, location_id=False, location_dest_id=False,
                                partner_id=False, company_id=False, limit=7):
        """ Called by the `order_reference` widget (Source Document): search the
        orders of every reference model at once, in a single list:
          1. the orders of the transfer contact, the most relevant model first
             (see `_get_order_reference_flow`), then the most recent,
          2. then the other orders, in the same order.

        :return: list of {'model', 'id', 'display_name', 'partner', 'date'}
        """
        picking_type = self.env['stock.picking.type'].browse(picking_type_id)
        location = self.env['stock.location'].browse(location_id)
        location_dest = self.env['stock.location'].browse(location_dest_id)
        partner = self.env['res.partner'].browse(partner_id).commercial_partner_id

        def to_values(model, records):
            date_field = self._get_order_reference_date_field(model)
            return [{
                'model': model,
                'id': record.id,
                'display_name': record.display_name,
                'partner': 'partner_id' in record._fields and record.partner_id.display_name or '',
                'date': record[date_field] and fields.Date.to_string(fields.Datetime.context_timestamp(self, record[date_field])) or '',
            } for record in records]

        contact_records = []
        other_records = []
        for model in self._get_order_reference_model_order(picking_type, location, location_dest):
            Model = self.env[model]
            if not Model.has_access('read'):
                continue
            domain = self._get_order_reference_domain(model, picking_type.code, partner_id, company_id)
            if name:
                domain &= Domain('display_name', 'ilike', name)
            order = f'{self._get_order_reference_date_field(model)} desc, id desc'
            others_domain = domain
            if partner and 'partner_id' in Model._fields:
                contact_domain = Domain('partner_id', 'child_of', partner.id)
                contact_records += to_values(model, Model.search(domain & contact_domain, order=order, limit=limit))
                # The contact orders are only listed once, at the top
                others_domain &= ~contact_domain
            others = Model.search(others_domain, order=order, limit=limit)
            other_records += to_values(model, others)
        return contact_records + other_records


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _get_order_step_key(self):
        self.ensure_one()
        return self.env['stock.picking']._compute_order_step_key(
            self.location_id, self.location_dest_id, self.picking_type_id or self.picking_id.picking_type_id)

    def _get_order_covered_qty(self, step_key, excluded_moves=None):
        """ Quantity (product uom) covered by the moves of `self` (the moves of
        an order line) at the step `step_key`, ignoring `excluded_moves`.
        Done moves count for their done quantity, the other ones for their demand.
        """
        excluded_moves = excluded_moves or self.browse()
        moves = self.filtered(lambda m: m.state != 'cancel' and m not in excluded_moves and m._get_order_step_key() == step_key)
        return sum(m.quantity_product_uom if m.state == 'done' else m.product_qty for m in moves)

    def _get_order_remaining_qty(self, ordered_qty, step_key, forward_key, excluded_moves=None):
        """ Quantity of an order line (whose moves are `self`) still to handle
        at the step `step_key`, in product uom.

        At the partner steps, returns are deducted: `forward_key` is the
        step of the normal flow (e.g. ('to', 'customer') for a SO), the
        reverse step is the return one.
            - normal flow: ordered - (sent - returned): a returned quantity
              can be delivered / received again,
            - return: sent - returned, the quantity that can still be returned.
        The intermediate steps only count their own moves.
        """
        backward_key = ('from' if forward_key[0] == 'to' else 'to', forward_key[1])
        if step_key not in (forward_key, backward_key):
            return ordered_qty - self._get_order_covered_qty(step_key, excluded_moves)
        net_qty = self._get_order_covered_qty(forward_key, excluded_moves) - self._get_order_covered_qty(backward_key, excluded_moves)
        return ordered_qty - net_qty if step_key == forward_key else net_qty

    def _get_order_chain_key(self):
        """ Order line of the move, used to chain the steps of a multi-steps
        flow, with the step key of its normal flow (see `_get_order_remaining_qty`).

        :return: (order line, forward step key) or (False, False)
        """
        self.ensure_one()
        return False, False

    def _chain_order_step_moves(self):
        """ Chain the moves of `self` (just linked to an order) with the moves of
        the previous / next step of the same order line that are not chained
        yet, e.g. a pick linked by hand then a pack linked to the same order.

        Without that, validating the pick would push a new pack move next
        to the one of the pack linked by hand (duplicated lines); chained,
        the push is skipped (see `_skip_push`) and the pack is reserved from
        the pick, as in the standard flow. Returns are not chained.
        """
        def chain_key(move):
            line, forward_key = move._get_order_chain_key()
            if not line:
                return False
            backward_key = ('from' if forward_key[0] == 'to' else 'to', forward_key[1])
            if move._get_order_step_key() == backward_key:
                return False
            return line

        def is_open(move):
            return move.state not in ('done', 'cancel')

        for move in self.filtered(lambda m: m.state != 'cancel'):
            line = chain_key(move)
            if not line:
                continue
            line_moves = line.move_ids - self
            # Previous step: moves not done yet bringing the goods where this move takes them
            if is_open(move) and not move.move_orig_ids:
                previous = line_moves.filtered(lambda m: is_open(m) and chain_key(m) == line
                    and not m.move_dest_ids.filtered(is_open) and m.product_id == move.product_id
                    and (m.location_dest_id._child_of(move.location_id) or move.location_id._child_of(m.location_dest_id)))
                if previous:
                    move.write({'move_orig_ids': [Command.link(m.id) for m in previous], 'procure_method': 'make_to_order'})
            # Next step: moves waiting for the goods this move brings
            if not move.move_dest_ids.filtered(is_open):
                following = line_moves.filtered(lambda m: is_open(m) and chain_key(m) == line
                    and not m.move_orig_ids and m.product_id == move.product_id
                    and (m.location_id._child_of(move.location_dest_id) or move.location_dest_id._child_of(m.location_id)))
                if following:
                    following.procure_method = 'make_to_order'
                    move.move_dest_ids = [Command.link(m.id) for m in following]

    def _get_matching_packaging(self):
        """ Packaging (uom) the move is handled in: used to prioritize the matching. """
        self.ensure_one()
        return self.packaging_uom_id or self.uom_id

    def _match_order_lines(self, lines, get_packaging, get_remaining_qty):
        """ Match the moves in `self` with the order `lines` (SO lines, PO lines,
        MO component moves...).

        The matching is done by product, then gives priority to:
          1. same packaging and same quantity,
          2. other packaging but same quantity (e.g. 12 Units <-> 2 Packs of 6),
          3. same packaging, line not fully covered yet,
          4. other packaging, line not fully covered yet,
          5. same packaging,
          6. any line of the same product.
        The covered quantity is computed per step (see `_get_order_step_key`).
        Steps 5 and 6 link moves to lines already fully covered, even if the
        delivered / received quantity then exceeds the ordered one: simpler
        than splitting moves. Only moves whose product is not on the order
        remain unmatched (and get a new line).
        Within a step, the line whose remaining quantity is the closest to the
        move quantity wins. A line can be matched with several moves.

        :param lines: recordset of order lines
        :param get_packaging: function(line) -> uom.uom (packaging of the line)
        :param get_remaining_qty: function(line) -> remaining qty to cover, in product uom
        :return: dict {move: line} (unmatched moves are not in the dict)
        """
        lines_by_product = defaultdict(list)
        for line in lines:
            lines_by_product[line.product_id].append(line)
        remaining = {line: get_remaining_qty(line) for line in lines}

        def same_packaging(move, line):
            return move._get_matching_packaging() == get_packaging(line)

        def is_close(move, line):
            return move.product_id.uom_id.compare(remaining[line], move.product_qty) == 0

        def not_covered(move, line):
            return move.product_id.uom_id.compare(remaining[line], 0) > 0

        steps = [
            lambda m, l: same_packaging(m, l) and is_close(m, l),
            is_close,
            lambda m, l: same_packaging(m, l) and not_covered(m, l),
            not_covered,
            same_packaging,
            lambda m, l: True,
        ]
        res = {}
        # Biggest moves first: they are the most constraining ones.
        moves = self.sorted(lambda m: (-m.product_qty, m.id))
        for step in steps:
            for move in moves:
                if move in res:
                    continue
                candidates = [line for line in lines_by_product[move.product_id] if step(move, line)]
                if not candidates:
                    continue
                line = min(candidates, key=lambda l: abs(remaining[l] - move.product_qty))
                res[move] = line
                remaining[line] -= move.product_qty
        return res

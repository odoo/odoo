# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models, _, Command
from odoo.fields import Domain
from odoo.tools import OrderedSet
from odoo.tools.misc import clean_context
from odoo.tools.sql import SQL
from odoo.exceptions import UserError, ValidationError

VALUATION_DICT = {
    'value': 0,
    'quantity': 0,
    'description': False,
}


class StockMove(models.Model):
    _inherit = "stock.move"

    cogs_aml_ids = fields.Many2many(
        'account.move.line', string="COGS lines",
        compute='_compute_cogs_aml_ids', compute_sudo=True,
        help="Account move lines using this move in order to compute their COGS"
    )
    to_refund = fields.Boolean(
        "Update quantities on SO/PO", copy=True, default=True,
        help='Trigger a decrease of the delivered/received quantity in the associated Sale Order/Purchase Order')
    company_currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Company Currency', readonly=True)
    value = fields.Monetary(
        "Value", currency_field='company_currency_id', copy=False,
        help="The current value of the move. It's zero if the move is not valued.")
    value_justification = fields.Text(
        "Value Description", compute="_compute_value_justification")
    value_computed_justification = fields.Text(
        "Computed Value Description", compute="_compute_value_justification")
    # Useful for testing and custom valuation
    value_manual = fields.Monetary(
        "Manual Value", currency_field='company_currency_id',
        compute="_compute_value_manual", inverse="_inverse_value_manual")
    standard_price = fields.Float(compute='_compute_standard_price', string='Standard Price')

    # To remove and only use value
    price_unit = fields.Float("Price Unit")
    is_in = fields.Boolean(string='Is Incoming (valued)', compute='_compute_is_in', store=True)
    is_out = fields.Boolean(string='Is Outgoing (valued)', compute='_compute_is_out', store=True)
    is_dropship = fields.Boolean(string='Is Dropship', compute='_compute_is_dropship', store=True)
    is_valued = fields.Boolean(string='Is Valued', compute='_compute_is_valued')
    remaining_qty = fields.Float(
        string='Remaining Quantity', compute='_compute_remaining_qty', search='search_remaining_qty')
    remaining_value = fields.Monetary(
        currency_field='company_currency_id',
        string='Remaining Value', compute='_compute_remaining_value')

    origin_company_id = fields.Many2one('res.company', string='Origin Company', compute='_compute_origin_company_id', search='_search_origin_company_id', compute_sudo=True,
                                        help='Only set if the move is generated from a document belonging to another company')
    order_partner_id = fields.Many2one('res.partner', compute='_compute_order_partner_id', compute_sql='_compute_sql_order_partner_id', compute_sudo=True,
                                      help="If the move originates from a document from another company, contains that company's partner, otherwise the move's partner.")
    analytic_account_line_ids = fields.Many2many('account.analytic.line', copy=False)
    account_move_id = fields.Many2one('account.move', 'stock_move_id', copy=False, index="btree_not_null")
    invoice_line_ids = fields.One2many('account.move.line', 'stock_move_id', 'Invoice Line', index='btree_not_null')
    product_value_ids = fields.One2many('product.value', 'move_id', 'Product Value', index='btree_not_null')

    def search_remaining_qty(self, operator, value):
        if operator != '=' or not isinstance(value, bool) or value is not True:
            raise UserError(_("Only is set (= True) is supported in search for remaining_qty."))
        products = 'default_product_id' in self.env.context and self.env['product.product'].browse(self.env.context['default_product_id']) or self.env['product.product']
        if not products:
            products = self.env['product.product'].search([('is_storable', '=', True), ('qty_available', '>', 0)])
        move_ids = []
        for company in self.env.companies:
            for qty_by_move in products.with_company(company)._get_remaining_moves().values():
                for move in qty_by_move:
                    move_ids.append(move.id)
        return [('id', 'in', move_ids)]

    @api.depends('product_id.standard_price')
    def _compute_standard_price(self):
        for move in self:
            move.standard_price = move.product_id.with_company(move.company_id).standard_price

    def _compute_cogs_aml_ids(self):
        self.cogs_aml_ids = False

    @api.depends('state', 'move_line_ids')
    def _compute_is_in(self):
        for move in self:
            if move.state != 'done':
                move.is_in = False
                continue
            move.is_in = move._is_in()

    @api.depends('state', 'move_line_ids')
    def _compute_is_out(self):
        for move in self:
            if move.state != 'done':
                move.is_out = False
                continue
            move.is_out = move._is_out()

    @api.depends('state')
    def _compute_is_dropship(self):
        for move in self:
            if move.state != 'done':
                move.is_dropship = False
                continue
            move.is_dropship = move._is_dropshipped() or move._is_dropshipped_returned()

    @api.depends('state', 'move_line_ids')
    def _compute_is_valued(self):
        for move in self:
            move.is_valued = move.is_in or move.is_out

    def _compute_origin_company_id(self):
        self.origin_company_id = False

    def _search_origin_company_id(self, operator, value):
        domains = self._get_origin_company_domains(operator, value)
        if not domains:
            return Domain.FALSE

        return [('id', 'in', self._search(Domain.OR(domains)))]

    @api.depends('partner_id')
    def _compute_order_partner_id(self):
        for move in self:
            move.order_partner_id = move.partner_id

    def _compute_sql_order_partner_id(self, table):
        return SQL("%s", table.partner_id)

    def _compute_value_manual(self):
        for move in self:
            move.value_manual = move.value

    def _compute_value_justification(self):
        self.value_justification = False
        self.value_computed_justification = False
        for move in self:
            if not move.is_in:
                continue
            move.value_justification = move._get_value_data()['description']
            computed_value_data = move._get_value_data(ignore_manual_update=True)
            if computed_value_data['description'] == move.value_justification:
                move.value_computed_justification = False
            else:
                value = move.company_currency_id.format(computed_value_data['value'])
                move.value_computed_justification = self.env._(
                    'Computed value: %(value)s\n%(description)s',
                    value=value, description=computed_value_data['description'])

    @api.depends('quantity', 'product_id.stock_move_ids.value')
    def _compute_remaining_qty(self):
        for company, moves in self.grouped('company_id').items():
            products = moves.product_id
            remaining_by_product = products.with_company(company)._get_remaining_moves()

            for move in moves:
                move.remaining_qty = remaining_by_product.get(move.product_id, {}).get(move, 0)

    @api.depends('value', 'remaining_qty', 'product_id.standard_price')
    def _compute_remaining_value(self):
        for move in self:
            if not move.is_in:
                move.remaining_value = 0
                continue
            if move.product_id.cost_method == 'fifo':
                ratio = move.remaining_qty / move.quantity if move.quantity else 0
                move.remaining_value = ratio * move.value if ratio else 0
            else:
                move.remaining_value = move.remaining_qty * move.standard_price

    @api.depends_context('for_product_value')
    def _compute_display_name(self):
        if not self.env.context.get('for_product_value'):
            return super()._compute_display_name()
        for move in self:
            move.display_name = move.reference

    def write(self, vals):
        """ Editing the done date of a valued move (to the past or the future) shifts the
        on-hand context of every move in between, so the valuation has to be replayed
        from the earliest impacted date.
        """
        recompute_date = None
        if vals.get('date') and not self.env.context.get('skip_valuation_replay'):
            new_date = fields.Datetime.to_datetime(vals['date'])
            impacted_moves = self.filtered(lambda m: (m.is_in or m.is_out) and m.date != new_date)
            recompute_date = min([*impacted_moves.mapped('date'), new_date]) if impacted_moves else False
        res = super().write(vals)
        if recompute_date:
            impacted_moves._set_value(recompute_date=recompute_date)
        return res

    def _read_group_select(self, table, aggregate_spec):
        if aggregate_spec in (
            "remaining_qty:sum",
            "remaining_value:sum",
            "remaining_value:sum_currency",
        ):
            return super()._read_group_select(table, 'id:recordset')
        return super()._read_group_select(table, aggregate_spec)

    def _read_group_postprocess_aggregate(self, aggregate_spec, raw_values):
        if aggregate_spec in ('remaining_qty:sum', 'remaining_value:sum', 'remaining_value:sum_currency'):
            column = super()._read_group_postprocess_aggregate('id:recordset', raw_values)
            field = 'remaining_qty' if aggregate_spec == 'remaining_qty:sum' else 'remaining_value'
            field_name, op = aggregate_spec.split(':')
            if op == 'sum':
                return (sum(records.mapped(field)) for records in column)
            if op == 'sum_currency':
                return (sum(record.company_currency_id._convert(
                    from_amount=record[field_name],
                    to_currency=self.env.company.currency_id,
                ) for record in records) for records in column)
        return super()._read_group_postprocess_aggregate(aggregate_spec, raw_values)

    def _inverse_picked(self):
        super()._inverse_picked()
        self.sudo()._create_analytic_move()

    def _inverse_value_manual(self):
        for move in self:
            if move.value_manual == move.value or move.product_id.tracking is None:
                continue
            self.env['product.value'].create({
                'move_id': move.id,
                'value': move.value_manual,
                'company_id': move.company_id.id,
            })

    def action_adjust_valuation(self):
        if len(self) != 1:
            raise UserError(_("You can only adjust valuation for one move at a time."))
        action = self.env['ir.actions.act_window']._for_xml_id("stock_account.product_value_action")
        product = self.product_id if len(self.product_id) == 1 else False
        if product:
            action['name'] = _('Adjust Valuation: %(product)s', product=product.display_name)
        action['target'] = 'new'
        action['context'] = {
            'default_move_id': self.id,
        }
        return action

    def _action_done(self, cancel_backorder=False):
        self = self.sudo()  # noqa: PLW0642
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        moves_out = moves.filtered(lambda m: m.is_out)
        moves_in = moves.filtered(lambda m: m.is_in or m.is_dropship)
<<<<<<< a84a2d9daaf3868925109f26e160dea1ded8e71d
        moves_out.with_context(no_create_missing=True)._set_value()
        moves_in.with_context(no_create_missing=True)._set_value()
||||||| bdf1f276a8c884af5a20ac72ba6b6e61b7b56b88
        moves_in._set_value()
=======
        out_products = moves_out.product_id
        moves_in_incremental = moves_in.filtered(lambda m: not moves_out or (
            m.product_id not in out_products
            and m.product_id.with_company(m.company_id).cost_method == 'average'
        ))
        moves_in_incremental.with_context(std_price_incremental_recompute=True)._set_value()
        (moves_in - moves_in_incremental).with_context(std_price_incremental_recompute=False)._set_value()
>>>>>>> 928d78a4f8e96caf84dd8aaec0a1b887d6cc4e37
        moves._create_account_move()
        (moves_in | moves_out).sudo()._create_analytic_move()
        return moves

    def _create_account_move(self):
        """ Create account move for specific location or analytic.

        One account move is created per company and accounting partner, as moves
        validated together may belong to pickings of different partners or companies.
        """
        moves_by_company_partner = defaultdict(lambda: self.env['stock.move'])
        for move in self:
            if move._should_create_account_move():
                moves_by_company_partner[move.company_id, move._get_partner_id_for_valuation_lines()] |= move

        account_moves = self.env['account.move']
        for (company, partner_id), moves in moves_by_company_partner.items():
            aml_vals_list = []
            for move in moves:
                aml_vals_list += move._get_account_move_line_vals()
            if not aml_vals_list:
                continue

            move_refs = list(set(moves.mapped('reference')))
            joined_refs = ", ".join(move_refs)
            if len(joined_refs) > 43:
                joined_refs = joined_refs[:40] + "..."

            account_move = self.env['account.move'].sudo().create({
                'ref': joined_refs,
                'partner_id': partner_id,
                'journal_id': company.account_stock_journal_id.id,
                'line_ids': [Command.create(aml_vals) for aml_vals in aml_vals_list],
                'date': self.env.context.get('force_period_date') or fields.Date.context_today(self),
            })
            moves.account_move_id = account_move.id
            account_move._post()
            account_moves |= account_move
        return account_moves

    def _get_partner_id_for_valuation_lines(self):
        return (self.picking_id.partner_id and self.env['res.partner']._find_accounting_partner(self.picking_id.partner_id).id) or False

    def _create_analytic_move(self):
        for move in self:
            analytic_line_vals = move._prepare_analytic_lines()
            if analytic_line_vals:
                move.analytic_account_line_ids += self.env['account.analytic.line'].sudo().create(analytic_line_vals)

    def _get_account_move_line_vals(self):
        if self.location_id.valuation_account_id:
            debit_acc = self.product_id._get_product_accounts()['stock_valuation']
            credit_acc = self.location_id.valuation_account_id
        else:
            debit_acc = self.location_dest_id.valuation_account_id
            credit_acc = self.product_id._get_product_accounts()['stock_valuation']
        value = self.value if self.is_in else -self.value

        account_move = self.sudo().account_move_id
        locked = bool(account_move) and bool(account_move.company_id._get_lock_date_violations(
            account_move.date, sale=False, purchase=False))

        common_vals = {
            'name': self.reference + ' - ' + self.product_id.name,
            'product_id': self.product_id.id,
            'stock_move_id': self.id,
            'move_id': account_move.id,
        }
        invoice_lines = self.sudo().invoice_line_ids
        existing_balance = sum(invoice_lines.filtered(lambda l: l.account_id == credit_acc).mapped('balance'))
        correction_line_vals = []
        for account, balance in ((credit_acc, -value - existing_balance), (debit_acc, value + existing_balance)):
            if self.company_currency_id.is_zero(balance):
                continue
            existing_lines = invoice_lines.filtered(lambda l: l.account_id == account)
            if len(existing_lines) > 1 and credit_acc == debit_acc:
                # Edge case that would result in updating the same line, resulting with multiple lines with the same balance.
                existing_lines = existing_lines.filtered(lambda l: l.balance < 0 if balance < 0 else l.balance > 0)

            if not locked and existing_lines:
                existing_line = existing_lines[-1]
                existing_line.with_context(check_move_validity=False).write({
                    **common_vals,
                    'account_id': account.id,
                    'balance': existing_line.balance + balance,
                })
            else:
                correction_line_vals.append({**common_vals, 'account_id': account.id, 'balance': balance})
        return correction_line_vals

    def _update_accounting_entries(self):
        done_moves = self.filtered(lambda m: m.state == 'done')
        if not done_moves:
            # Prevents a lot of checks for no reason.
            return

        for company, moves in done_moves.grouped('company_id').items():
            moves = moves.with_company(company)
            correction_line_vals = []
            move_ids_to_create = set()
            for move in moves:
                if move._should_create_account_move():
                    if move.account_move_id:
                        correction_line_vals += move._get_account_move_line_vals()
                    elif not self.env.context.get('no_create_missing'):
                        # If previous value was 0, then no line would be existing yet.
                        move_ids_to_create.add(move.id)
            if move_ids_to_create:
                moves_to_create = moves.browse(move_ids_to_create)
                moves_to_create._create_account_move()
            moves_with_cogs = moves.filtered('cogs_aml_ids')
            moves_without_cogs = moves - moves_with_cogs
            correction_line_vals += moves_with_cogs.cogs_aml_ids._set_cogs()
            if moves_without_cogs:
                # If previous value was zero, then no cogs would existing yet.
                moves_by_invoices = moves_without_cogs._get_moves_by_invoice()
                locked_cogs_vals, unlocked_cogs_vals = [], []
                for invoice in moves_by_invoices:
                    invoice = invoice.with_company(invoice.company_id)
                    locked = bool(invoice.company_id._get_lock_date_violations(invoice.date, sale=False, purchase=False))
                    cogs_vals_list = locked_cogs_vals if locked else unlocked_cogs_vals
                    cogs_vals_list += invoice._get_cogs_lines_vals()
                # Lines from invoices outside of lock period can be created directly in them. Otherwise, create a correction entry
                moves.env['account.move.line'].create(unlocked_cogs_vals)
                correction_line_vals += locked_cogs_vals

            if not correction_line_vals:
                continue

            refs = list(set(moves.mapped('reference')))
            if len(refs) > 10:
                refs = refs[:10] + [self.env._("Others")]
            justification = self.env._("Valuation correction following a cost change on: %s", refs)
            correction_move = self.env['account.move'].sudo().with_context(clean_context(self.env.context)).with_company(company).create({
                'journal_id': company.account_stock_journal_id.id,
                'date': fields.Date.context_today(self),
                'ref': justification,
                'line_ids': [
                    Command.create(line_vals) for line_vals in correction_line_vals
                ],
            })
            correction_move._post()

    def _get_analytic_distribution(self):
        return {}

    def _get_moves_by_invoice(self):
        return {}

    def _get_price_unit(self, product=None, include_consigned=False, include_consumable=False):
        """ Returns the unit price to value this stock move.

        :param product: the finished product the moves relate to. Unused here; kit
            (phantom BoM) valuation relies on it (see ``mrp_account``).
        :param include_consigned: divide by the full moved quantity, consigned
            included. Consigned quantities carry no value, so the consigned share
            of the moves generates no cost (e.g. no COGS).
        :param include_consumable: value consumable products (which carry no valuation
            layer, hence a zero value) at their standard price instead of at zero.
        """
        if len(self.product_id) > 1:
            if not product:
                raise ValidationError(self.env._('Product should be passed as an argument in order to get the unit price for moves in a kit.'))
            return product.standard_price
        total_value = sum(self.mapped('value'))
        if include_consumable:
            # only consumables lack a stored value; storable moves keep the cost they were valued at
            # sudo: valuing a consumable reads its landed costs, restricted to inventory administrators
            total_value = sum(abs(m.value) if m.product_id.is_storable else m.sudo()._get_value() for m in self)
            total_qty = sum(m.uom_id._compute_quantity(m.quantity, m.product_id.uom_id) for m in self)
        elif include_consigned:
            total_qty = sum(m.uom_id._compute_quantity(m.quantity, m.product_id.uom_id) * (-1 if m.is_out else 1) for m in self)
        else:
            total_qty = sum(m._get_valued_qty(signed=True) for m in self)
        return total_value / total_qty if total_qty else 0

    def _set_value(self, recompute_date=None, skip_check=False):
        """Set the value of the move.

        :param recompute_date: if provided, valuation runs in correction mode. The given
            moves changed position in the valuation timeline (their date moved, or the
            quantity of one of their lines was edited), which shifts the on-hand context of
            every later move. The valuation of every impacted product is therefore replayed
            from ``recompute_date`` (the earliest impacted date among the moves) through
        :param skip_check: internal flag set while replaying, to only refresh in-move
            values without re-triggering the replay detection below (which would loop).
        :return: the outgoing moves whose value changed during a valuation replay.
        """
        changed_moves = self.env['stock.move']
        moves_already_sold_ids = set()
        avco_in_move_ids = set()
        for move in self:
            if not move.is_in or skip_check:
                continue
            if move.remaining_qty != move._get_valued_qty():
                moves_already_sold_ids.add(move.id)
            elif move.product_id.cost_method == 'average':
                avco_in_move_ids.add(move.id)

        avco_in_moves = self.browse(avco_in_move_ids)
        if avco_in_moves:
            # A single query for every avco in-move at once: in average costing any later
            # out-move is affected by an earlier in-move's value, regardless of whether it
            # was the one "consuming" it per the (FIFO-order) remaining_qty bookkeeping.
            out_moves = self.env['stock.move'].search_fetch(Domain([
                ('product_id', 'in', avco_in_moves.product_id.ids),
                ('company_id', 'in', avco_in_moves.company_id.ids),
                ('is_out', '=', True),
                ('date', '>', min(avco_in_moves.mapped('date'))),
            ]), ['product_id', 'date', 'move_line_ids'])
            out_moves.move_line_ids.fetch(['lot_id'])
            out_dates_by_product = defaultdict(list)
            out_dates_by_lot = defaultdict(list)
            for out_move in out_moves:
                out_dates_by_product[out_move.product_id.id].append(out_move.date)
                for lot in out_move.move_line_ids.lot_id:
                    out_dates_by_lot[lot.id].append(out_move.date)
            for move in avco_in_moves:
                if move.product_id.lot_valuated:
                    out_dates = [d for lot in move.move_line_ids.lot_id for d in out_dates_by_lot[lot.id]]
                else:
                    out_dates = out_dates_by_product[move.product_id.id]
                if any(d > move.date for d in out_dates):
                    moves_already_sold_ids.add(move.id)

        moves_already_sold = self.browse(moves_already_sold_ids)
        if not recompute_date and not skip_check and moves_already_sold:
            recompute_date = min(self.mapped('date'))
            for move in moves_already_sold:
                product = move.product_id.with_company(move.company_id)
                if product.cost_method != 'fifo':
                    continue
                oversold_stack = product._get_fifo_stack(at_date=move.date - timedelta(seconds=1), allow_negative=True)[0]
                oversold_moves = self.env['stock.move'].concat(oversold_stack).filtered(lambda m: m.is_out)
                if oversold_moves:
                    recompute_date = min(recompute_date, *oversold_moves.mapped('date'))
            self._set_value(recompute_date=recompute_date)
            return changed_moves

        if recompute_date and (moves_already_sold or any(m.is_out for m in self)):
            self.filtered(lambda m: m.is_in)._set_value(skip_check=True)
            return self.product_id._correct_inventory_valuation(recompute_date)

        self = self.sorted(key=lambda m: (m.date, m.id))  # noqa: PLW0642
        products_to_recompute = set()
        lots_to_recompute = set()
        fifo_qty_already_processed = defaultdict(float)
        edited_move_ids = OrderedSet()
        for move in self:
            move = move.with_company(move.company_id)
            if not move.is_out or move.product_id.cost_method != 'fifo':
                continue
            if move.product_id.lot_valuated:
                for move_line in move.move_line_ids.filtered('lot_id'):
                    fifo_qty_already_processed[move_line.lot_id] -= move_line.quantity_product_uom
            else:
                fifo_qty_already_processed[move.product_id] -= move._get_valued_qty()

<<<<<<< a84a2d9daaf3868925109f26e160dea1ded8e71d
        for move in self:
            move = move.with_company(move.company_id)
            old_value = move.value
            if move.is_in:
                products_to_recompute.add(move.product_id.id)
                if move.product_id.lot_valuated:
                    if any(not ml.lot_id for ml in move.move_line_ids):
                        raise UserError(self.env._(
                            "A lot/serial number is required for product '%s' as it has lot valuation enabled.",
                            move.product_id.display_name))
                    lots_to_recompute.update(move.move_line_ids.lot_id.ids)
                move.value = move.sudo()._get_value()
                if old_value != move.value:
                    edited_move_ids.add(move.id)
                continue
            # Outgoing moves
            if not move.is_out:
                continue
            if move.product_id.cost_method == 'fifo' or (move.product_id.cost_method == 'average' and move.product_id.lot_valuated):
                products_to_recompute.add(move.product_id.id)
            if move.product_id.lot_valuated and move.product_id.cost_method != 'standard':
                lots_to_recompute.update(move.move_line_ids.lot_id.ids)
            if move.product_id.cost_method == 'fifo':
                if not move.product_id.lot_valuated:
                    valued_qty = move._get_valued_qty()
                    move.value = - move.product_id._get_fifo_value(valued_qty, stack_size_extra_qty=-fifo_qty_already_processed[move.product_id])
                    fifo_qty_already_processed[move.product_id] += valued_qty
                else:
                    value = 0.0
                    for move_line in move.move_line_ids:
                        ml_qty = move_line.quantity_product_uom
                        if move_line.lot_id:
                            value += move.product_id._get_fifo_value(
                                ml_qty, lot=move_line.lot_id, stack_size_extra_qty=-fifo_qty_already_processed[move_line.lot_id])
                            fifo_qty_already_processed[move_line.lot_id] += ml_qty
                        else:
                            value += move.product_id.standard_price * ml_qty
                    move.value = - value
            else:
                if not move.product_id.lot_valuated:
                    move.value = - move.product_id.standard_price * move._get_valued_qty()
                else:
                    value = 0.0
                    for move_line in move.move_line_ids:
                        price = move_line.lot_id.standard_price if move_line.lot_id else move.product_id.standard_price
                        value += price * move_line.quantity_product_uom
                    move.value = - value
            if old_value != move.value:
                edited_move_ids.add(move.id)
||||||| bdf1f276a8c884af5a20ac72ba6b6e61b7b56b88
        for move in self:
            move = move.with_company(move.company_id)
            # Incoming moves
            if move.is_in:
                products_to_recompute.add(move.product_id.id)
                if move.product_id.lot_valuated:
                    if any(not ml.lot_id for ml in move.move_line_ids):
                        raise UserError(self.env._(
                            "A lot/serial number is required for product '%s' as it has lot valuation enabled.",
                            move.product_id.display_name))
                    lots_to_recompute.update(move.move_line_ids.lot_id.ids)
                move.value = move.sudo()._get_value()
                continue
            # Outgoing moves
            if not move._is_out():
                continue
            if correction_quantity:
                previous_qty = move._quantity_sml() - correction_quantity
                if previous_qty:
                    ratio = correction_quantity / previous_qty if previous_qty else 0
                    move.value += ratio * move.value
                    continue
            if move.product_id.lot_valuated:
                value = 0.0
                for move_line in move.move_line_ids:
                    if move_line.lot_id:
                        value += move_line.lot_id.standard_price * move_line.quantity_product_uom
                    else:
                        value += move.product_id.standard_price * move_line.quantity_product_uom
                move.value = value
                continue

            if move.product_id.cost_method == 'fifo':
                valued_qty = move._get_valued_qty()
                move.value = move.product_id.with_context(fifo_qty_already_processed=fifo_qty_processed[move.product_id])._run_fifo(valued_qty)
                fifo_qty_processed[move.product_id] += valued_qty
            else:
                move.value = move.product_id.standard_price * move._get_valued_qty()
=======
        for company, moves in self.grouped('company_id').items():
            extra_value_by_product = defaultdict(float)
            extra_qty_by_product = defaultdict(float)

            for move in moves:
                move = move.with_company(company.id)
                # Incoming moves
                if move.is_in:
                    products_to_recompute.add(move.product_id.id)
                    if move.product_id.lot_valuated:
                        if any(not ml.lot_id for ml in move.move_line_ids):
                            raise UserError(self.env._(
                                "A lot/serial number is required for product '%s' as it has lot valuation enabled.",
                                move.product_id.display_name))
                        lots_to_recompute.update(move.move_line_ids.lot_id.ids)
                    move.value = move.sudo()._get_value()
                    if self.env.context.get('std_price_incremental_recompute') and move.product_id.is_storable:
                        # fast path: add extra_value/extra_qty to standard price (only realtime)
                        extra_value_by_product[move.product_id] += move.value
                        extra_qty_by_product[move.product_id] += move._get_valued_qty()
                    continue
                # Outgoing moves
                if not move._is_out():
                    continue
                if correction_quantity:
                    previous_qty = move._quantity_sml() - correction_quantity
                    if previous_qty:
                        ratio = correction_quantity / previous_qty if previous_qty else 0
                        move.value += ratio * move.value
                        continue
                if move.product_id.lot_valuated:
                    value = 0.0
                    for move_line in move.move_line_ids:
                        if move_line.lot_id:
                            value += move_line.lot_id.standard_price * move_line.quantity_product_uom
                        else:
                            value += move.product_id.standard_price * move_line.quantity_product_uom
                    move.value = value
                    continue

                if move.product_id.cost_method == 'fifo':
                    valued_qty = move._get_valued_qty()
                    move.value = move.product_id.with_context(fifo_qty_already_processed=fifo_qty_processed[move.product_id])._run_fifo(valued_qty)
                    fifo_qty_processed[move.product_id] += valued_qty
                else:
                    move.value = move.product_id.standard_price * move._get_valued_qty()
>>>>>>> 928d78a4f8e96caf84dd8aaec0a1b887d6cc4e37

<<<<<<< a84a2d9daaf3868925109f26e160dea1ded8e71d
        # Recompute the standard price
        self.env['product.product'].browse(products_to_recompute)._update_standard_price()
        self.env['stock.lot'].browse(lots_to_recompute)._update_standard_price()
        self.env['stock.move'].browse(edited_move_ids)._update_accounting_entries()
        return changed_moves
||||||| bdf1f276a8c884af5a20ac72ba6b6e61b7b56b88
        # Recompute the standard price
        self.env['product.product'].browse(products_to_recompute)._update_standard_price()
        self.env['stock.lot'].browse(lots_to_recompute)._update_standard_price()
=======
            # Recompute the standard price
            self.env['product.product'].browse(products_to_recompute).with_company(company)._update_standard_price(
                extra_value=extra_value_by_product,
                extra_quantity=extra_qty_by_product,
            )
            self.env['stock.lot'].browse(lots_to_recompute).with_company(company)._update_standard_price()
>>>>>>> 928d78a4f8e96caf84dd8aaec0a1b887d6cc4e37

    def _get_value(self, forced_std_price=False, ignore_manual_update=False):
        return self._get_value_data(forced_std_price, ignore_manual_update)['value']

    def _get_value_data(
        self,
        forced_std_price=False,
        ignore_manual_update=False,
        add_extra_value=True,
    ):
        """Returns the value and the quantity valued on the move
        In priority order:
        - Take value from accounting documents (invoices, bills)
        - Take value from quotations + landed costs
        - Take value from product cost

        Forced standard price is useful when we have to get the value
        of a move in the past with the standard price at that time.
        """
        # TODO: Make multi
        self.ensure_one()
        # It probably needs a priority order:
        # 1. take from Invoice/Bills
        # 2. from SO/PO lines
        # 3. standard_price

        valued_qty = remaining_qty = self._get_valued_qty()
        value = 0
        descriptions = []

        if not ignore_manual_update:
            manual_data = self._get_manual_value(remaining_qty)
            # In case of manual update we will skip extra cost
            if manual_data['quantity']:
                add_extra_value = False
            value += manual_data['value']
            remaining_qty -= manual_data['quantity']
            if manual_data.get('description'):
                descriptions.append(manual_data['description'])

        # 1. take from Invoice/Bills
        if remaining_qty:
            account_data = self._get_value_from_account_move(remaining_qty)
            value += account_data['value']
            remaining_qty -= account_data['quantity']
            if account_data.get('description'):
                descriptions.append(account_data['description'])

        if remaining_qty:
            production_data = self._get_value_from_production(remaining_qty)
            value += production_data["value"]
            remaining_qty -= production_data["quantity"]
            if production_data.get("description"):
                descriptions.append(production_data["description"])

        # 2. from SO/PO lines
        if remaining_qty:
            quotation_data = self._get_value_from_quotation(remaining_qty)
            value += quotation_data['value']
            remaining_qty -= quotation_data['quantity']
            if quotation_data.get('description'):
                descriptions.append(quotation_data['description'])

        # 3. from returns
        if remaining_qty:
            return_data = self._get_value_from_returns(remaining_qty)
            value += return_data['value']
            remaining_qty -= return_data['quantity']
            if return_data.get('description'):
                descriptions.append(return_data['description'])

        # 4. from previous move in another company
        if remaining_qty:
            previous_moves_data = self._get_value_from_previous_company(remaining_qty)
            value += previous_moves_data['value']
            remaining_qty -= previous_moves_data['quantity']
            if previous_moves_data.get('description'):
                descriptions.append(previous_moves_data['description'])

        # 5. standard_price
        if remaining_qty:
            std_price_data = self._get_value_from_std_price(remaining_qty, forced_std_price)
            value += std_price_data['value']
            descriptions.append(std_price_data.get('description'))

        if add_extra_value:
            extra_data = self._get_value_from_extra(valued_qty)
            value += extra_data['value']
            if extra_data.get('description'):
                descriptions.append(extra_data['description'])

        return {
            'value': value,
            'quantity': valued_qty,
            'description': '\n'.join(descriptions),
        }

    def _get_valued_qty(self, lot=None, signed=False):
        """ When `signed` is True, the quantity is negative for out moves, so it
        stays consistent with `value` (also negative for out moves) and value/qty
        ratios stay positive without needing abs(). """
        self.ensure_one()
        if (self.state == 'done' and self.is_in) or (self.state != 'done' and self._is_in()):
            return sum(self._get_in_move_lines(lot).mapped('quantity_product_uom'))
        if (self.state == 'done' and self.is_out) or (self.state != 'done' and self._is_out()):
            qty = sum(self._get_out_move_lines(lot).mapped('quantity_product_uom'))
            return -qty if signed else qty
        if self.is_dropship:
            if lot:
                return sum(self.move_line_ids.filtered(lambda ml: ml.lot_id == lot).mapped('quantity_product_uom'))
            return self.uom_id._compute_quantity(self.quantity, self.product_id.uom_id)
        return 0

    def _get_manual_value(self, quantity):
        valuation_data = dict(VALUATION_DICT)
        domain = Domain([('move_id', '=', self.id)])
        manual_value = self.env['product.value'].sudo().search(domain, order="date desc, id desc", limit=1)
        if manual_value:
            valuation_data['value'] = manual_value.value
            valuation_data['quantity'] = quantity
            description = _("Adjusted on %(date)s by %(user)s",
                date=manual_value.date,
                user=manual_value.user_id.name,
            )
            if manual_value.description:
                description += "\n" + manual_value.description
            valuation_data['description'] = description
        return valuation_data

    def _get_value_from_account_move(self, quantity):
        return dict(VALUATION_DICT)

    def _get_value_from_production(self, quantity):
        return dict(VALUATION_DICT)

    def _get_value_from_quotation(self, quantity):
        return dict(VALUATION_DICT)

    def _get_value_from_returns(self, quantity):
        if self.origin_returned_move_id and self.origin_returned_move_id.is_out:
            origin_move = self.origin_returned_move_id
            origin_valued_qty = origin_move._get_valued_qty()
            return {
                'value': 0 if self.uom_id.is_zero(origin_valued_qty) else abs(origin_move.value * quantity / origin_valued_qty),
                'quantity': quantity,
                'description': _('Value based on original move %(reference)s', reference=origin_move.reference),
            }
        return dict(VALUATION_DICT)

    def _get_value_from_std_price(self, quantity, std_price=False):
        std_price = std_price if std_price else self.product_id.standard_price
        # If multiple lots keep standard_price from product
        if self.product_id.lot_valuated and len(self.lot_ids) == 1:
            std_price = self.lot_ids.standard_price
        elif not std_price and self.product_id.cost_method == 'fifo':
            valued_qty = self._get_valued_qty()
            if valued_qty:
                std_price = self.value / valued_qty
        return {
            'value': std_price * quantity,
            'quantity': quantity,
            'description': self.env._("%(quantity)s %(uom)s at product's cost",
                quantity=quantity,
                uom=self.product_id.uom_id.name,
            ),
        }

    def _get_value_from_previous_company(self, quantity):
        if not self.move_orig_ids or self.move_orig_ids.company_id == self.company_id or len(self.move_orig_ids) > 1:
            return dict(VALUATION_DICT)
        origin_moves = self.move_orig_ids
        origin_quantity = sum(origin_moves.mapped(lambda m: m.uom_id._compute_quantity(m.quantity, m.product_id.uom_id)))
        # Since move value is signed and previous move is from another operation, we must invert it.
        return {
            'value': -1 * sum(origin_moves.mapped('value')) * quantity / origin_quantity if origin_quantity else 0,
            'quantity': quantity,
            'description': self.env._('Value from previous move %(references)s', references=list(set(origin_moves.mapped('reference')))),
        }

    def _get_value_from_extra(self, quantity):
        return dict(VALUATION_DICT)

    def _get_move_directions(self):
        return defaultdict(set)

    def _get_in_move_lines(self, lot=None):
        """ Returns the `stock.move.line` records of `self` considered as incoming. It is done thanks
        to the `_should_be_valued` method of their source and destionation location as well as their
        owner.

        :returns: a subset of `self` containing the incoming records
        :rtype: recordset
        """
        res = OrderedSet()
        for move_line in self.move_line_ids:
            if lot and move_line.lot_id != lot:
                continue
            if not move_line.picked:
                continue
            if move_line._should_exclude_for_valuation():
                continue
            if not move_line.with_company(move_line.company_id).location_id._should_be_valued() and move_line.with_company(move_line.company_id).location_dest_id._should_be_valued():
                res.add(move_line.id)
        return self.env['stock.move.line'].browse(res)

    def _is_in(self):
        """Check if the move should be considered as entering the company so that the cost method
        will be able to apply the correct logic.

        :returns: True if the move is entering the company else False
        :rtype: bool
        """
        self.ensure_one()
        return self._get_in_move_lines() and not self._is_dropshipped_returned()

    def _get_out_move_lines(self, lot=None):
        """ Returns the `stock.move.line` records of `self` considered as outgoing. It is done thanks
        to the `_should_be_valued` method of their source and destionation location as well as their
        owner.

        :returns: a subset of `self` containing the outgoing records
        :rtype: recordset
        """
        res = self.env['stock.move.line']
        for move_line in self.move_line_ids:
            if lot and move_line.lot_id != lot:
                continue
            if not move_line.picked:
                continue
            if move_line._should_exclude_for_valuation():
                continue
            if move_line.with_company(move_line.company_id).location_id._should_be_valued() and not move_line.with_company(move_line.company_id).location_dest_id._should_be_valued():
                res |= move_line
        return res

    def _is_out(self):
        """Check if the move should be considered as leaving the company so that the cost method
        will be able to apply the correct logic.

        :returns: True if the move is leaving the company else False
        :rtype: bool
        """
        self.ensure_one()
        return self._get_out_move_lines() and not self._is_dropshipped()

    def _is_dropshipped(self):
        """Check if the move should be considered as a dropshipping move so that the cost method
        will be able to apply the correct logic.

        :returns: True if the move is a dropshipping one else False
        :rtype: bool
        """
        self.ensure_one()
        return (self.location_id.usage == 'supplier' or (self.location_id.usage == 'transit' and not self.location_id.company_id)) \
           and (self.location_dest_id.usage == 'customer' or (self.location_dest_id.usage == 'transit' and not self.location_dest_id.company_id))

    def _is_dropshipped_returned(self):
        """Check if the move should be considered as a returned dropshipping move so that the cost
        method will be able to apply the correct logic.

        :returns: True if the move is a returned dropshipping one else False
        :rtype: bool
        """
        self.ensure_one()
        return (self.location_id.usage == 'customer' or (self.location_id.usage == 'transit' and not self.location_id.company_id)) \
           and (self.location_dest_id.usage == 'supplier' or (self.location_dest_id.usage == 'transit' and not self.location_dest_id.company_id))

    def _is_incoming(self):
        return super()._is_incoming() and not self._is_dropshipped()

    def _is_outgoing(self):
        return super()._is_outgoing() and not self._is_dropshipped_returned()

    def _prepare_analytic_lines(self):
        self.ensure_one()
        if not self._get_analytic_distribution() and not self.analytic_account_line_ids:
            return False

        if self.state in ['cancel', 'draft']:
            return False
        amount, unit_amount = 0, 0

        if self.state != 'done':
            if self.picked:
                unit_amount = self.uom_id._compute_quantity(
                    self.quantity, self.product_id.uom_id)
                # Falsy in FIFO but since it's an estimation we don't require exact correct cost. Otherwise
                # we would have to recompute all the analytic estimation at each out.
                amount = unit_amount * self.product_id.standard_price
                if self._is_out():
                    amount = -amount
            else:
                return False
        else:
            amount = self.value
            unit_amount = self._get_valued_qty()

        if self.analytic_account_line_ids and amount == 0 and unit_amount == 0:
            self.analytic_account_line_ids.unlink()
            return False

        return self.env['account.analytic.account']._perform_analytic_distribution(
            self._get_analytic_distribution(), amount, unit_amount, self.analytic_account_line_ids, self)

    def _prepare_analytic_line_values(self, account_field_values, amount, unit_amount):
        self.ensure_one()
        return {
            'name': self.reference,
            'amount': amount,
            **account_field_values,
            'unit_amount': unit_amount,
            'product_id': self.product_id.id,
            'product_uom_id': self.product_id.uom_id.id,
            'company_id': self.company_id.id,
            'ref': self._description,
            'category': 'other',
        }

    def _should_create_account_move(self):
        """Determines if an account move should be created for this move.
        :return: True if an account move should be created, False otherwise.
        """
        self.ensure_one()
        return self.product_id.is_storable and self.is_valued\
        and (self.location_dest_id.valuation_account_id or self.location_id.valuation_account_id)\
        and not self.uom_id.is_zero(self.quantity)\
        and self.product_id.valuation == 'real_time'

    def _should_exclude_for_valuation(self):
        """Determines if this move should be excluded from valuation based on its partner.
        :return: True if the move's restrict_partner_id is different from the company's partner (indicating
                it should be excluded from valuation), False otherwise.
        """
        self.ensure_one()
        return self.restrict_partner_id and self.restrict_partner_id != self.company_id.partner_id

    def _is_returned(self, valued_type):
        self.ensure_one()
        if valued_type == 'in':
            return self.location_id and self.location_id.usage == 'customer'   # goods returned from customer
        if valued_type == 'out':
            return self.location_dest_id and self.location_dest_id.usage == 'supplier'
        return bool(self.picking_id.return_picking_id)

    def _clear_journal_entries(self):
        account_moves = self.account_move_id
        account_moves.sudo().button_draft()
        account_moves.sudo().unlink()

    def _reset_valuation(self, date):
        self.value = 0
        self.product_id._correct_inventory_valuation(date)
        self.product_id._update_standard_price()

    def _action_reset_to_progress(self):
        date = min(self.mapped('date'))
        self._clear_journal_entries()
        super()._action_reset_to_progress()
        self._reset_valuation(date)

    def _action_reset_to_draft(self):
        date = min(self.mapped('date'))
        self._clear_journal_entries()
        super()._action_reset_to_draft()
        self._reset_valuation(date)

    def _get_origin_company_domains(self, operator, value):
        """ Overriden in `sale_stock` & `purchase_stock`
        """
        return []

    def _get_price_unit_delivery(self, product=None):
        """ Computes the unit price for a set of moves, using a weighted average between
        dropshipped and non dropshipped moves.
        """
        dropship_moves = self.filtered(lambda m: m._is_dropshipped() or m._is_dropshipped_returned())
        # interco transit to interco transit is both a dropship and a dropship return
        delivered_dropship_moves = dropship_moves.filtered(lambda m: not m._is_dropshipped_returned() or (m._is_dropshipped() and not m._is_return()))
        dropship_quantity = sum(m._get_valued_qty() for m in delivered_dropship_moves)
        dropship_value = dropship_quantity * delivered_dropship_moves._get_price_unit_dropshipped()
        # only the returns deducted from the delivered quantity
        returned_dropship_moves = (dropship_moves - delivered_dropship_moves).filtered(lambda m: m.to_refund)
        returned_dropship_quantity = sum(m._get_valued_qty() for m in returned_dropship_moves)
        dropship_value -= returned_dropship_quantity * returned_dropship_moves._get_price_unit_dropshipped()
        dropship_quantity -= returned_dropship_quantity
        regular_moves = (self - dropship_moves).filtered(lambda m: m.is_out)
        regular_quantity = sum(m._get_valued_qty() for m in regular_moves)
        regular_value = regular_quantity * regular_moves._get_price_unit(product=product)
        # only the returns deducted from the delivered quantity
        returned_moves = (self - dropship_moves).filtered(lambda m: m.is_in and m.origin_returned_move_id and m.to_refund)
        returned_quantity = sum(m._get_valued_qty() for m in returned_moves)
        regular_value -= returned_quantity * returned_moves._get_price_unit(product=product)
        regular_quantity -= returned_quantity
        total_quantity = dropship_quantity + regular_quantity
        if not total_quantity:
            return self._get_price_unit(product=product)
        return (dropship_value + regular_value) / total_quantity

    def _get_price_unit_dropshipped(self):
        """ Returns the unit price to value the dropshipped moves."""
        total_value = sum(m._get_value() for m in self)
        total_qty = sum(m._get_valued_qty() for m in self)
        return total_value / total_qty if total_qty else 0

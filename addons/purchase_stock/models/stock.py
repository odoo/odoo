# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from dateutil import relativedelta

from odoo import api, Command, fields, models, _
from odoo.fields import Domain


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    purchase_id = fields.Many2one(
        'purchase.order', related='move_ids.purchase_line_id.order_id',
        string="Purchase Orders", readonly=True)

    days_to_arrive = fields.Datetime(compute='_compute_effective_date', search="_search_days_to_arrive", copy=False)
    delay_pass = fields.Datetime(compute='_compute_date_order', search="_search_delay_pass", copy=False)

    @api.depends('state', 'location_dest_id.usage', 'date_done')
    def _compute_effective_date(self):
        for picking in self:
            if picking.state == 'done' and picking.location_dest_id.usage != 'supplier' and picking.date_done:
                picking.days_to_arrive = picking.date_done
            else:
                picking.days_to_arrive = False

    def _compute_date_order(self):
        for picking in self:
            picking.delay_pass = picking.purchase_id.date_order if picking.purchase_id else fields.Datetime.now()

    @api.model
    def _search_days_to_arrive(self, operator, value):
        return [('date_done', operator, value)]

    @api.model
    def _search_delay_pass(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        return [('purchase_id.date_order', operator, value)]

    def _get_related_account_moves(self):
        return self.move_ids.purchase_line_id.invoice_lines.move_id or super()._get_related_account_moves()

    def _create_return(self):
        picking = super()._create_return()
        if len(picking.move_ids.partner_id) == 1 and picking.partner_id != picking.move_ids.partner_id:
            picking.partner_id = picking.move_ids.partner_id
        return picking

    def _prepare_return_move_default_values(self, move_id):
        vals = super()._prepare_return_move_default_values(move_id)
        if self.location_id.usage == "supplier":
            vals['purchase_line_id'], vals['partner_id'] = move_id._get_purchase_line_and_partner_from_chain()
        return vals

    def _action_done(self):
        self.purchase_id.sudo().action_acknowledge()
        return super()._action_done()

    def action_view_purchase_order(self):
        self.ensure_one()
        if self.purchase_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'purchase.order',
                'res_id': self.purchase_id.id,
                'view_mode': 'form',
            }
        return False

    def _log_less_quantities_than_expected(self, moves):
        moves_information = [(k, v) for k, v in moves.items()]
        purchase_order = self.move_ids.purchase_line_id.order_id
        if purchase_order:
            purchase_order.sudo().activity_schedule(
                'mail.mail_activity_data_warning',
                summary=_('Missing products in receipt'),
                note=self.env['ir.qweb']._render('purchase_stock.exception_on_picking', {
                    'origin_picking': self,
                    'moves_information': moves_information,
                }),
                user_id=purchase_order.user_id.id,
            )
        return super()._log_less_quantities_than_expected(moves)


class StockWarehouse(models.Model):
    _inherit = 'stock.warehouse'

    buy_to_resupply = fields.Boolean(
        'Buy to Resupply', compute='_compute_buy_to_resupply',
        inverse="_inverse_buy_to_resupply", default=True,
        help="When products are bought, they can be delivered to this warehouse")
    buy_pull_id = fields.Many2one('stock.rule', 'Buy rule', copy=False)

    def _compute_buy_to_resupply(self):
        for warehouse in self:
            buy_route = warehouse.buy_pull_id.route_id
            warehouse.buy_to_resupply = warehouse.id in buy_route.warehouse_ids.ids or (buy_route.warehouse_selectable and not buy_route.warehouse_ids)

    def _inverse_buy_to_resupply(self):
        for warehouse in self:
            buy_route = warehouse.buy_pull_id.route_id
            if not buy_route:
                buy_route = self.env['stock.rule'].search([
                    ('action', '=', 'buy'), ('warehouse_id', '=', warehouse.id)]).route_id
            buy_route = buy_route.sudo()
            if warehouse.buy_to_resupply:
                buy_route.warehouse_ids = [Command.link(warehouse.id)]
            else:
                buy_route.warehouse_ids = [Command.unlink(warehouse.id)]

    def _create_or_update_route(self):
        purchase_route = self._find_or_create_global_route('purchase_stock.route_warehouse0_buy', _('Buy'))
        for warehouse in self:
            if warehouse.buy_to_resupply:
                purchase_route.sudo().warehouse_ids = [Command.link(warehouse.id)]
        return super()._create_or_update_route()

    def _generate_global_route_rules_values(self):
        rules = super()._generate_global_route_rules_values()
        location_id = self.lot_stock_id
        rules.update({
            'buy_pull_id': {
                'depends': ['reception_steps', 'buy_to_resupply'],
                'create_values': {
                    'action': 'buy',
                    'picking_type_id': self.in_type_id.id,
                    'company_id': self.company_id.id,
                    'route_id': self._find_or_create_global_route('purchase_stock.route_warehouse0_buy', _('Buy')).id,
                    'propagate_cancel': self.reception_steps != 'one_step',
                },
                'update_values': {
                    'active': self.buy_to_resupply,
                    'name': self._format_rulename(location_id, False, 'Buy'),
                    'location_dest_id': location_id.id,
                    'propagate_cancel': self.reception_steps != 'one_step',
                }
            }
        })
        return rules

    def _get_all_routes(self):
        routes = super(StockWarehouse, self)._get_all_routes()
        routes |= self.filtered(lambda self: self.buy_to_resupply and self.buy_pull_id and self.buy_pull_id.route_id).mapped('buy_pull_id').mapped('route_id')
        return routes

    def get_rules_dict(self):
        result = super(StockWarehouse, self).get_rules_dict()
        for warehouse in self:
            result[warehouse.id].update(warehouse._get_receive_rules_dict())
        return result

    def _get_routes_values(self):
        routes = super(StockWarehouse, self)._get_routes_values()
        routes.update(self._get_receive_routes_values('buy_to_resupply'))
        return routes

    def _update_name_and_code(self, name=False, code=False):
        res = super(StockWarehouse, self)._update_name_and_code(name, code)
        warehouse = self[0]
        #change the buy stock rule name
        if warehouse.buy_pull_id and name:
            warehouse.buy_pull_id.write({'name': warehouse.buy_pull_id.name.replace(warehouse.name, name, 1)})
        return res


class StockWarehouseOrderpoint(models.Model):
    _inherit = "stock.warehouse.orderpoint"

    show_partner = fields.Boolean(compute='_compute_show_partner')
    effective_supplier_id = fields.Many2one('product.supplierinfo', compute='_compute_effective_supplier_id',
        search='_search_effective_supplier_id')
    effective_vendor_id = fields.Many2one(string="Effective Vendor", related='effective_supplier_id.partner_id',
        help="Either the vendor set directly or the one computed to be used by this replenishment")
    partner_id = fields.Many2one('res.partner', string="Vendor", ui_domain="[('id', 'in', allowed_partner_ids)]",
        inverse='_inverse_partner_id', check_company=True)
    allowed_partner_ids = fields.Many2many('res.partner', compute='_compute_allowed_partner_ids',
        search='_search_allowed_partner_ids')
    partner_id_placeholder = fields.Char(string="Effective Vendor Name", related='effective_vendor_id.name')

    def _inverse_route_id(self):
        for orderpoint in self:
            if not orderpoint.route_id and orderpoint.partner_id:
                orderpoint.partner_id = False
        super()._inverse_route_id()

    @api.depends('partner_id')
    def _compute_deadline_date(self):
        """ Extend to add more depends values """
        super()._compute_deadline_date()

    @api.depends('product_id.purchase_order_line_ids.product_qty', 'product_id.purchase_order_line_ids.state', 'partner_id', 'product_id.seller_ids', 'product_id.seller_ids.uom_id')
    def _compute_qty_to_order_computed(self):
        """ Extend to add more depends values
        TODO: Probably performance costly due to x2many in depends
        """
        return super()._compute_qty_to_order_computed()

    @api.depends('partner_id')
    def _compute_lead_days(self):
        return super()._compute_lead_days()

    @api.depends('partner_id')
    def _compute_qty(self):
        return super()._compute_qty()

    def _compute_days_to_order(self):
        res = super()._compute_days_to_order()
        # Avoid computing rule_ids if no stock.rules with the buy action
        if not self.env['stock.rule'].search([('action', '=', 'buy')]):
            return res
        # Compute rule_ids only for orderpoint whose compnay_id.days_to_purchase != orderpoint.days_to_order
        orderpoints_to_compute = self.filtered(lambda orderpoint: orderpoint.days_to_order != orderpoint.company_id.days_to_purchase)
        for orderpoint in orderpoints_to_compute:
            if 'buy' in orderpoint.rule_ids.mapped('action'):
                orderpoint.days_to_order = orderpoint.company_id.days_to_purchase
        return res

    @api.depends('effective_route_id')
    def _compute_show_partner(self):
        buy_route = []
        for res in self.env['stock.rule'].search_fetch([('action', '=', 'buy')], ['route_id']):
            buy_route.append(res.route_id.id)
        for orderpoint in self:
            orderpoint.show_partner = orderpoint.effective_route_id.id in buy_route

    def _inverse_partner_id(self):
        for orderpoint in self:
            if not orderpoint.route_id and orderpoint.partner_id:
                orderpoint.route_id = orderpoint._get_default_route(force_action="buy")

    @api.depends('effective_route_id', 'partner_id', 'replenishment_uom_id', 'rule_ids', 'product_id.seller_ids', 'product_id.seller_ids.delay')
    def _compute_effective_supplier_id(self):
        for orderpoint in self:
            orderpoint.effective_supplier_id = orderpoint._get_default_supplier().get('supplierinfo')

    @api.depends('product_id', 'product_id.seller_ids', 'product_id.seller_ids.partner_id')
    def _compute_allowed_partner_ids(self):
        for orderpoint in self:
            sellers = orderpoint.product_id.seller_ids.filtered_domain(
                self.env['product.supplierinfo']._check_company_domain(orderpoint.company_id),
            )
            orderpoint.allowed_partner_ids = sellers.partner_id

    def _search_effective_supplier_id(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        if tuple(value) == (False,):
            orderpoints = self.search([('partner_id', '=', False)]).filtered(
                lambda orderpoint: not orderpoint.effective_supplier_id,
            )
        else:
            suppliers = self.env['product.supplierinfo'].search([('id', 'in', value)])
            orderpoints = self.search([
                '|', ('partner_id', '=', False), ('partner_id', 'in', suppliers.partner_id.ids),
            ]).filtered(lambda orderpoint: orderpoint.effective_supplier_id in suppliers)
        return [('id', 'in', orderpoints.ids)]

    def _search_allowed_partner_ids(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        if tuple(value) == (False,):
            orderpoints = self.search([('partner_id', '=', False)]).filtered(
                lambda orderpoint: not orderpoint.allowed_partner_ids,
            )
        else:
            partners = self.env['res.partner'].search([('id', 'in', value)])
            orderpoints = self.search([]).filtered(lambda orderpoint: orderpoint.allowed_partner_ids & partners)
        return [('id', 'in', orderpoints.ids)]

    def _get_po_history_product_ids(self, partners):
        return set(self.env['purchase.order.line'].sudo().search([
            ('order_id.partner_id', 'child_of', partners.ids),
            ('order_id.state', '=', 'purchase'),
            ('order_id.date_approve', '!=', False),
            ('order_id.company_id', 'in', self.env.companies.ids),
        ]).product_id.ids)

    def _compute_show_supply_warning(self):
        for orderpoint in self:
            if 'buy' in orderpoint.rule_ids.mapped('action') and not orderpoint.show_supply_warning:
                orderpoint.show_supply_warning = not orderpoint.allowed_partner_ids \
                    and not orderpoint.product_id._has_confirmed_purchase(orderpoint.company_id)
                continue
            super(StockWarehouseOrderpoint, orderpoint)._compute_show_supply_warning()

    def action_view_purchase(self):
        """ This function returns an action that display existing
        purchase orders of given orderpoint.
        """
        result = self.env['ir.actions.act_window']._for_xml_id('purchase.purchase_rfq')

        # Remvove the context since the action basically display RFQ and not PO.
        result['context'] = {}
        order_line_ids = self.env['purchase.order.line'].search([('orderpoint_id', '=', self.id)])
        purchase_ids = order_line_ids.mapped('order_id')

        result['domain'] = "[('id','in',%s)]" % (purchase_ids.ids)

        return result

    def action_product_forecast_report(self):
        self.ensure_one()
        action = super().action_product_forecast_report()
        if supplier := self.supplier_id:
            action['context']['forecast_supplier_id'] = supplier.id
        return action

    def _get_default_route(self, force_action=False):
        self.ensure_one()
        if not force_action or force_action == 'buy':
            if self.product_id.seller_ids or self.product_id._has_confirmed_purchase(self.company_id):
                route_id = self.rule_ids.filtered(lambda r: r.action == 'buy').route_id
                if route_id:
                    return route_id[0]
            if force_action:
                return self.env['stock.route']
        return super()._get_default_route(force_action=force_action)

    def _get_default_supplier(self):
        self.ensure_one()
        if not self.show_partner or not self.product_id:
            return {}
        qty_to_order = self.qty_to_order
        product_uom = self.uom_id
        replenishment_uom = self.replenishment_uom_id
        if replenishment_uom and replenishment_uom != product_uom:
            qty_to_order = product_uom._compute_quantity(qty_to_order, replenishment_uom)
            product_uom = replenishment_uom
        return self.env['stock.rule']._pick_supplier(
            self.company_id, self.product_id, self.partner_id, qty=qty_to_order, uom=product_uom,
            params={'force_uom': True} if replenishment_uom else False,
        )

    def _get_lead_days_values(self):
        values = super()._get_lead_days_values()
        seller_info = self.env['stock.rule']._pick_supplier(
            self.company_id, self.product_id, partner=self.partner_id, uom=self.replenishment_uom_id,
            params={'force_uom': True} if self.replenishment_uom_id else False,
        )
        values['supplierinfo'] = seller_info.get('supplierinfo', self.env['product.supplierinfo'])
        return values

    def _get_replenishment_order_notification(self, written_after=None):
        self.ensure_one()
        domain = Domain('orderpoint_id', 'in', self.ids)
        if written_after:
            domain &= Domain('write_date', '>=', written_after)
        order = self.env['purchase.order.line'].search(domain, limit=1).order_id
        if order:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('The following replenishment order has been generated'),
                    'message': '%s',
                    'links': [{
                        'label': order.display_name,
                        'url': f'/odoo/action-purchase.action_rfq_form/{order.id}',
                    }],
                    'sticky': False,
                    'next': {'type': 'ir.actions.act_window_close'},
                }
            }
        return super()._get_replenishment_order_notification(written_after=written_after)

    def _prepare_procurement_values(self, date=False):
        values = super()._prepare_procurement_values(date=date)
        values['supplierinfo_id'] = self.effective_supplier_id
        return values

    def _get_replenishment_multiple_alternative(self, qty_to_order):
        self.ensure_one()
        routes = self.effective_route_id or self.product_id.route_ids
        if not (self.product_id and any(r.action == 'buy' for r in routes.rule_ids)):
            return super()._get_replenishment_multiple_alternative(qty_to_order)
        planned_date = self._get_orderpoint_procurement_date()
        global_horizon_days = self.company_id.get_horizon_days()
        if global_horizon_days:
            planned_date -= relativedelta.relativedelta(days=int(global_horizon_days))
        date_deadline = planned_date or fields.Date.today()
        dates_info = self.product_id._get_dates_info(date_deadline, self.location_id, route_ids=self.route_id)
        seller_info = self.product_id.with_company(self.company_id)._select_seller(
            partner_id=self.partner_id,
            quantity=qty_to_order,
            date=max(dates_info['date_order'].date(), fields.Date.today()),
            uom_id=self.uom_id
        )
        return seller_info.get('uom_id')

    def _quantity_in_progress(self):
        res = super()._quantity_in_progress()
        qty_by_product_location, dummy = self.product_id._get_quantity_in_progress(self.location_id.ids)
        for orderpoint in self:
            product_qty = qty_by_product_location.get((orderpoint.product_id.id, orderpoint.location_id.id), 0.0)
            product_uom_qty = orderpoint.product_id.uom_id._compute_quantity(product_qty, orderpoint.uom_id, round=False)
            res[orderpoint.id] += product_uom_qty
        return res

    def _order_field_to_sql(self, table, field_expr, direction, nulls):
        # Override the order by logic for 'supplier_id' to sort by vendor name
        if field_expr == 'supplier_id':
            # get partner_id from supplierinfo
            supplier_table = table._join('supplier_id')
            # sort by vendor name using 'partner_id'
            return self.env['product.supplierinfo']._order_field_to_sql(
                supplier_table, 'partner_id', direction, nulls,
            )
        return super()._order_field_to_sql(table, field_expr, direction, nulls)


class StockLot(models.Model):
    _inherit = 'stock.lot'

    purchase_order_ids = fields.Many2many('purchase.order', string="Purchase Orders", compute='_compute_purchase_order_ids', readonly=True, store=False)
    purchase_order_count = fields.Integer('Purchase order count', compute='_compute_purchase_order_ids')

    @api.depends('name')
    def _compute_purchase_order_ids(self):
        purchase_orders = defaultdict(lambda: self.env['purchase.order'])
        for move_line in self.env['stock.move.line'].search([('lot_id', 'in', self.ids), ('state', '=', 'done')]):
            move = move_line.move_id
            if move.picking_id.location_id.usage in ('supplier', 'transit') and move.purchase_line_id.order_id:
                purchase_orders[move_line.lot_id.id] |= move.purchase_line_id.order_id
        for lot in self:
            lot.purchase_order_ids = purchase_orders[lot.id]
            lot.purchase_order_count = len(lot.purchase_order_ids)

    def action_view_po(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("purchase.purchase_form_action")
        action['domain'] = [('id', 'in', self.mapped('purchase_order_ids.id'))]
        action['context'] = dict(self.env.context, create=False)
        return action

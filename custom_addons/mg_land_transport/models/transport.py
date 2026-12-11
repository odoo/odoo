from math import isfinite
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.float_utils import float_compare


class FleetVehicle(models.Model):
    _inherit = 'fleet.vehicle'

    mg_internal_number = fields.Char(copy=False, index=True)
    mg_is_trailer = fields.Boolean(string='Trailer')
    mg_max_weight_kg = fields.Float(string='Maximum payload (kg)')
    mg_max_volume_m3 = fields.Float(string='Maximum cargo volume (m³)')
    mg_axle_count = fields.Integer(string='Axles')
    mg_readiness = fields.Selection([
        ('unverified', 'Unverified'), ('ready', 'Ready'),
        ('maintenance', 'Under maintenance'), ('blocked', 'Blocked'),
    ], default='unverified', required=True, tracking=True)
    mg_permit_expiry = fields.Date(string='Operating permit expiry')
    mg_analytic_account_id = fields.Many2one('account.analytic.account', check_company=True)
    mg_dispatch_revision = fields.Integer(default=0, readonly=True, copy=False)

    _mg_number_unique = models.Constraint(
        'UNIQUE(company_id, mg_internal_number)', 'Vehicle internal numbers must be unique per company.')

    @api.constrains('mg_max_weight_kg', 'mg_max_volume_m3', 'mg_axle_count')
    def _check_mg_capacity(self):
        for vehicle in self:
            values = [vehicle.mg_max_weight_kg, vehicle.mg_max_volume_m3, vehicle.mg_axle_count]
            if not all(isfinite(value) for value in values) or min(values) < 0:
                raise ValidationError(_('Vehicle capacities and axles cannot be negative.'))

    def write(self, vals):
        transferred = self.filtered(lambda asset: 'company_id' in vals and asset.company_id.id != vals['company_id'])
        if transferred and self.env['mg.transport.trip'].search_count([
            '|', ('vehicle_id', 'in', transferred.ids), ('trailer_id', 'in', transferred.ids),
        ]):
            raise UserError(_('A vehicle with transport history cannot be transferred to another company. Archive it and create the successor asset.'))
        guarded = {'company_id', 'mg_max_weight_kg', 'mg_max_volume_m3', 'mg_is_trailer'}
        if guarded.intersection(vals) and self.env['mg.transport.trip'].search_count([
            '|', ('vehicle_id', 'in', self.ids), ('trailer_id', 'in', self.ids),
            ('state', 'in', ['assigned', 'in_progress']),
        ]):
            raise UserError(_('Release active dispatches before changing vehicle capacity or company.'))
        return super().write(vals)


class DriverLicenseCategory(models.Model):
    _name = 'mg.driver.license.category'
    _description = 'Driving License Category'
    _inherit = 'mg.company.mixin'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    country_id = fields.Many2one('res.country')
    _code_unique = models.Constraint('UNIQUE(company_id, code)', 'License category code must be unique.')


class TransportDriver(models.Model):
    _name = 'mg.transport.driver'
    _description = 'Transport Driver Profile'
    _inherit = ['mg.company.mixin', 'mail.thread']
    _check_company_auto = True
    _rec_name = 'partner_id'

    partner_id = fields.Many2one('res.partner', required=True, ondelete='restrict', check_company=True)
    employee_id = fields.Many2one('hr.employee', check_company=True, groups='hr.group_hr_user')
    active = fields.Boolean(default=True)
    available = fields.Boolean(default=False, tracking=True)
    license_number = fields.Char(required=True, groups='mg_land_transport.group_transport_user')
    license_expiry = fields.Date(required=True, tracking=True)
    license_category_ids = fields.Many2many('mg.driver.license.category', check_company=True)
    dispatch_revision = fields.Integer(default=0, readonly=True, copy=False)
    _driver_unique = models.Constraint('UNIQUE(company_id, partner_id)', 'A driver profile already exists for this company.')

    def write(self, vals):
        transferred = self.filtered(lambda driver: 'company_id' in vals and driver.company_id.id != vals['company_id'])
        if transferred and self.env['mg.transport.trip'].search_count([('driver_id', 'in', transferred.ids)]):
            raise UserError(_('A driver profile with transport history must retain its company. Create a profile for the new company.'))
        if {'company_id', 'partner_id', 'license_category_ids', 'license_expiry'}.intersection(vals):
            if self.env['mg.transport.trip'].search_count([
                ('driver_id', 'in', self.ids), ('state', 'in', ['assigned', 'in_progress']),
            ]):
                raise UserError(_('Release active dispatches before changing driver qualifications.'))
        return super().write(vals)


class TransportRoute(models.Model):
    _name = 'mg.transport.route'
    _description = 'Transport Route'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True

    name = fields.Char(required=True, translate=True)
    origin_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    destination_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    distance_km = fields.Float()
    required_license_category_id = fields.Many2one('mg.driver.license.category', check_company=True)
    active = fields.Boolean(default=True)

    @api.constrains('distance_km', 'origin_id', 'destination_id')
    def _check_route(self):
        for route in self:
            if not isfinite(route.distance_km) or route.distance_km < 0 or route.origin_id == route.destination_id:
                raise ValidationError(_('A route needs distinct endpoints and a nonnegative distance.'))


class TransportOrder(models.Model):
    _name = 'mg.transport.order'
    _description = 'Transport Order'
    _inherit = 'mg.approval.mixin'
    _check_company_auto = True

    shipment_id = fields.Many2one('mg.shipment', check_company=True, ondelete='restrict', tracking=True)
    route_id = fields.Many2one('mg.transport.route', required=True, check_company=True, ondelete='restrict')
    service_type = fields.Selection([
        ('ftl', 'Full Truck Load'), ('ltl', 'Less Than Truck Load'),
        ('first_mile', 'First Mile'), ('last_mile', 'Last Mile'),
    ], default='ftl', required=True)
    line_ids = fields.One2many('mg.transport.order.line', 'order_id', copy=True)
    invoice_id = fields.Many2one('account.move', check_company=True, ondelete='restrict', copy=False)
    dispatch_revision = fields.Integer(default=0, readonly=True, copy=False)

    @api.constrains('shipment_id', 'partner_id')
    def _check_shipment_customer(self):
        for order in self:
            if order.shipment_id and order.shipment_id.partner_id != order.partner_id:
                raise ValidationError(_('The transport customer must match the unified shipment customer.'))

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'shipment_id', 'route_id', 'service_type', 'line_ids'}

    def action_submit(self):
        for order in self:
            if not order.partner_id or not order.line_ids:
                raise UserError(_('A transport order needs a customer and cargo lines.'))
        return super().action_submit()

    def _has_active_dispatches(self):
        return bool(self.env['mg.transport.load'].search_count([
            ('order_line_id.order_id', 'in', self.ids),
            ('trip_id.state', 'in', ['assigned', 'in_progress', 'delivered', 'closed']),
        ]))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('invoice_id') and not self.env.user.has_group('mg_land_transport.group_transport_manager'):
                raise AccessError(_('Only transport managers may link customer invoices.'))
            vals.setdefault('invoice_id', False)
        return super().create(vals_list)

    def write(self, vals):
        if 'invoice_id' in vals:
            if not self.env.user.has_group('mg_land_transport.group_transport_manager'):
                raise AccessError(_('Only transport managers may link customer invoices.'))
            if self.env['mg.transport.load'].search_count([
                ('order_line_id.order_id', 'in', self.ids), ('trip_id.state', '=', 'closed'),
            ]):
                raise UserError(_('An invoice linked to a financially closed trip cannot be replaced.'))
        if set(vals) & self._approval_material_fields():
            self.lock_for_update()
        if set(vals) & self._approval_material_fields() and self._has_active_dispatches():
            raise UserError(_('Release active dispatches before changing approved order terms.'))
        return super().write(vals)

    def action_cancel(self):
        self.lock_for_update()
        if self._has_active_dispatches():
            raise UserError(_('An order with active dispatches cannot be cancelled.'))
        return super().action_cancel()

    def unlink(self):
        if self.filtered(lambda order: order.state != 'draft'):
            raise UserError(_('Only unused draft transport orders may be deleted.'))
        return super().unlink()


class TransportOrderLine(models.Model):
    _name = 'mg.transport.order.line'
    _description = 'Transport Cargo Line'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True

    order_id = fields.Many2one('mg.transport.order', required=True, ondelete='cascade', check_company=True)
    company_id = fields.Many2one(related='order_id.company_id', store=True, readonly=True)
    name = fields.Char(required=True)
    product_id = fields.Many2one('product.product', check_company=True, ondelete='restrict')
    quantity = fields.Float(default=1, required=True, digits='Product Unit of Measure')
    uom_id = fields.Many2one('uom.uom', required=True, ondelete='restrict')
    unit_weight_kg = fields.Float(required=True)
    unit_volume_m3 = fields.Float()
    load_ids = fields.One2many('mg.transport.load', 'order_line_id')
    allocation_revision = fields.Integer(default=0, readonly=True, copy=False)

    def _touch_allocation(self):
        self.lock_for_update()
        for line in self:
            super(TransportOrderLine, line).write({'allocation_revision': line.allocation_revision + 1})

    @api.constrains('company_id', 'order_id')
    def _check_parent_company(self):
        for record in self:
            if record.company_id != record.order_id.company_id:
                raise ValidationError(_('Child records must retain the parent company.'))

    @api.constrains('quantity', 'unit_weight_kg', 'unit_volume_m3')
    def _check_quantity(self):
        for line in self:
            values = [line.quantity, line.unit_weight_kg, line.unit_volume_m3]
            if not all(isfinite(value) for value in values) or line.quantity <= 0 or line.unit_weight_kg < 0 or line.unit_volume_m3 < 0:
                raise ValidationError(_('Cargo quantity must be positive; dimensions cannot be negative.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault('order_id', self.default_get(['order_id']).get('order_id'))
        orders = self.env['mg.transport.order'].browse([v['order_id'] for v in vals_list if v.get('order_id')])
        orders.check_access('write')
        orders.lock_for_update()
        if orders.filtered(lambda order: order.state not in ('draft', 'rejected')):
            raise UserError(_('Cargo lines are editable only before approval submission.'))
        return super().create(vals_list)

    def write(self, vals):
        orders = self.order_id
        if vals.get('order_id'):
            orders |= self.env['mg.transport.order'].browse(vals['order_id'])
        orders.lock_for_update()
        if orders.filtered(lambda order: order.state not in ('draft', 'rejected')):
            raise UserError(_('Cargo lines are editable only before approval submission.'))
        return super().write(vals)

    def unlink(self):
        self.order_id.lock_for_update()
        if self.order_id.filtered(lambda order: order.state not in ('draft', 'rejected')):
            raise UserError(_('Submitted cargo lines cannot be deleted.'))
        return super().unlink()


class TransportTrip(models.Model):
    _name = 'mg.transport.trip'
    _description = 'Transport Trip / Dispatch'
    _inherit = ['mg.company.mixin', 'mail.thread', 'mail.activity.mixin']
    _check_company_auto = True
    _order = 'planned_start desc, id desc'

    name = fields.Char(required=True, default=lambda self: _('New'), copy=False)
    route_id = fields.Many2one('mg.transport.route', required=True, check_company=True, ondelete='restrict')
    vehicle_id = fields.Many2one('fleet.vehicle', required=True, check_company=True, ondelete='restrict')
    trailer_id = fields.Many2one('fleet.vehicle', check_company=True, ondelete='restrict')
    driver_id = fields.Many2one('mg.transport.driver', required=True, check_company=True, ondelete='restrict')
    planned_start = fields.Datetime(required=True)
    planned_end = fields.Datetime(required=True)
    actual_start = fields.Datetime(readonly=True, copy=False)
    actual_end = fields.Datetime(readonly=True, copy=False)
    state = fields.Selection([
        ('draft', 'Draft'), ('assigned', 'Assigned'), ('in_progress', 'In Progress'),
        ('delivered', 'Delivered'), ('closed', 'Financially Closed'), ('cancelled', 'Cancelled'),
    ], default='draft', required=True, readonly=True, tracking=True, copy=False)
    stop_ids = fields.One2many('mg.transport.trip.stop', 'trip_id', copy=True)
    load_ids = fields.One2many('mg.transport.load', 'trip_id', copy=True)
    pod_ids = fields.One2many('mg.transport.pod', 'trip_id', copy=False)
    delivery_revision = fields.Integer(default=0, readonly=True, copy=False)
    settlement_move_id = fields.Many2one('account.move', check_company=True, ondelete='restrict', copy=False)
    payload_kg = fields.Float(compute='_compute_payload')
    volume_m3 = fields.Float(compute='_compute_payload')
    distance_km = fields.Float(related='route_id.distance_km')
    analytic_account_id = fields.Many2one('account.analytic.account', check_company=True)

    @api.depends('load_ids.quantity', 'load_ids.order_line_id.unit_weight_kg', 'load_ids.order_line_id.unit_volume_m3')
    def _compute_payload(self):
        for trip in self:
            trip.payload_kg = sum(load.quantity * load.order_line_id.unit_weight_kg for load in trip.load_ids)
            trip.volume_m3 = sum(load.quantity * load.order_line_id.unit_volume_m3 for load in trip.load_ids)

    @api.constrains('planned_start', 'planned_end', 'vehicle_id', 'trailer_id', 'driver_id', 'company_id')
    def _check_schedule(self):
        for trip in self:
            if trip.planned_start >= trip.planned_end:
                raise ValidationError(_('Trip end must be later than departure.'))
            for asset in trip.vehicle_id | trip.trailer_id:
                if asset.company_id != trip.company_id:
                    raise ValidationError(_('A dispatched asset must belong to the trip company.'))
            if trip.vehicle_id == trip.trailer_id or trip.vehicle_id.mg_is_trailer:
                raise ValidationError(_('Select a truck and a separate trailer.'))
            if trip.trailer_id and not trip.trailer_id.mg_is_trailer:
                raise ValidationError(_('The attached vehicle must be marked as a trailer.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('state', 'draft') != 'draft' or vals.get('actual_start') or vals.get('actual_end'):
                raise AccessError(_('Use trip workflow actions to change operational state.'))
            # Explicit values defeat forged default_* context values inserted by ORM.
            vals.update(state='draft', actual_start=False, actual_end=False)
            if vals.get('name', 'New') == 'New':
                company = self.env['res.company'].browse(vals.get('company_id') or self.env.company.id)
                vals['name'] = self.env['ir.sequence'].with_company(company).next_by_code('mg.logistics.document') or 'New'
            if vals.get('settlement_move_id') and not self.env.user.has_group('mg_land_transport.group_transport_manager'):
                raise AccessError(_('Only transport managers may record settlement evidence.'))
            vals.setdefault('settlement_move_id', False)
        return super().create(vals_list)

    def write(self, vals):
        if {'state', 'actual_start', 'actual_end'}.intersection(vals):
            raise AccessError(_('Use trip workflow actions to change operational state.'))
        protected = {'company_id', 'route_id', 'vehicle_id', 'trailer_id', 'driver_id', 'planned_start', 'planned_end', 'load_ids', 'stop_ids'}
        self.lock_for_update()
        if protected.intersection(vals) and self.filtered(lambda trip: trip.state != 'draft'):
            raise UserError(_('Only draft trips can be replanned. Cancel and create a replacement dispatch.'))
        if 'settlement_move_id' in vals and not self.env.user.has_group('mg_land_transport.group_transport_manager'):
            raise AccessError(_('Only transport managers may record settlement evidence.'))
        if self.filtered(lambda trip: trip.state == 'closed'):
            raise UserError(_('Financially closed trips are immutable.'))
        return super().write(vals)

    def _check_operator(self):
        self.check_access('write')
        if not self.env.user.has_group('mg_land_transport.group_transport_user'):
            raise AccessError(_('Transport dispatch permission is required.'))
        self.lock_for_update()

    def _change_state(self, state, allowed, **values):
        self._check_operator()
        if any(trip.state not in allowed for trip in self):
            raise UserError(_('This transition is not allowed from the current trip state.'))
        result = super(TransportTrip, self).write(dict(values, state=state))
        self._log_event('trip_state', state)
        return result

    def _validate_readiness(self):
        self.ensure_one()
        end_date = max(fields.Datetime.to_datetime(self.planned_end).date(), fields.Date.context_today(self))
        for asset in self.vehicle_id | self.trailer_id:
            if not asset.active or asset.mg_readiness != 'ready' or not asset.mg_permit_expiry or asset.mg_permit_expiry < end_date:
                raise UserError(_('Vehicle and trailer must be ready with permits valid through trip end.'))
            if asset.mg_max_weight_kg <= 0 or asset.mg_max_volume_m3 <= 0:
                raise UserError(_('Configure positive payload and volume capacity before dispatch.'))
            if float_compare(self.payload_kg, asset.mg_max_weight_kg, precision_digits=3) > 0 or float_compare(self.volume_m3, asset.mg_max_volume_m3, precision_digits=3) > 0:
                raise UserError(_('The planned load exceeds vehicle or trailer capacity.'))
        driver = self.driver_id
        if not driver.active or not driver.available or driver.license_expiry < end_date:
            raise UserError(_('The driver must be available with a valid driving license.'))
        category = self.route_id.required_license_category_id
        if not category or category not in driver.license_category_ids:
            raise UserError(_('The driver must hold the license category required by the route.'))
        if not self.load_ids or not self.stop_ids:
            raise UserError(_('Add cargo allocations and loading/delivery stops before dispatch.'))
        if not self.stop_ids.filtered(lambda stop: stop.kind == 'load') or not self.stop_ids.filtered(lambda stop: stop.kind == 'unload'):
            raise UserError(_('A trip requires at least one loading and one delivery stop.'))
        for order in self.load_ids.order_line_id.order_id:
            order._require_approved()

    def _reserve_resources(self):
        self.ensure_one()
        assets = self.vehicle_id | self.trailer_id
        assets.sorted('id').lock_for_update()
        self.driver_id.lock_for_update()
        # Updating resource revisions makes a stale PostgreSQL repeatable-read
        # transaction retry rather than accepting a dispatch from an old snapshot.
        for asset in assets:
            asset.write({'mg_dispatch_revision': asset.mg_dispatch_revision + 1})
        self.driver_id.write({'dispatch_revision': self.driver_id.dispatch_revision + 1})
        domain = [
            ('id', '!=', self.id), ('state', 'in', ['assigned', 'in_progress']),
            ('planned_start', '<', self.planned_end), ('planned_end', '>', self.planned_start),
            '|', '|', ('vehicle_id', 'in', assets.ids), ('trailer_id', 'in', assets.ids), ('driver_id', '=', self.driver_id.id),
        ]
        if self.search_count(domain):
            raise UserError(_('Vehicle, trailer or driver is already assigned during this period.'))
        orders = self.load_ids.order_line_id.order_id.sorted('id')
        orders.lock_for_update()
        for order in orders:
            order.write({'dispatch_revision': order.dispatch_revision + 1})
        lines = self.load_ids.order_line_id.sorted('id')
        lines._touch_allocation()
        for line in lines:
            allocated = self.env['mg.transport.load'].search([
                ('order_line_id', '=', line.id), ('trip_id.state', '!=', 'cancelled'),
            ])
            if float_compare(sum(allocated.mapped('quantity')), line.quantity, precision_digits=6) > 0:
                raise UserError(_('Allocated cargo exceeds the approved transport order quantity.'))

    def action_assign(self):
        self._check_operator()
        for trip in self:
            if trip.state != 'draft':
                raise UserError(_('Only draft trips can be assigned.'))
            trip._reserve_resources()
            trip._validate_readiness()
            trip._change_state('assigned', ['draft'])
        return True

    def action_start(self):
        self._check_operator()
        for trip in self:
            trip._reserve_resources()
            assets = trip.vehicle_id | trip.trailer_id
            if self.search_count([
                ('id', '!=', trip.id), ('state', '=', 'in_progress'),
                '|', '|', ('vehicle_id', 'in', assets.ids), ('trailer_id', 'in', assets.ids),
                ('driver_id', '=', trip.driver_id.id),
            ]):
                raise UserError(_('A resource is still operating another trip. End it before departure.'))
            trip._validate_readiness()
        return self._change_state('in_progress', ['assigned'], actual_start=fields.Datetime.now())

    def action_delivered(self):
        self._check_operator()
        for trip in self:
            for load in trip.load_ids:
                if float_compare(sum(load.pod_ids.mapped('delivered_quantity')), load.quantity, precision_digits=6) != 0:
                    raise UserError(_('Each allocated cargo quantity must be covered by proof of delivery.'))
        return self._change_state('delivered', ['in_progress'], actual_end=fields.Datetime.now())

    def action_close(self):
        self._check_operator()
        if not self.env.user.has_group('mg_land_transport.group_transport_manager'):
            raise AccessError(_('Financial closure requires transport manager permission.'))
        for trip in self:
            move = trip.settlement_move_id
            if not move or move.state != 'posted' or move.company_id != trip.company_id:
                raise UserError(_('A posted accounting settlement is required before financial closure.'))
            for order in trip.load_ids.order_line_id.order_id:
                invoice = order.invoice_id
                if not invoice or invoice.state != 'posted' or invoice.move_type != 'out_invoice' or invoice.partner_id != order.partner_id:
                    raise UserError(_('Every transport order requires a posted customer invoice.'))
        return self._change_state('closed', ['delivered'])

    def action_cancel(self):
        return self._change_state('cancelled', ['draft', 'assigned'])

    def unlink(self):
        if self.filtered(lambda trip: trip.state != 'draft' or trip.pod_ids):
            raise UserError(_('Only unused draft trips may be deleted.'))
        return super().unlink()


class TransportTripStop(models.Model):
    _name = 'mg.transport.trip.stop'
    _description = 'Transport Trip Stop'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True
    _order = 'sequence, id'

    trip_id = fields.Many2one('mg.transport.trip', required=True, ondelete='cascade', check_company=True)
    company_id = fields.Many2one(related='trip_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    kind = fields.Selection([('load', 'Loading'), ('unload', 'Delivery'), ('border', 'Border'), ('rest', 'Rest')], required=True)
    location_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    planned_arrival = fields.Datetime()

    @api.constrains('company_id', 'trip_id')
    def _check_parent_company(self):
        for record in self:
            if record.company_id != record.trip_id.company_id:
                raise ValidationError(_('Child records must retain the parent company.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault('trip_id', self.default_get(['trip_id']).get('trip_id'))
        trips = self.env['mg.transport.trip'].browse([v['trip_id'] for v in vals_list if v.get('trip_id')])
        trips.check_access('write')
        trips.lock_for_update()
        if trips.filtered(lambda t: t.state != 'draft'):
            raise UserError(_('Stops can only be planned on draft trips.'))
        return super().create(vals_list)

    def write(self, vals):
        trips = self.trip_id | self.env['mg.transport.trip'].browse(vals.get('trip_id', []))
        trips.lock_for_update()
        if trips.filtered(lambda t: t.state != 'draft'):
            raise UserError(_('Stops can only be changed on draft trips.'))
        return super().write(vals)

    def unlink(self):
        self.trip_id.lock_for_update()
        if self.trip_id.filtered(lambda t: t.state != 'draft'):
            raise UserError(_('Dispatched stops cannot be deleted.'))
        return super().unlink()


class TransportLoad(models.Model):
    _name = 'mg.transport.load'
    _description = 'Transport Cargo Allocation'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True

    trip_id = fields.Many2one('mg.transport.trip', required=True, ondelete='cascade', check_company=True)
    company_id = fields.Many2one(related='trip_id.company_id', store=True)
    order_line_id = fields.Many2one('mg.transport.order.line', required=True, check_company=True, ondelete='restrict')
    quantity = fields.Float(required=True, digits='Product Unit of Measure')
    pod_ids = fields.One2many('mg.transport.pod', 'load_id')
    _allocation_unique = models.Constraint('UNIQUE(trip_id, order_line_id)', 'Combine duplicate cargo allocations on a trip.')

    @api.constrains('company_id', 'trip_id')
    def _check_parent_company(self):
        for record in self:
            if record.company_id != record.trip_id.company_id:
                raise ValidationError(_('Child records must retain the parent company.'))

    @api.constrains('quantity')
    def _check_quantity(self):
        if any(not isfinite(load.quantity) or load.quantity <= 0 for load in self):
            raise ValidationError(_('Allocated cargo quantity must be positive.'))

    def _check_draft(self):
        self.trip_id.lock_for_update()
        if self.trip_id.filtered(lambda trip: trip.state != 'draft'):
            raise UserError(_('Cargo allocations are editable only on draft trips.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault('trip_id', self.default_get(['trip_id']).get('trip_id'))
        trips = self.env['mg.transport.trip'].browse([v['trip_id'] for v in vals_list if v.get('trip_id')])
        trips.check_access('write')
        trips.lock_for_update()
        if trips.filtered(lambda trip: trip.state != 'draft'):
            raise UserError(_('Cargo allocations can only be created on draft trips.'))
        for vals in vals_list:
            vals.setdefault('order_line_id', self.default_get(['order_line_id']).get('order_line_id'))
        self.env['mg.transport.order.line'].browse([v['order_line_id'] for v in vals_list if v.get('order_line_id')])._touch_allocation()
        return super().create(vals_list)

    def write(self, vals):
        self._check_draft()
        lines = self.order_line_id | self.env['mg.transport.order.line'].browse(vals.get('order_line_id', []))
        lines._touch_allocation()
        if vals.get('trip_id'):
            target = self.env['mg.transport.trip'].browse(vals['trip_id'])
            target.lock_for_update()
            if target.state != 'draft':
                raise UserError(_('The destination trip must be a draft.'))
        return super().write(vals)

    def unlink(self):
        self._check_draft()
        self.order_line_id._touch_allocation()
        return super().unlink()


class TransportPOD(models.Model):
    _name = 'mg.transport.pod'
    _description = 'Transport Proof of Delivery'
    _inherit = ['mg.company.mixin', 'mail.thread']
    _check_company_auto = True
    _order = 'delivered_at desc, id desc'
    _rec_name = 'recipient_name'

    trip_id = fields.Many2one('mg.transport.trip', required=True, ondelete='restrict', check_company=True)
    company_id = fields.Many2one(related='trip_id.company_id', store=True)
    load_id = fields.Many2one('mg.transport.load', required=True, check_company=True, ondelete='restrict')
    order_id = fields.Many2one(related='load_id.order_line_id.order_id', store=True)
    shipment_id = fields.Many2one(related='order_id.shipment_id', store=True)
    partner_id = fields.Many2one(related='order_id.partner_id', store=True)
    delivered_at = fields.Datetime(required=True, default=fields.Datetime.now)
    arrival_at = fields.Datetime()
    unloading_start = fields.Datetime()
    unloading_end = fields.Datetime()
    delivered_quantity = fields.Float(required=True, digits='Product Unit of Measure')
    damaged_quantity = fields.Float(digits='Product Unit of Measure')
    recipient_name = fields.Char(required=True)
    notes = fields.Text()
    attachment_ids = fields.One2many('ir.attachment', 'res_id', domain=[('res_model', '=', 'mg.transport.pod')])

    @api.constrains('company_id', 'trip_id')
    def _check_parent_company(self):
        for record in self:
            if record.company_id != record.trip_id.company_id:
                raise ValidationError(_('Child records must retain the parent company.'))

    @api.constrains('trip_id', 'load_id', 'delivered_quantity', 'damaged_quantity', 'delivered_at', 'unloading_start', 'unloading_end')
    def _check_delivery(self):
        for pod in self:
            if pod.load_id.trip_id != pod.trip_id:
                raise ValidationError(_('The cargo allocation must belong to the selected trip.'))
            if not all(isfinite(qty) for qty in [pod.delivered_quantity, pod.damaged_quantity]) or pod.delivered_quantity <= 0 or pod.damaged_quantity < 0 or pod.damaged_quantity > pod.delivered_quantity:
                raise ValidationError(_('Delivered quantity must be positive and damage cannot exceed it.'))
            if pod.unloading_start and pod.unloading_end and pod.unloading_end < pod.unloading_start:
                raise ValidationError(_('Unloading end cannot precede unloading start.'))
            total = sum(pod.load_id.pod_ids.mapped('delivered_quantity'))
            if float_compare(total, pod.load_id.quantity, precision_digits=6) > 0:
                raise ValidationError(_('Proof of delivery exceeds allocated cargo quantity.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault('trip_id', self.default_get(['trip_id']).get('trip_id'))
        trips = self.env['mg.transport.trip'].browse([v['trip_id'] for v in vals_list if v.get('trip_id')])
        trips.check_access('write')
        trips.lock_for_update()
        if trips.filtered(lambda trip: trip.state != 'in_progress'):
            raise UserError(_('Proof of delivery may only be recorded during an active trip.'))
        for trip in trips:
            trip.write({'delivery_revision': trip.delivery_revision + 1})
        return super().create(vals_list)

    def write(self, vals):
        raise AccessError(_('Delivery evidence is immutable; record a new partial delivery instead.'))

    def unlink(self):
        raise AccessError(_('Delivery evidence cannot be deleted.'))

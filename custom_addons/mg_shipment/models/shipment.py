from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class Shipment(models.Model):
    _name = 'mg.shipment'
    _description = 'Unified Logistics Shipment'
    _inherit = ['mg.company.mixin', 'mail.thread', 'mail.activity.mixin']
    _check_company_auto = True
    _order = 'id desc'

    name = fields.Char(required=True, default='New', copy=False, readonly=True, index=True)
    active = fields.Boolean(default=True)
    reference = fields.Char(tracking=True)
    partner_id = fields.Many2one('res.partner', string='Customer', required=True,
                                 check_company=True, ondelete='restrict', tracking=True)
    shipper_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    consignee_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    origin_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    destination_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    service = fields.Selection([('ftl', 'Full Truck Load'), ('ltl', 'Less Than Truck Load'),
                               ('fcl', 'Full Container Load'), ('lcl', 'Less Than Container Load'),
                               ('other', 'Other')], default='other', required=True)
    state = fields.Selection([('draft', 'Draft'), ('planned', 'Planned'),
                              ('in_transit', 'In Transit'), ('delivered', 'Delivered'),
                              ('cancelled', 'Cancelled')], default='draft', required=True,
                             readonly=True, copy=False, tracking=True, index=True)
    planned_departure = fields.Datetime(tracking=True)
    planned_arrival = fields.Datetime(tracking=True)
    delivered_at = fields.Datetime(readonly=True, copy=False)
    operation_revision = fields.Integer(default=0, readonly=True, copy=False)
    analytic_account_id = fields.Many2one('account.analytic.account', check_company=True, ondelete='restrict')
    line_ids = fields.One2many('mg.shipment.line', 'shipment_id', copy=True)
    leg_ids = fields.One2many('mg.shipment.leg', 'shipment_id', copy=True)
    event_ids = fields.One2many('mg.shipment.event', 'shipment_id')
    document_ids = fields.One2many('mg.shipment.document', 'shipment_id')
    total_weight = fields.Float(string='Gross Weight (kg)', compute='_compute_totals', store=True)
    total_volume = fields.Float(string='Volume (m³)', compute='_compute_totals', store=True)
    notes = fields.Html()

    _name_company_uniq = models.Constraint('UNIQUE(company_id, name)', 'Shipment reference must be unique per company.')

    @api.depends('line_ids.gross_weight', 'line_ids.volume')
    def _compute_totals(self):
        for record in self:
            record.total_weight = sum(record.line_ids.mapped('gross_weight'))
            record.total_volume = sum(record.line_ids.mapped('volume'))

    @api.constrains('planned_departure', 'planned_arrival')
    def _check_dates(self):
        for record in self:
            if record.planned_departure and record.planned_arrival and record.planned_arrival < record.planned_departure:
                raise ValidationError(_('Planned arrival cannot precede departure.'))

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if values.get('state', self.env.context.get('default_state', 'draft')) != 'draft' or values.get('delivered_at', self.env.context.get('default_delivered_at')):
                raise AccessError(_('Create shipments in draft; use the workflow actions.'))
            if values.get('operation_revision', self.env.context.get('default_operation_revision', 0)):
                raise AccessError(_('Shipment operation revision is system-controlled.'))
            values.update(state='draft', delivered_at=False, operation_revision=0)
            if values.get('name', 'New') == 'New':
                company = self.env['res.company'].browse(values.get('company_id') or self.env.company.id)
                values['name'] = self.env['ir.sequence'].with_company(company).next_by_code('mg.shipment') or 'New'
        return super().create(vals_list)

    def write(self, vals):
        if {'state', 'delivered_at', 'operation_revision'} & vals.keys():
            raise AccessError(_('Use shipment workflow actions to change the state.'))
        if 'company_id' in vals and any(record.company_id.id != vals['company_id'] for record in self):
            raise AccessError(_('A shipment cannot be transferred to another company.'))
        structural = {'partner_id', 'shipper_id', 'consignee_id', 'origin_id', 'destination_id', 'service', 'line_ids'}
        if structural & vals.keys() and any(record.state != 'draft' for record in self):
            raise UserError(_('Shipment cargo and commercial parties are locked after planning.'))
        return super().write(vals)

    def unlink(self):
        if any(record.state != 'draft' or record.event_ids or record.document_ids for record in self):
            raise UserError(_('Archive shipments with operational history instead of deleting them.'))
        return super().unlink()

    def _lock_operations(self):
        self.check_access('write')
        if not self.env.user.has_group('mg_logistics_core.group_logistics_user'):
            raise AccessError(_('Logistics operations access is required.'))
        self.flush_recordset()
        # Native Odoo 19 row locking serializes transitions and cargo edits.
        self.lock_for_update()
        self.invalidate_recordset(['state', 'operation_revision'])

    def _touch_operation_revision(self):
        # A parent row update makes stale REPEATABLE READ snapshots conflict,
        # including child-only edits that otherwise leave the locked row unchanged.
        for shipment in self:
            super(Shipment, shipment).write({'operation_revision': shipment.operation_revision + 1})
        self.flush_recordset(['operation_revision'])

    def _set_state(self, state, allowed):
        self._lock_operations()
        if any(record.state not in allowed for record in self):
            raise UserError(_('This shipment transition is not allowed from its current state.'))
        values = {'state': state}
        if state == 'delivered':
            values['delivered_at'] = fields.Datetime.now()
        result = super().write(values)
        self._log_event('shipment_state', state)
        return result

    def action_plan(self):
        self._lock_operations()
        if any(not record.line_ids or not record.leg_ids for record in self):
            raise UserError(_('Add cargo lines and at least one transport leg before planning.'))
        return self._set_state('planned', {'draft'})

    def action_start(self):
        return self._set_state('in_transit', {'planned'})

    def action_deliver(self):
        self._lock_operations()
        for record in self:
            if not record.leg_ids or any(not leg.actual_end for leg in record.leg_ids):
                raise UserError(_('Record actual completion for every leg before marking delivery.'))
        return self._set_state('delivered', {'in_transit'})

    def action_cancel(self):
        return self._set_state('cancelled', {'draft', 'planned'})


class ShipmentChildMixin(models.AbstractModel):
    _name = 'mg.shipment.child.mixin'
    _description = 'Company-isolated Shipment Detail'
    _check_company_auto = True

    shipment_id = fields.Many2one('mg.shipment', required=True, ondelete='cascade', index=True, check_company=True)
    company_id = fields.Many2one('res.company', related='shipment_id.company_id', store=True, index=True)

    def _check_parent_edit(self, values=None):
        parents = self.mapped('shipment_id')
        if values and values.get('shipment_id'):
            parents |= self.env['mg.shipment'].browse(values['shipment_id'])
        parents._lock_operations()
        if any(parent.state == 'cancelled' for parent in parents):
            raise UserError(_('Cancelled shipment details are locked.'))

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            parent = self.env['mg.shipment'].browse(values.get('shipment_id') or self.env.context.get('default_shipment_id'))
            if not parent.exists():
                raise ValidationError(_('Select an existing shipment.'))
            parent._lock_operations()
            if values.get('company_id', parent.company_id.id) != parent.company_id.id:
                raise AccessError(_('Shipment detail company must match its shipment.'))
            values['company_id'] = parent.company_id.id
            values['shipment_id'] = parent.id
            if parent.state == 'cancelled':
                raise UserError(_('Cancelled shipment details are locked.'))
            parent._touch_operation_revision()
        return super().create(vals_list)

    def write(self, values):
        if 'company_id' in values and any(record.shipment_id.company_id.id != values['company_id'] for record in self):
            raise AccessError(_('Shipment detail company must match its shipment.'))
        if 'shipment_id' in values and any(record.shipment_id.id != values['shipment_id'] for record in self):
            raise AccessError(_('Shipment detail cannot be moved to another shipment.'))
        self._check_parent_edit(values)
        self.mapped('shipment_id')._touch_operation_revision()
        return super().write(values)

    def unlink(self):
        self._check_parent_edit()
        self.mapped('shipment_id')._touch_operation_revision()
        return super().unlink()


class ShipmentLine(models.Model):
    _name = 'mg.shipment.line'
    _description = 'Shipment Cargo Line'
    _inherit = 'mg.shipment.child.mixin'

    name = fields.Char(required=True)
    product_id = fields.Many2one('product.product', check_company=True, ondelete='restrict')
    quantity = fields.Float(default=1, required=True)
    uom_id = fields.Many2one('uom.uom', string='Unit of Measure', required=True, ondelete='restrict')
    gross_weight = fields.Float(string='Gross Weight (kg)')
    volume = fields.Float(string='Volume (m³)')
    hazardous = fields.Boolean()
    un_number = fields.Char(string='UN Dangerous Goods Number')

    _positive_qty = models.Constraint('CHECK(quantity > 0)', 'Cargo quantity must be positive.')
    _nonnegative_dimensions = models.Constraint('CHECK(gross_weight >= 0 AND volume >= 0)', 'Weight and volume cannot be negative.')

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            parent = self.env['mg.shipment'].browse(values.get('shipment_id') or self.env.context.get('default_shipment_id'))
            parent._lock_operations()
            if parent and parent.state != 'draft':
                raise UserError(_('Cargo can only be changed in draft.'))
        return super().create(vals_list)

    def write(self, values):
        self._check_parent_edit(values)
        if any(line.shipment_id.state != 'draft' for line in self):
            raise UserError(_('Cargo can only be changed in draft.'))
        return super().write(values)

    def unlink(self):
        self._check_parent_edit()
        if any(line.shipment_id.state != 'draft' for line in self):
            raise UserError(_('Cargo can only be changed in draft.'))
        return super().unlink()


class ShipmentLeg(models.Model):
    _name = 'mg.shipment.leg'
    _description = 'Multimodal Shipment Leg'
    _inherit = 'mg.shipment.child.mixin'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    name = fields.Char(required=True)
    mode = fields.Selection([('sea', 'Sea'), ('road', 'Road'), ('rail', 'Rail'),
                             ('air', 'Air'), ('warehouse', 'Warehouse'), ('other', 'Other')], required=True)
    carrier_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    origin_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    destination_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    planned_start = fields.Datetime()
    planned_end = fields.Datetime()
    actual_start = fields.Datetime()
    actual_end = fields.Datetime()


    def _check_parent_edit(self, values=None):
        super()._check_parent_edit(values)
        if any(leg.shipment_id.state == 'delivered' for leg in self):
            raise UserError(_('Delivered shipment transport legs are locked.'))
        material = {'name', 'sequence', 'mode', 'carrier_id', 'origin_id', 'destination_id'}
        if values and material & values.keys() and any(leg.shipment_id.state != 'draft' for leg in self):
            raise UserError(_('Transport leg routing can only be changed in draft.'))

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            parent = self.env['mg.shipment'].browse(values.get('shipment_id') or self.env.context.get('default_shipment_id'))
            parent._lock_operations()
            if parent and parent.state != 'draft':
                raise UserError(_('Add transport legs before planning the shipment.'))
        return super().create(vals_list)

    def unlink(self):
        self._check_parent_edit()
        if any(leg.shipment_id.state != 'draft' for leg in self):
            raise UserError(_('Transport legs can only be removed in draft.'))
        return super().unlink()

    @api.constrains('planned_start', 'planned_end', 'actual_start', 'actual_end')
    def _check_dates(self):
        for leg in self:
            for start, end in ((leg.planned_start, leg.planned_end), (leg.actual_start, leg.actual_end)):
                if end and not start:
                    raise ValidationError(_('A leg completion requires a start time.'))
                if start and end and end < start:
                    raise ValidationError(_('A leg end cannot precede its start.'))


class ShipmentEvent(models.Model):
    _name = 'mg.shipment.event'
    _description = 'Shipment Milestone Event'
    _inherit = 'mg.shipment.child.mixin'
    _order = 'occurred_at desc, id desc'

    name = fields.Char(required=True)
    occurred_at = fields.Datetime(required=True, default=fields.Datetime.now, index=True)
    location_id = fields.Many2one('mg.location', check_company=True, ondelete='restrict')
    description = fields.Text()
    external_reference = fields.Char(index=True)

    _external_event_uniq = models.Constraint('UNIQUE(shipment_id, external_reference)', 'An external shipment event can only be recorded once.')

    def write(self, values):
        raise AccessError(_('Shipment events are immutable. Add a correcting event.'))

    def unlink(self):
        raise AccessError(_('Shipment events are immutable.'))


class ShipmentDocument(models.Model):
    _name = 'mg.shipment.document'
    _description = 'Shipment Document Revision'
    _inherit = 'mg.shipment.child.mixin'
    _order = 'id desc'

    name = fields.Char(string='Document Number', required=True)
    document_type = fields.Selection([
        ('bl', 'Bill of Lading'), ('hbl', 'House Bill of Lading'), ('mbl', 'Master Bill of Lading'),
        ('waybill', 'Sea Waybill'), ('manifest', 'Cargo Manifest'), ('instructions', 'Shipping Instructions'),
        ('delivery', 'Delivery Order'), ('packing', 'Packing List'), ('invoice', 'Commercial Invoice'),
        ('cmr', 'CMR / Consignment Note'), ('pod', 'Proof of Delivery'), ('customs', 'Customs Document'),
        ('origin', 'Certificate of Origin'), ('interchange', 'Container Interchange'), ('other', 'Other')], required=True)
    revision = fields.Integer(default=1, required=True)
    attachment_id = fields.Many2one('ir.attachment', required=True, check_company=True, ondelete='restrict')
    notes = fields.Text()

    _revision_uniq = models.Constraint('UNIQUE(shipment_id, document_type, name, revision)', 'Document revisions must be unique.')
    _positive_revision = models.Constraint('CHECK(revision > 0)', 'Revision must be positive.')

    @api.model_create_multi
    def create(self, vals_list):
        attachments = self.env['ir.attachment'].browse([
            values.get('attachment_id') or self.env.context.get('default_attachment_id')
            for values in vals_list
            if values.get('attachment_id') or self.env.context.get('default_attachment_id')])
        attachments._mg_lock_document_evidence()
        return super().create(vals_list)

    @api.constrains('attachment_id', 'shipment_id')
    def _check_attachment(self):
        for document in self:
            attachment = document.attachment_id
            attachment.check_access('read')
            if attachment.public or attachment.res_model != 'mg.shipment' or attachment.res_id != document.shipment_id.id:
                raise ValidationError(_('Attach a private file bound to this shipment.'))

    def write(self, values):
        if {'attachment_id', 'revision', 'document_type', 'name'} & values.keys():
            raise AccessError(_('Create a new document revision instead of overwriting a document.'))
        return super().write(values)

    def unlink(self):
        raise AccessError(_('Shipment document revisions cannot be deleted.'))

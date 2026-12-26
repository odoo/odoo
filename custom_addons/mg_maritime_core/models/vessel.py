from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


VESSEL_CAPACITY_FIELDS = (
    'dwt', 'gross_tonnage', 'net_tonnage', 'length_m', 'beam_m', 'draft_m',
    'service_speed_knots', 'bale_capacity_m3', 'grain_capacity_m3', 'deck_load_t_m2',
)


class Vessel(models.Model):
    _inherit = 'mg.vessel'

    beneficial_owner_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict', tracking=True)
    ism_company_id = fields.Many2one('res.partner', string='ISM Company', check_company=True, ondelete='restrict', tracking=True)
    shipyard_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    delivery_date = fields.Date()
    bale_capacity_m3 = fields.Float(string='Bale Capacity (m³)')
    grain_capacity_m3 = fields.Float(string='Grain Capacity (m³)')
    deck_load_t_m2 = fields.Float(string='Deck Load Limit (t/m²)')
    technical_condition = fields.Selection([
        ('unassessed', 'Not Assessed'), ('serviceable', 'Serviceable'),
        ('restricted', 'Operating Restrictions'), ('repair', 'Repair Required'),
    ], default='unassessed', required=True, tracking=True,
        help='Recorded technical assessment. This is not class, flag or master approval.')
    technical_reference = fields.Char(string='Technical Assessment Reference')
    hold_ids = fields.One2many('mg.vessel.hold', 'vessel_id', string='Cargo Holds')
    hatch_ids = fields.One2many('mg.vessel.hatch', 'vessel_id', string='Hatches')
    crane_ids = fields.One2many('mg.vessel.crane', 'vessel_id', string='Cargo Cranes')
    hold_count = fields.Integer(compute='_compute_general_cargo_counts')
    hatch_count = fields.Integer(compute='_compute_general_cargo_counts')
    crane_count = fields.Integer(compute='_compute_general_cargo_counts')

    @api.depends('hold_ids', 'hatch_ids', 'crane_ids')
    def _compute_general_cargo_counts(self):
        for vessel in self:
            vessel.hold_count = len(vessel.hold_ids)
            vessel.hatch_count = len(vessel.hatch_ids)
            vessel.crane_count = len(vessel.crane_ids)

    @api.constrains(*VESSEL_CAPACITY_FIELDS)
    def _check_maritime_capacities(self):
        for vessel in self:
            if any(not isfinite(vessel[field]) or vessel[field] < 0 for field in VESSEL_CAPACITY_FIELDS):
                raise ValidationError(_('Vessel capacities, dimensions and speed must be finite and nonnegative.'))

    def _cargo_master_action(self, model_name, title):
        self.ensure_one()
        self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': title, 'res_model': model_name,
                'view_mode': 'list,form', 'domain': [('vessel_id', '=', self.id)],
                'context': {'default_vessel_id': self.id, 'default_company_id': self.company_id.id}}

    def action_holds(self):
        return self._cargo_master_action('mg.vessel.hold', _('Cargo Holds'))

    def action_hatches(self):
        return self._cargo_master_action('mg.vessel.hatch', _('Hatches'))

    def action_cranes(self):
        return self._cargo_master_action('mg.vessel.crane', _('Cargo Cranes'))

    @api.ondelete(at_uninstall=False)
    def _protect_general_cargo_masters(self):
        if any(vessel.hold_ids or vessel.hatch_ids or vessel.crane_ids for vessel in self):
            raise UserError(_('Archive vessels with cargo holds, hatches or cranes instead of deleting them.'))


class VesselCargoMasterMixin(models.AbstractModel):
    _name = 'mg.vessel.cargo.master.mixin'
    _description = 'Vessel-owned Technical Master'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, index=True)
    vessel_id = fields.Many2one('mg.vessel', required=True, check_company=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', related='vessel_id.company_id', store=True,
                                 readonly=True, required=True, default=None, index=True)
    source_reference = fields.Char(required=True,
        help='Reference to the vessel plan, manual or technical document from which these master values were entered.')
    active = fields.Boolean(default=True)
    _vessel_code_unique = models.Constraint('UNIQUE(vessel_id, code)', 'This code already exists on the vessel.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vessel_id = vals.get('vessel_id') or self.env.context.get('default_vessel_id')
            vessel = self.env['mg.vessel'].browse(vessel_id).exists()
            if not vessel:
                raise ValidationError(_('Select an existing vessel.'))
            vessel.check_access('read')
            if vals.get('company_id', vessel.company_id.id) != vessel.company_id.id:
                raise AccessError(_('Technical master company must match its vessel.'))
            # Explicit values defeat untrusted import/RPC context default_company_id.
            vals.update(vessel_id=vessel.id, company_id=vessel.company_id.id)
        return super().create(vals_list)

    def write(self, vals):
        if 'company_id' in vals:
            raise AccessError(_('Technical master company is derived from its vessel.'))
        if 'vessel_id' in vals and any(rec.vessel_id.id != vals['vessel_id'] for rec in self):
            raise UserError(_('Archive and recreate a technical master to move it to another vessel.'))
        return super().write(vals)

    def _check_finite_capacity_fields(self, names):
        for record in self:
            if any(not isfinite(record[name]) or record[name] < 0 for name in names):
                raise ValidationError(_('Technical dimensions and capacities must be finite and nonnegative.'))


class VesselHold(models.Model):
    _name = 'mg.vessel.hold'
    _description = 'Vessel Cargo Hold'
    _inherit = 'mg.vessel.cargo.master.mixin'

    volume_m3 = fields.Float(string='Hold Volume (m³)')
    maximum_weight_t = fields.Float(string='Hold Weight Limit (t)')
    tank_top_t_m2 = fields.Float(string='Tank Top Limit (t/m²)')
    length_m = fields.Float(string='Length (m)')
    width_m = fields.Float(string='Width (m)')
    height_m = fields.Float(string='Height (m)')
    hatch_ids = fields.One2many('mg.vessel.hatch', 'hold_id')

    @api.constrains('volume_m3', 'maximum_weight_t', 'tank_top_t_m2', 'length_m', 'width_m', 'height_m')
    def _check_hold_capacities(self):
        self._check_finite_capacity_fields(('volume_m3', 'maximum_weight_t', 'tank_top_t_m2', 'length_m', 'width_m', 'height_m'))


class VesselHatch(models.Model):
    _name = 'mg.vessel.hatch'
    _description = 'Vessel Hatch'
    _inherit = 'mg.vessel.cargo.master.mixin'

    hold_id = fields.Many2one('mg.vessel.hold', check_company=True, ondelete='restrict', required=True)
    length_m = fields.Float(string='Opening Length (m)')
    width_m = fields.Float(string='Opening Width (m)')
    maximum_load_t = fields.Float(string='Hatch Cover Load Limit (t)')

    @api.constrains('hold_id', 'vessel_id')
    def _check_hatch_hold(self):
        if any(record.hold_id.vessel_id != record.vessel_id for record in self):
            raise ValidationError(_('A hatch and its cargo hold must belong to the same vessel.'))

    @api.constrains('length_m', 'width_m', 'maximum_load_t')
    def _check_hatch_capacities(self):
        self._check_finite_capacity_fields(('length_m', 'width_m', 'maximum_load_t'))


class VesselCrane(models.Model):
    _name = 'mg.vessel.crane'
    _description = 'Vessel Cargo Crane'
    _inherit = 'mg.vessel.cargo.master.mixin'

    equipment_id = fields.Many2one('maintenance.equipment', string='Maintenance Equipment',
                                    check_company=True, ondelete='restrict')
    safe_working_load_t = fields.Float(string='Safe Working Load (t)')
    maximum_outreach_m = fields.Float(string='Maximum Outreach (m)')
    certification_reference = fields.Char()
    certification_expiry = fields.Date()

    @api.constrains('safe_working_load_t', 'maximum_outreach_m')
    def _check_crane_capacities(self):
        self._check_finite_capacity_fields(('safe_working_load_t', 'maximum_outreach_m'))

    @api.constrains('equipment_id', 'vessel_id')
    def _check_crane_equipment(self):
        self.mapped('equipment_id')._mg_lock_crane_bindings()
        if any(record.equipment_id and record.equipment_id.mg_vessel_id != record.vessel_id for record in self):
            raise ValidationError(_('Crane maintenance equipment must be assigned to the same vessel.'))


class MaintenanceEquipment(models.Model):
    _inherit = 'maintenance.equipment'

    mg_mms_crane_revision = fields.Integer(default=0, readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('mg_mms_crane_revision'):
                raise AccessError(_('Crane binding revision is system-controlled.'))
            vals['mg_mms_crane_revision'] = 0
        return super().create(vals_list)

    def _mg_lock_crane_bindings(self):
        if not self:
            return
        self.check_access('write')
        self.lock_for_update()
        # Change the shared parent row when registering a crane. A stale
        # REPEATABLE READ transaction cannot then miss the new child binding.
        for equipment in self:
            super(MaintenanceEquipment, equipment).write({
                'mg_mms_crane_revision': equipment.mg_mms_crane_revision + 1})

    def write(self, vals):
        if 'mg_mms_crane_revision' in vals:
            raise AccessError(_('Crane binding revision is system-controlled.'))
        if {'mg_vessel_id', 'company_id'} & vals.keys():
            self.check_access('write')
            self.lock_for_update()
            # Narrow existence/relationship lookup only: standard Maintenance
            # managers need not receive maritime record-reading authority in
            # order for this reverse integrity guard to remain effective.
            cranes = self.env['mg.vessel.crane'].sudo().with_context(active_test=False).search([
                ('equipment_id', 'in', self.ids)])
            for crane in cranes:
                vessel_id = vals.get('mg_vessel_id', crane.equipment_id.mg_vessel_id.id)
                company_id = vals.get('company_id', crane.equipment_id.company_id.id)
                if vessel_id != crane.vessel_id.id or company_id != crane.company_id.id:
                    raise UserError(_('Equipment linked to a cargo crane cannot be reassigned to another vessel or company.'))
        return super().write(vals)

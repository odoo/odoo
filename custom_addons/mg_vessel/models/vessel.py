from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError, UserError


class VesselType(models.Model):
    _name = 'mg.vessel.type'
    _description = 'Vessel Type and Readiness Requirements'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True

    name = fields.Char(required=True, translate=True)
    certificate_type_ids = fields.Many2many('mg.marine.certificate.type', check_company=True)
    minimum_crew = fields.Integer(help='Configured operational minimum; does not replace safe manning certification.')
    block_critical_maintenance = fields.Boolean(default=True)

    @api.constrains('minimum_crew')
    def _check_minimum_crew(self):
        if any(record.minimum_crew < 0 for record in self):
            raise ValidationError(_('Minimum crew cannot be negative.'))


class MarineCertificateType(models.Model):
    _name = 'mg.marine.certificate.type'
    _description = 'Marine Certificate Type'
    _inherit = 'mg.company.mixin'
    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    _code_unique = models.Constraint('UNIQUE(company_id, code)', 'Certificate code must be unique per company.')


class Vessel(models.Model):
    _name = 'mg.vessel'
    _description = 'Vessel'
    _inherit = ['mg.company.mixin', 'mail.thread', 'mail.activity.mixin']
    _check_company_auto = True

    name = fields.Char(required=True, tracking=True)
    code = fields.Char(required=True, tracking=True, copy=False, index=True)
    active = fields.Boolean(default=True)
    reservation_revision = fields.Integer(default=0, readonly=True, copy=False)
    imo_number = fields.Char(string='IMO Number', copy=False, tracking=True, index=True)
    mmsi = fields.Char(string='MMSI', tracking=True)
    call_sign = fields.Char(tracking=True)
    flag_id = fields.Many2one('res.country', tracking=True)
    registry_port_id = fields.Many2one('mg.location', check_company=True, ondelete='restrict')
    owner_id = fields.Many2one('res.partner', check_company=True, tracking=True, ondelete='restrict')
    operator_id = fields.Many2one('res.partner', check_company=True, tracking=True, ondelete='restrict')
    technical_manager_id = fields.Many2one('res.partner', check_company=True, tracking=True, ondelete='restrict')
    commercial_manager_id = fields.Many2one('res.partner', check_company=True, tracking=True, ondelete='restrict')
    classification_society_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    vessel_type_id = fields.Many2one('mg.vessel.type', check_company=True, ondelete='restrict', required=True)
    build_year = fields.Integer()
    dwt = fields.Float(string='Deadweight (tonnes)')
    gross_tonnage = fields.Float()
    net_tonnage = fields.Float()
    length_m = fields.Float(string='Length (m)')
    beam_m = fields.Float(string='Beam (m)')
    draft_m = fields.Float(string='Draft (m)')
    service_speed_knots = fields.Float(string='Service Speed (knots)')
    operational_state = fields.Selection([
        ('available', 'Available'), ('operating', 'Operating'), ('maintenance', 'Maintenance'),
        ('laid_up', 'Laid Up'), ('unavailable', 'Unavailable'),
    ], default='unavailable', required=True, tracking=True)
    analytic_account_id = fields.Many2one('account.analytic.account', check_company=True, ondelete='restrict')
    stock_location_id = fields.Many2one('stock.location', check_company=True, ondelete='restrict')
    equipment_ids = fields.One2many('maintenance.equipment', 'mg_vessel_id')
    certificate_ids = fields.One2many('mg.vessel.certificate', 'vessel_id')
    crew_assignment_ids = fields.One2many('mg.vessel.crew.assignment', 'vessel_id')
    history_ids = fields.One2many('mg.vessel.history', 'vessel_id', readonly=True)
    certificate_count = fields.Integer(compute='_compute_certificate_count')
    _code_unique = models.Constraint('UNIQUE(company_id, code)', 'Vessel code must be unique per company.')
    _imo_unique = models.Constraint('UNIQUE(imo_number)', 'This IMO number already exists.')

    @api.depends('certificate_ids')
    def _compute_certificate_count(self):
        for record in self:
            record.certificate_count = len(record.certificate_ids)

    @api.constrains('imo_number', 'mmsi', 'build_year', 'dwt', 'gross_tonnage', 'net_tonnage',
                    'length_m', 'beam_m', 'draft_m', 'service_speed_knots')
    def _check_identifiers_and_dimensions(self):
        for vessel in self:
            imo = vessel.imo_number
            if imo and (len(imo) != 7 or not imo.isascii() or not imo.isdigit()
                        or sum(int(imo[i]) * (7 - i) for i in range(6)) % 10 != int(imo[-1])):
                raise ValidationError(_('IMO number must have seven digits and a valid checksum.'))
            if vessel.mmsi and (len(vessel.mmsi) != 9 or not vessel.mmsi.isascii() or not vessel.mmsi.isdigit()):
                raise ValidationError(_('MMSI must contain nine digits.'))
            if vessel.build_year and not 1800 <= vessel.build_year <= fields.Date.today().year:
                raise ValidationError(_('Build year must be between 1800 and the current year.'))
            if any(vessel[f] < 0 for f in ('dwt', 'gross_tonnage', 'net_tonnage', 'length_m',
                                         'beam_m', 'draft_m', 'service_speed_knots')):
                raise ValidationError(_('Vessel dimensions and capacities cannot be negative.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('reservation_revision'):
                raise AccessError(_('Reservation revision is system-controlled.'))
            vals['reservation_revision'] = 0
        return super().create(vals_list)

    def _lock_reservations(self):
        self.check_access('write')
        self.lock_for_update()
        # Odoo transactions use REPEATABLE READ. Bumping the shared row forces
        # a serialization retry if another transaction reserved this asset after
        # our snapshot; a lock-only parent would leave its child search stale.
        for vessel in self:
            super(Vessel, vessel).write({'reservation_revision': vessel.reservation_revision + 1})

    def _history_tracked_fields(self):
        return {'owner_id', 'operator_id', 'technical_manager_id', 'commercial_manager_id',
                'flag_id', 'operational_state'}

    def write(self, vals):
        if 'reservation_revision' in vals:
            raise AccessError(_('Reservation revision is system-controlled.'))
        tracked = self._history_tracked_fields()
        if tracked & vals.keys():
            self.check_access('write')
            self.lock_for_update()
            for vessel in self:
                previous = {field: vessel[field].id if field.endswith('_id') else vessel[field]
                            for field in tracked}
                if any(previous[key] != vals[key] for key in tracked & vals.keys()):
                    self.env['mg.vessel.history']._record_snapshot(vessel, previous)
        if 'company_id' in vals and any(record.company_id.id != vals['company_id'] for record in self):
            raise UserError(_('Archive and recreate a vessel to change its company.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_used(self):
        if any(record.history_ids or record.certificate_ids or record.crew_assignment_ids
               or record.equipment_ids for record in self):
            raise UserError(_('Archive vessels with history, certificates, crew or equipment.'))

    def action_certificates(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Vessel Certificates'),
                'res_model': 'mg.vessel.certificate', 'view_mode': 'list,form',
                'domain': [('vessel_id', '=', self.id)],
                'context': {'default_vessel_id': self.id, 'default_company_id': self.company_id.id}}

    def _readiness_errors(self, start, end):
        self.ensure_one()
        self.check_access('read')
        start, end = fields.Datetime.to_datetime(start).date(), fields.Datetime.to_datetime(end).date()
        errors = []
        if self.operational_state != 'available':
            errors.append(_('Vessel must be available.'))
        valid = self.certificate_ids.filtered(lambda c: c.valid_from <= start and c.valid_until >= end)
        missing = self.vessel_type_id.certificate_type_ids - valid.mapped('certificate_type_id')
        if missing:
            errors.append(_('Missing certificates valid for the full voyage: %s', ', '.join(missing.mapped('name'))))
        crew = self.crew_assignment_ids.filtered(lambda c: c.date_start <= start and
                                                 (not c.date_end or c.date_end >= end))
        if len(crew) < self.vessel_type_id.minimum_crew:
            errors.append(_('Configured minimum crew is not met.'))
        if self.vessel_type_id.block_critical_maintenance:
            if not self.env['maintenance.equipment'].has_access('read') or not self.env['maintenance.request'].has_access('read'):
                errors.append(_('Maintenance read access is required to verify critical equipment readiness.'))
                return errors
            critical = self.equipment_ids.filtered('mg_critical')
            if self.env['maintenance.request'].search_count([
                ('equipment_id', 'in', critical.ids), ('stage_id.done', '=', False), ('archive', '=', False),
            ]):
                errors.append(_('Critical equipment has open maintenance requests.'))
        return errors


class VesselHistory(models.Model):
    _name = 'mg.vessel.history'
    _description = 'Immutable Vessel Operating History'
    _inherit = 'mg.company.mixin'
    _order = 'recorded_at desc, id desc'
    _check_company_auto = True
    vessel_id = fields.Many2one('mg.vessel', required=True, ondelete='restrict', check_company=True)
    recorded_at = fields.Datetime(required=True, default=fields.Datetime.now)
    user_id = fields.Many2one('res.users', required=True, default=lambda self: self.env.user)
    owner_id = fields.Many2one('res.partner')
    operator_id = fields.Many2one('res.partner')
    technical_manager_id = fields.Many2one('res.partner')
    commercial_manager_id = fields.Many2one('res.partner')
    flag_id = fields.Many2one('res.country')
    operational_state = fields.Char()

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_('Vessel history is generated by the system.'))

    def _record_snapshot(self, vessel, values):
        values = dict(values, vessel_id=vessel.id, company_id=vessel.company_id.id,
                      user_id=self.env.uid, recorded_at=fields.Datetime.now())
        return super().create([values])

    def write(self, vals):
        raise AccessError(_('Vessel history cannot be modified.'))

    def unlink(self):
        raise AccessError(_('Vessel history cannot be deleted.'))


class VesselCertificate(models.Model):
    _name = 'mg.vessel.certificate'
    _description = 'Vessel Certificate'
    _inherit = ['mg.company.mixin', 'mail.thread', 'mail.activity.mixin']
    _check_company_auto = True
    _rec_name = 'reference'
    vessel_id = fields.Many2one('mg.vessel', required=True, ondelete='restrict', check_company=True)
    certificate_type_id = fields.Many2one('mg.marine.certificate.type', required=True, check_company=True, ondelete='restrict')
    reference = fields.Char(required=True, tracking=True)
    issuer_id = fields.Many2one('res.partner', check_company=True)
    valid_from = fields.Date(required=True, tracking=True)
    valid_until = fields.Date(required=True, tracking=True)
    attachment_ids = fields.Many2many('ir.attachment', string='Evidence')
    _reference_unique = models.Constraint('UNIQUE(vessel_id, certificate_type_id, reference)', 'Certificate reference already exists for this vessel and type.')

    @api.constrains('valid_from', 'valid_until')
    def _check_dates(self):
        if any(record.valid_from > record.valid_until for record in self):
            raise ValidationError(_('Certificate validity dates are reversed.'))


class VesselCrewAssignment(models.Model):
    _name = 'mg.vessel.crew.assignment'
    _description = 'Vessel Crew Assignment'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True
    vessel_id = fields.Many2one('mg.vessel', required=True, ondelete='restrict', check_company=True)
    employee_id = fields.Many2one('hr.employee', required=True, check_company=True, ondelete='restrict')
    rank_id = fields.Many2one('mg.reference.type', required=True, check_company=True,
                              domain=[('kind', '=', 'rank')], ondelete='restrict')
    date_start = fields.Date(required=True)
    date_end = fields.Date()

    @api.constrains('employee_id', 'date_start', 'date_end')
    def _check_dates_and_overlap(self):
        self.mapped('employee_id')._mg_lock_crew_assignments()
        for assignment in self:
            if assignment.date_end and assignment.date_end < assignment.date_start:
                raise ValidationError(_('Crew assignment dates are reversed.'))
            if self.search_count([
                ('id', '!=', assignment.id), ('employee_id', '=', assignment.employee_id.id),
                ('date_start', '<=', assignment.date_end or '9999-12-31'),
                '|', ('date_end', '=', False), ('date_end', '>=', assignment.date_start),
            ]):
                raise ValidationError(_('Crew member has an overlapping vessel assignment.'))


class MaintenanceEquipment(models.Model):
    _inherit = 'maintenance.equipment'
    mg_vessel_id = fields.Many2one('mg.vessel', check_company=True, ondelete='restrict', index=True)
    mg_critical = fields.Boolean(string='Marine Critical Equipment')


class HrEmployee(models.Model):
    _inherit = 'hr.employee'
    mg_marine_assignment_revision = fields.Integer(default=0, readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('mg_marine_assignment_revision'):
                raise AccessError(_('Crew assignment revision is system-controlled.'))
            vals['mg_marine_assignment_revision'] = 0
        return super().create(vals_list)

    def write(self, vals):
        if 'mg_marine_assignment_revision' in vals:
            raise AccessError(_('Crew assignment revision is system-controlled.'))
        return super().write(vals)

    def _mg_lock_crew_assignments(self):
        self.check_access('write')
        self.lock_for_update()
        for employee in self:
            super(HrEmployee, employee).write({
                'mg_marine_assignment_revision': employee.mg_marine_assignment_revision + 1})

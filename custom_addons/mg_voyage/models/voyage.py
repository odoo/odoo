from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


RESERVED_STATES = ('planned', 'pending', 'approved', 'ready', 'in_progress', 'suspended')
FROZEN_STATES = ('ready', 'in_progress', 'suspended', 'completed', 'financial_review', 'closed')


class Voyage(models.Model):
    _name = 'mg.voyage'
    _description = 'Marine Voyage'
    _inherit = 'mg.approval.mixin'
    _check_company_auto = True
    _order = 'planned_start desc, id desc'

    state = fields.Selection(selection_add=[
        ('planned', 'Planned'), ('ready', 'Ready'), ('in_progress', 'In Progress'),
        ('suspended', 'Suspended'), ('completed', 'Completed'),
        ('financial_review', 'Financial Review'), ('closed', 'Closed'),
    ], ondelete={key: 'set default' for key in (
        'planned', 'ready', 'in_progress', 'suspended', 'completed', 'financial_review', 'closed')})
    vessel_id = fields.Many2one('mg.vessel', required=True, check_company=True, ondelete='restrict', tracking=True, index=True)
    origin_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    destination_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    planned_start = fields.Datetime(required=True, tracking=True)
    planned_end = fields.Datetime(required=True, tracking=True)
    actual_start = fields.Datetime(readonly=True, copy=False)
    actual_end = fields.Datetime(readonly=True, copy=False)
    distance_nm = fields.Float(string='Distance (nautical miles)')
    analytic_account_id = fields.Many2one('account.analytic.account', check_company=True, ondelete='restrict')
    leg_ids = fields.One2many('mg.voyage.leg', 'voyage_id')
    event_ids = fields.One2many('mg.voyage.event', 'voyage_id')
    cargo_ids = fields.One2many('mg.voyage.cargo', 'voyage_id')
    noon_report_ids = fields.One2many('mg.voyage.noon.report', 'voyage_id')
    readiness_errors = fields.Text(compute='_compute_readiness_errors')
    financial_review_note = fields.Text(copy=False)
    financial_reviewer_id = fields.Many2one('res.users', readonly=True, copy=False)
    financial_reviewed_at = fields.Datetime(readonly=True, copy=False)
    close_note = fields.Text(copy=False)
    reopen_reason = fields.Text(copy=False, tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('actual_start') or vals.get('actual_end') or vals.get('financial_reviewer_id') or vals.get('financial_reviewed_at'):
                raise UserError(_('Voyage execution and review timestamps are system-controlled.'))
            vals.update({field: False for field in ('actual_start', 'actual_end', 'financial_reviewer_id', 'financial_reviewed_at')})
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('mg.voyage') or 'New'
        return super().create(vals_list)

    def _approval_submit_states(self):
        return super()._approval_submit_states() | {'planned'}

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {
            'vessel_id', 'origin_id', 'destination_id', 'planned_start', 'planned_end', 'distance_nm',
        }

    def write(self, vals):
        if any(record.state == 'closed' for record in self) and set(vals) & {
            'name', 'amount', 'currency_id', 'partner_id', 'vessel_id', 'origin_id', 'destination_id',
            'planned_start', 'planned_end', 'distance_nm', 'analytic_account_id',
            'financial_review_note', 'close_note', 'leg_ids', 'cargo_ids', 'event_ids', 'noon_report_ids',
        }:
            raise UserError(_('Reopen the voyage before changing closed business data.'))
        if {'actual_start', 'actual_end', 'financial_reviewer_id', 'financial_reviewed_at'} & vals.keys():
            raise UserError(_('Voyage execution and review timestamps are system-controlled.'))
        if self._approval_material_fields() & vals.keys() and any(r.state in FROZEN_STATES for r in self):
            raise UserError(_('Suspend and return the voyage for replanning before changing approved operating terms.'))
        return super().write(vals)

    @api.constrains('planned_start', 'planned_end', 'vessel_id', 'state', 'distance_nm')
    def _check_schedule(self):
        self.mapped('vessel_id')._lock_reservations()
        for voyage in self:
            if voyage.planned_start >= voyage.planned_end:
                raise ValidationError(_('Voyage planned end must follow its start.'))
            if voyage.distance_nm < 0:
                raise ValidationError(_('Distance cannot be negative.'))
            if voyage.state in RESERVED_STATES and self.search_count([
                ('id', '!=', voyage.id), ('vessel_id', '=', voyage.vessel_id.id),
                ('state', 'in', RESERVED_STATES),
                ('planned_start', '<', voyage.planned_end), ('planned_end', '>', voyage.planned_start),
            ]):
                raise ValidationError(_('This vessel already has an overlapping reserved voyage.'))

    def _compute_readiness_errors(self):
        for voyage in self:
            voyage.readiness_errors = '\n'.join(voyage._readiness_errors())

    def _readiness_errors(self):
        self.ensure_one()
        if not self.vessel_id or not self.planned_start or not self.planned_end:
            return [_('Complete the vessel and schedule first.')]
        errors = self.vessel_id._readiness_errors(self.planned_start, self.planned_end)
        if not self.leg_ids:
            errors.append(_('At least one voyage leg is required.'))
        if not self.cargo_ids:
            errors.append(_('At least one cargo allocation is required.'))
        if self.vessel_id.dwt and sum(self.cargo_ids.mapped('weight_tonnes')) > self.vessel_id.dwt:
            errors.append(_('Cargo weight exceeds vessel deadweight.'))
        return errors

    def action_plan(self):
        self._transition('planned', {'draft'})
        return True

    def action_ready(self):
        for voyage in self:
            voyage._require_approved()
            voyage.vessel_id.lock_for_update()
            errors = voyage._readiness_errors()
            if errors:
                raise UserError('\n'.join(errors))
        self._transition('ready', {'approved'})
        return True

    def action_start(self):
        for voyage in self:
            voyage._require_approved()
            voyage.vessel_id.lock_for_update()
            errors = voyage._readiness_errors()
            if errors:
                raise UserError('\n'.join(errors))
        self._transition('in_progress', {'ready'})
        # Public write deliberately rejects these fields; this server-side method
        # writes after state/access checks through the parent implementation.
        super(Voyage, self).write({'actual_start': fields.Datetime.now()})
        return True

    def action_suspend(self):
        self._transition('suspended', {'in_progress'})
        return True

    def action_resume(self):
        self._require_approved()
        self._transition('in_progress', {'suspended'})
        return True

    def action_replan(self):
        self._transition('draft', {'suspended', 'planned', 'approved', 'ready'})
        return True

    def action_complete(self):
        self._require_approved()
        self._transition('completed', {'in_progress'})
        super(Voyage, self).write({'actual_end': fields.Datetime.now()})
        return True

    def action_financial_review(self):
        self._transition('financial_review', {'completed'})
        return True

    def action_close(self):
        if not self.env.user.has_group('mg_logistics_core.group_logistics_manager'):
            raise UserError(_('Only a logistics manager can close a voyage.'))
        if any(not record.financial_review_note or not record.close_note for record in self):
            raise UserError(_('Financial review and closure notes are required.'))
        self._transition('closed', {'financial_review'})
        super(Voyage, self).write({'financial_reviewer_id': self.env.uid,
                                   'financial_reviewed_at': fields.Datetime.now()})
        return True

    def action_reopen(self):
        if not self.env.user.has_group('mg_logistics_core.group_logistics_manager'):
            raise UserError(_('Only a logistics manager can reopen a voyage.'))
        if any(not record.reopen_reason for record in self):
            raise UserError(_('A reason for reopening is required.'))
        self._transition('financial_review', {'closed'})
        for record in self:
            record._log_event('voyage_reopened', record.reopen_reason)
        super(Voyage, self).write({'financial_reviewer_id': False, 'financial_reviewed_at': False})
        return True

    def action_cancel(self):
        if any(record.state in ('in_progress', 'completed', 'financial_review', 'closed', 'suspended') for record in self):
            raise UserError(_('An executed voyage cannot be cancelled. Suspend it for operational review.'))
        self._transition('cancelled', {'draft', 'planned', 'pending', 'approved', 'ready', 'rejected'})
        return True

    @api.ondelete(at_uninstall=False)
    def _unlink_except_draft(self):
        if any(record.state != 'draft' for record in self):
            raise UserError(_('Only draft voyages may be deleted.'))


class VoyageChildMixin(models.AbstractModel):
    _name = 'mg.voyage.child.mixin'
    _description = 'Voyage Operation Child'
    _inherit = 'mg.company.mixin'
    _mg_configuration = False
    voyage_id = fields.Many2one('mg.voyage', required=True, ondelete='cascade', check_company=True, index=True)

    def _mg_configuration_fields(self):
        # None preserves the original all-fields configuration behavior.
        return None

    def _mg_touches_configuration(self, values=None):
        names = self._mg_configuration_fields()
        return self._mg_configuration and (values is None or names is None or bool(set(values) & names))

    def _check_editable(self, values=None):
        if self._mg_touches_configuration(values) and any(record.voyage_id.state not in ('draft', 'planned', 'rejected') for record in self):
            raise UserError(_('Return the voyage to draft before changing cargo or legs.'))
        if any(record.voyage_id.state in ('closed', 'financial_review') for record in self):
            raise UserError(_('Closed and financially reviewed voyages cannot be modified.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault('voyage_id', self.default_get(['voyage_id']).get('voyage_id'))
            voyage = self.env['mg.voyage'].browse(vals.get('voyage_id'))
            if not voyage:
                raise ValidationError(_('A voyage is required.'))
            voyage.check_access('write')
            if self._mg_configuration and voyage.state not in ('draft', 'planned', 'rejected'):
                raise UserError(_('Return the voyage to draft before changing cargo or legs.'))
            if voyage.state in ('closed', 'financial_review'):
                raise UserError(_('This voyage is locked.'))
            vals.setdefault('company_id', voyage.company_id.id)
        return super().create(vals_list)

    def write(self, vals):
        self._check_editable(vals)
        if 'voyage_id' in vals:
            raise UserError(_('Reassigning voyage records is not allowed.'))
        return super().write(vals)

    def unlink(self):
        self._check_editable()
        return super().unlink()


class VoyageLeg(models.Model):
    _name = 'mg.voyage.leg'
    _description = 'Voyage Leg'
    _mg_configuration = True
    _inherit = 'mg.voyage.child.mixin'
    _check_company_auto = True
    _order = 'sequence, id'
    sequence = fields.Integer(default=10)
    origin_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    destination_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    planned_start = fields.Datetime(required=True)
    planned_end = fields.Datetime(required=True)
    distance_nm = fields.Float(string='Distance (nautical miles)')

    @api.constrains('planned_start', 'planned_end', 'distance_nm')
    def _check_schedule(self):
        for leg in self:
            if leg.planned_start >= leg.planned_end or leg.distance_nm < 0:
                raise ValidationError(_('Leg dates or distance are invalid.'))
            if leg.planned_start < leg.voyage_id.planned_start or leg.planned_end > leg.voyage_id.planned_end:
                raise ValidationError(_('Leg must be inside the voyage schedule.'))


class VoyageEvent(models.Model):
    _name = 'mg.voyage.event'
    _description = 'Voyage Operational Event'
    _inherit = 'mg.voyage.child.mixin'
    _check_company_auto = True
    _order = 'occurred_at, id'
    name = fields.Char(required=True)
    occurred_at = fields.Datetime(required=True, default=fields.Datetime.now)
    location_id = fields.Many2one('mg.location', check_company=True, ondelete='restrict')
    event_type = fields.Selection([
        ('arrival', 'Arrival'), ('departure', 'Departure'), ('nor', 'Notice of Readiness'),
        ('loading', 'Loading'), ('discharge', 'Discharge'), ('delay', 'Delay'), ('other', 'Other'),
    ], required=True)
    note = fields.Text()


class VoyageCargo(models.Model):
    _name = 'mg.voyage.cargo'
    _description = 'Voyage Cargo Allocation'
    _mg_configuration = True
    _inherit = 'mg.voyage.child.mixin'
    _check_company_auto = True
    shipment_id = fields.Many2one('mg.shipment', required=True, check_company=True, ondelete='restrict')
    description = fields.Char(required=True)
    weight_tonnes = fields.Float(required=True)
    volume_m3 = fields.Float()

    @api.constrains('weight_tonnes', 'volume_m3')
    def _check_quantities(self):
        if any(record.weight_tonnes <= 0 or record.volume_m3 < 0 for record in self):
            raise ValidationError(_('Cargo weight must be positive and volume cannot be negative.'))


class VoyageNoonReport(models.Model):
    _name = 'mg.voyage.noon.report'
    _description = 'Voyage Daily Noon Report'
    _inherit = 'mg.voyage.child.mixin'
    _check_company_auto = True
    _order = 'reported_at desc'
    reported_at = fields.Datetime(required=True, default=fields.Datetime.now)
    latitude = fields.Float()
    longitude = fields.Float()
    sailing_hours = fields.Float()
    distance_nm = fields.Float()
    fuel_consumed_tonnes = fields.Float(help='Operational report only; creates no stock move or accounting cost.')
    remarks = fields.Text()
    _time_unique = models.Constraint('UNIQUE(voyage_id, reported_at)', 'A report already exists at this time for this voyage.')

    @api.constrains('latitude', 'longitude', 'sailing_hours', 'distance_nm', 'fuel_consumed_tonnes')
    def _check_values(self):
        for report in self:
            if not -90 <= report.latitude <= 90 or not -180 <= report.longitude <= 180:
                raise ValidationError(_('Geographical coordinates are invalid.'))
            if not 0 <= report.sailing_hours <= 24 or report.distance_nm < 0 or report.fuel_consumed_tonnes < 0:
                raise ValidationError(_('Daily report values are invalid.'))

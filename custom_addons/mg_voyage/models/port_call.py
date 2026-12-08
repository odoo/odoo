"""SP05 increment 02: planned port calls with independently controlled clocks."""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

PLAN_STATES = ('draft', 'planned', 'rejected')
CLOCK_FIELDS = {'actual_arrival', 'actual_departure', 'arrival_actor_id', 'departure_actor_id', 'call_state'}


class Voyage(models.Model):
    _inherit = 'mg.voyage'

    port_call_ids = fields.One2many('mg.voyage.port.call', 'voyage_id', copy=False)

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'port_call_ids'}

    def _approval_child_fields(self, field_name):
        if field_name == 'port_call_ids':
            return {'sequence', 'port_id', 'planned_arrival', 'planned_departure', 'company_id'}
        return super()._approval_child_fields(field_name)

    def _approval_material_payload(self):
        payload = super()._approval_material_payload()
        # Existing approved voyages without port calls retain the previous payload.
        if not payload.get('port_call_ids'):
            payload.pop('port_call_ids', None)
        return payload

    @api.constrains('planned_start', 'planned_end', 'port_call_ids')
    def _sp05_check_port_schedule(self):
        for voyage in self:
            previous = False
            for call in voyage.port_call_ids.sorted(lambda rec: (rec.sequence, rec.id)):
                if not (voyage.planned_start <= call.planned_arrival <= call.planned_departure <= voyage.planned_end):
                    raise ValidationError(_('Planned port clocks must be ordered and inside the voyage schedule.'))
                if previous and previous > call.planned_arrival:
                    raise ValidationError(_('Planned port calls must not overlap in itinerary order.'))
                previous = call.planned_departure


class VoyagePortCall(models.Model):
    _name = 'mg.voyage.port.call'
    _description = 'Voyage Port Call'
    _inherit = 'mg.voyage.child.mixin'
    _check_company_auto = True
    _order = 'sequence, id'
    _rec_name = 'port_id'

    sequence = fields.Integer(required=True, default=10)
    port_id = fields.Many2one('mg.location', required=True, check_company=True, ondelete='restrict')
    planned_arrival = fields.Datetime(string='Planned ETA', required=True)
    planned_departure = fields.Datetime(string='Planned ETD', required=True)
    actual_arrival = fields.Datetime(string='ATA', readonly=True, copy=False)
    actual_departure = fields.Datetime(string='ATD', readonly=True, copy=False)
    arrival_actor_id = fields.Many2one('res.users', readonly=True, copy=False, ondelete='restrict')
    departure_actor_id = fields.Many2one('res.users', readonly=True, copy=False, ondelete='restrict')
    call_state = fields.Selection([('planned', 'Planned'), ('arrived', 'Arrived'), ('departed', 'Departed')],
                                  compute='_compute_call_state')
    _sequence_unique = models.Constraint('UNIQUE(voyage_id, sequence)', 'Port call sequence must be unique for a voyage.')

    @api.depends('actual_arrival', 'actual_departure')
    def _compute_call_state(self):
        for call in self:
            call.call_state = 'departed' if call.actual_departure else 'arrived' if call.actual_arrival else 'planned'

    def _check_plan_edit(self):
        self.check_access('write')
        parents = self.mapped('voyage_id')
        parents.check_access('write')
        parents._approval_touch_content()
        if any(call.voyage_id.state not in PLAN_STATES or call.actual_arrival or call.actual_departure for call in self):
            raise UserError(_('Only unexecuted port calls on a planning voyage may be changed.'))

    @api.model_create_multi
    def create(self, vals_list):
        parents = self.env['mg.voyage']
        defaults = self.default_get(['voyage_id'])
        for vals in vals_list:
            if CLOCK_FIELDS & vals.keys():
                raise AccessError(_('Actual port clocks are server-controlled.'))
            vals.setdefault('voyage_id', defaults.get('voyage_id'))
            parent = self.env['mg.voyage'].browse(vals['voyage_id']).exists()
            if not parent:
                raise ValidationError(_('A voyage is required.'))
            parent.check_access('write')
            parents |= parent
            vals.update(actual_arrival=False, actual_departure=False,
                        arrival_actor_id=False, departure_actor_id=False)
        parents._approval_touch_content()
        if any(parent.state not in PLAN_STATES for parent in parents):
            raise UserError(_('Port calls can only be added during voyage planning.'))
        records = super().create(vals_list)
        parents._sp05_check_port_schedule()
        return records

    @api.constrains('sequence', 'port_id', 'company_id', 'voyage_id', 'planned_arrival', 'planned_departure')
    def _check_port_call(self):
        for call in self:
            if call.sequence <= 0 or call.company_id != call.voyage_id.company_id:
                raise ValidationError(_('Port call sequence must be positive and the company must match the voyage.'))
        self.mapped('voyage_id')._sp05_check_port_schedule()

    def write(self, vals):
        if CLOCK_FIELDS & vals.keys() or 'voyage_id' in vals or 'company_id' in vals:
            raise AccessError(_('Actual clocks and port call ownership cannot be edited directly.'))
        self._check_plan_edit()
        result = super().write(vals)
        self.mapped('voyage_id')._sp05_check_port_schedule()
        return result

    def unlink(self):
        self._check_plan_edit()
        return super().unlink()

    def _record_clock(self, departure=False):
        self.ensure_one()
        self.check_access('write')
        voyage = self.voyage_id
        voyage.check_access('write')
        # Consistent parent then child locking, without changing the approved plan.
        voyage.lock_for_update()
        self.lock_for_update()
        if voyage.state != 'in_progress':
            raise UserError(_('Record port clocks only on a voyage in progress.'))
        voyage._require_approved()
        now = fields.Datetime.now()
        if departure:
            if not self.actual_arrival or self.actual_departure or now < self.actual_arrival:
                raise UserError(_('Record arrival first; departure may only be recorded once.'))
            vals = {'actual_departure': now, 'departure_actor_id': self.env.uid}
        else:
            if self.actual_arrival or self.actual_departure:
                raise UserError(_('Arrival may only be recorded once.'))
            if any(not call.actual_departure for call in voyage.port_call_ids if call.sequence < self.sequence):
                raise UserError(_('Complete earlier port calls before recording arrival.'))
            vals = {'actual_arrival': now, 'arrival_actor_id': self.env.uid}
        # Private typed server path, not a context flag. Standard ACL/rules remain in force.
        return super(VoyagePortCall, self).write(vals)

    def action_arrive(self):
        return self._record_clock()

    def action_depart(self):
        return self._record_clock(departure=True)

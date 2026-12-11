"""Planned itinerary and separately authorized factual sailing/port execution.

Planning fields remain approval material. Server-recorded execution timestamps
are private action outputs and never rewrite the approved itinerary or financial
exposure. No action here creates a stock move, invoice or journal entry.
"""
from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


LEG_PLAN = frozenset({
    'voyage_id', 'company_id', 'sequence', 'origin_id', 'destination_id',
    'planned_start', 'planned_end', 'distance_nm',
})
PORT_PLAN = frozenset({
    'voyage_id', 'company_id', 'sequence', 'port_id', 'planned_start',
    'planned_end', 'agent_id', 'terminal_name',
})
LEG_ACTUAL = frozenset({'actual_start', 'actual_end'})
PORT_ACTUAL = frozenset({'actual_arrival', 'actual_departure'})
LOCKED_VOYAGE_STATES = ('closed', 'financial_review')


def _prepare_execution_defaults(model, vals_list, actual_fields):
    """Untrusted context cannot create fictitious completed operations."""
    parents = model.env['mg.voyage']
    defaults = model.default_get(['voyage_id'])
    for values in vals_list:
        if values.get('state', 'planned') != 'planned' or actual_fields & values.keys():
            raise AccessError(_('Create planned operations; record execution through authorized actions.'))
        values.update(state='planned', **{name: False for name in actual_fields})
        parent_id = values.get('voyage_id', defaults.get('voyage_id'))
        if parent_id:
            if type(parent_id) is not int or parent_id <= 0:
                raise ValidationError(_('Select a valid source voyage identifier.'))
            parents |= model.env['mg.voyage'].browse(parent_id)
    if parents:
        parents._mg_touch_operations()
    protected = {'default_' + name for name in actual_fields | {'state'}}
    return {key: value for key, value in model.env.context.items() if key not in protected}


def _authorize_operation_write(records):
    records.check_access('write')
    parents = records.voyage_id
    parents._mg_touch_operations()
    records.lock_for_update()
    if any(voyage.state in LOCKED_VOYAGE_STATES for voyage in parents):
        raise UserError(_('Financially reviewed and closed voyages cannot acquire operation changes.'))


def _check_link_targets(model, vals_list, bindings, creating=False):
    """Resolve supplied destinations as the actual actor, before binding them."""
    defaults = model.default_get(list(bindings)) if creating else {}
    for field, target_model in bindings.items():
        target_ids = set()
        for values in vals_list:
            identifier = values.get(field, defaults.get(field))
            if identifier is False or identifier is None:
                continue
            if type(identifier) is not int or identifier <= 0:
                raise ValidationError(_('Select a valid linked operation or business partner identifier.'))
            target_ids.add(identifier)
        if target_ids:
            model.env[target_model].browse(target_ids).check_access('read')


class VoyageLeg(models.Model):
    _inherit = 'mg.voyage.leg'

    state = fields.Selection([
        ('planned', 'Planned'), ('sailing', 'Sailing'),
        ('completed', 'Completed'), ('cancelled', 'Cancelled'),
    ], required=True, default='planned', readonly=True, copy=False, index=True)
    actual_start = fields.Datetime(readonly=True, copy=False)
    actual_end = fields.Datetime(readonly=True, copy=False)

    def _mg_configuration_fields(self):
        return set(LEG_PLAN)

    @api.model_create_multi
    def create(self, vals_list):
        context = _prepare_execution_defaults(self, vals_list, LEG_ACTUAL)
        return super(VoyageLeg, self.with_context(context)).create(vals_list)

    def write(self, vals):
        if (LEG_ACTUAL | {'state'}) & vals.keys():
            raise AccessError(_('Leg execution state and timestamps are controlled by authorized actions.'))
        if LEG_PLAN & vals.keys() and any(leg.state != 'planned' for leg in self):
            raise UserError(_('Keep executed or cancelled leg plans as history; create a replacement planned leg.'))
        _authorize_operation_write(self)
        return super().write(vals)

    def unlink(self):
        self.check_access('unlink')
        self.voyage_id._mg_touch_operations()
        if any(leg.state != 'planned' for leg in self):
            raise UserError(_('Executed and cancelled legs must remain in operational history.'))
        return super().unlink()

    @api.constrains('planned_start', 'planned_end', 'distance_nm', 'voyage_id', 'company_id')
    def _check_schedule(self):
        live = self.filtered(lambda leg: leg.state != 'cancelled')
        if not live:
            return
        live.voyage_id.lock_for_update()
        super(VoyageLeg, live)._check_schedule()
        for leg in live:
            if not isfinite(leg.distance_nm):
                raise ValidationError(_('Leg distance must be finite.'))
            # Fixed parent/company/time existence only. Hidden competing rows
            # must not disappear from a physical itinerary validation.
            if self.sudo().search_count([
                ('id', '!=', leg.id), ('voyage_id', '=', leg.voyage_id.id),
                ('company_id', '=', leg.company_id.id), ('state', '!=', 'cancelled'),
                ('planned_start', '<', leg.planned_end), ('planned_end', '>', leg.planned_start),
            ], limit=1):
                raise ValidationError(_('Planned sailing legs of one voyage cannot overlap.'))

    @api.constrains('actual_start', 'actual_end')
    def _check_actual_chronology(self):
        if any(leg.actual_end and (not leg.actual_start or leg.actual_end < leg.actual_start) for leg in self):
            raise ValidationError(_('Leg completion cannot precede its actual start.'))

    def _mg_apply_execution(self, target):
        _authorize_operation_write(self)
        now = fields.Datetime.now()
        if target == 'sailing' and len(self.voyage_id) != len(self):
            raise UserError(_('Only one sailing leg can be started per voyage at a time.'))
        for leg in self:
            if target == 'sailing':
                if leg.state != 'planned' or leg.voyage_id.state != 'in_progress':
                    raise UserError(_('Start a planned leg only while its voyage is in progress.'))
                if self.sudo().search_count([
                    ('id', '!=', leg.id), ('voyage_id', '=', leg.voyage_id.id),
                    ('company_id', '=', leg.company_id.id), ('state', '=', 'sailing'),
                ], limit=1):
                    raise UserError(_('Complete the current sailing leg before starting another.'))
                values = {'state': target, 'actual_start': now}
            elif target == 'completed':
                if leg.state != 'sailing' or leg.voyage_id.state not in ('in_progress', 'suspended'):
                    raise UserError(_('Complete a sailing leg while its voyage is operating or suspended.'))
                values = {'state': target, 'actual_end': now}
            elif target == 'cancelled':
                if leg.state != 'planned':
                    raise UserError(_('Only a leg without execution may be cancelled.'))
                values = {'state': target}
            else:
                raise ValidationError(_('Unsupported leg execution transition.'))
            # Typed server-private write skips only this public input guard.
            # Original actor access and the shared parent revision were checked.
        if self:
            super(VoyageLeg, self).write(values)
        for leg in self:
            leg._log_event('voyage_leg_' + target, 'Voyage %s; leg %s' % (leg.voyage_id.id, leg.id))
        return True

    def action_start(self):
        return self._mg_apply_execution('sailing')

    def action_complete(self):
        return self._mg_apply_execution('completed')

    def action_cancel(self):
        return self._mg_apply_execution('cancelled')


class VoyagePortCall(models.Model):
    _name = 'mg.voyage.port.call'
    _inherit = 'mg.voyage.child.mixin'
    _description = 'Voyage Port Call'
    _rec_name = 'port_id'
    _order = 'sequence, planned_start, id'
    _check_company_auto = True
    _mg_configuration = True

    port_id = fields.Many2one('mg.location', required=True, check_company=True,
        ondelete='restrict', domain=[('kind', 'in', ('port', 'terminal'))], index=True)
    sequence = fields.Integer(default=10)
    planned_start = fields.Datetime(string='Planned Arrival (ETA)', required=True)
    planned_end = fields.Datetime(string='Planned Departure (ETD)', required=True)
    actual_arrival = fields.Datetime(string='Actual Arrival (ATA)', readonly=True, copy=False)
    actual_departure = fields.Datetime(string='Actual Departure (ATD)', readonly=True, copy=False)
    state = fields.Selection([
        ('planned', 'Planned'), ('arrived', 'Arrived'),
        ('departed', 'Departed'), ('cancelled', 'Cancelled'),
    ], required=True, default='planned', readonly=True, copy=False, index=True)
    agent_id = fields.Many2one('res.partner', string='Appointed Agent', check_company=True,
        ondelete='restrict')
    terminal_name = fields.Char()
    notes = fields.Text()

    def _mg_configuration_fields(self):
        return set(PORT_PLAN)

    @api.model_create_multi
    def create(self, vals_list):
        _check_link_targets(self, vals_list, {'port_id': 'mg.location', 'agent_id': 'res.partner'}, creating=True)
        context = _prepare_execution_defaults(self, vals_list, PORT_ACTUAL)
        return super(VoyagePortCall, self.with_context(context)).create(vals_list)

    def write(self, vals):
        if (PORT_ACTUAL | {'state'}) & vals.keys():
            raise AccessError(_('Port execution state and timestamps are controlled by authorized actions.'))
        if PORT_PLAN & vals.keys() and any(call.state != 'planned' for call in self):
            raise UserError(_('Keep arrived or cancelled port plans as history; create a replacement planned visit.'))
        _check_link_targets(self, [vals], {'port_id': 'mg.location', 'agent_id': 'res.partner'})
        _authorize_operation_write(self)
        return super().write(vals)

    def unlink(self):
        self.check_access('unlink')
        self.voyage_id._mg_touch_operations()
        if any(call.state != 'planned' for call in self):
            raise UserError(_('Arrived, departed and cancelled visits must remain in operational history.'))
        return super().unlink()

    @api.constrains('port_id', 'planned_start', 'planned_end', 'voyage_id', 'company_id')
    def _check_port_schedule(self):
        self.voyage_id.lock_for_update()
        for call in self:
            if call.port_id.kind not in ('port', 'terminal'):
                raise ValidationError(_('A port call must select a port or terminal location.'))
            if call.state == 'cancelled':
                continue
            if call.planned_start >= call.planned_end:
                raise ValidationError(_('Port departure must follow its planned arrival.'))
            if call.planned_start < call.voyage_id.planned_start or call.planned_end > call.voyage_id.planned_end:
                raise ValidationError(_('A planned port visit must fit within the voyage schedule.'))
            # Narrow ID-only exclusion, under the already locked source voyage.
            if self.sudo().search_count([
                ('id', '!=', call.id), ('voyage_id', '=', call.voyage_id.id),
                ('company_id', '=', call.company_id.id), ('state', '!=', 'cancelled'),
                ('planned_start', '<', call.planned_end), ('planned_end', '>', call.planned_start),
            ], limit=1):
                raise ValidationError(_('Planned port calls of one voyage cannot overlap.'))

    @api.constrains('actual_arrival', 'actual_departure')
    def _check_actual_chronology(self):
        if any(call.actual_departure and (not call.actual_arrival or call.actual_departure < call.actual_arrival) for call in self):
            raise ValidationError(_('Port departure cannot precede actual arrival.'))

    def _mg_apply_execution(self, target):
        _authorize_operation_write(self)
        now = fields.Datetime.now()
        if target == 'arrived' and len(self.voyage_id) != len(self):
            raise UserError(_('Only one port arrival can be recorded per voyage at a time.'))
        for call in self:
            if target == 'arrived':
                if call.state != 'planned' or call.voyage_id.state != 'in_progress':
                    raise UserError(_('Record arrival only for a planned call of an operating voyage.'))
                if self.sudo().search_count([
                    ('id', '!=', call.id), ('voyage_id', '=', call.voyage_id.id),
                    ('company_id', '=', call.company_id.id), ('state', '=', 'arrived'),
                ], limit=1):
                    raise UserError(_('Record departure from the current port before arriving at another.'))
                values = {'state': target, 'actual_arrival': now}
            elif target == 'departed':
                if call.state != 'arrived' or call.voyage_id.state not in ('in_progress', 'suspended'):
                    raise UserError(_('Record departure from an arrived call while its voyage is operating or suspended.'))
                values = {'state': target, 'actual_departure': now}
            elif target == 'cancelled':
                if call.state != 'planned':
                    raise UserError(_('Only a port call without arrival may be cancelled.'))
                values = {'state': target}
            else:
                raise ValidationError(_('Unsupported port execution transition.'))
        if self:
            super(VoyagePortCall, self).write(values)
        for call in self:
            call._log_event('voyage_port_' + target, 'Voyage %s; port call %s' % (call.voyage_id.id, call.id))
        return True

    def action_arrive(self):
        return self._mg_apply_execution('arrived')

    def action_depart(self):
        return self._mg_apply_execution('departed')

    def action_cancel(self):
        return self._mg_apply_execution('cancelled')


class VoyageEvent(models.Model):
    _inherit = 'mg.voyage.event'

    port_call_id = fields.Many2one('mg.voyage.port.call', check_company=True, ondelete='restrict')
    leg_id = fields.Many2one('mg.voyage.leg', check_company=True, ondelete='restrict')

    @api.model_create_multi
    def create(self, vals_list):
        _check_link_targets(self, vals_list, {
            'port_call_id': 'mg.voyage.port.call', 'leg_id': 'mg.voyage.leg'}, creating=True)
        return super().create(vals_list)

    def write(self, vals):
        _check_link_targets(self, [vals], {'port_call_id': 'mg.voyage.port.call', 'leg_id': 'mg.voyage.leg'})
        return super().write(vals)

    @api.constrains('voyage_id', 'port_call_id', 'leg_id', 'company_id')
    def _check_operation_links(self):
        for event in self:
            if ((event.port_call_id and event.port_call_id.voyage_id != event.voyage_id)
                    or (event.leg_id and event.leg_id.voyage_id != event.voyage_id)):
                raise ValidationError(_('An event port call and sailing leg must belong to its own voyage.'))

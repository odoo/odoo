"""Filed port-service facts reuse voyage events; no financial approval blocks reporting."""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from .agency import target

KINDS = [('arrival_notice', 'Arrival Notification'), ('nor', 'Notice of Readiness'),
    ('sof', 'Statement of Facts Entry'), ('clearance', 'Port Clearance'),
    ('pilotage', 'Pilotage'), ('towage', 'Towage'), ('berthing', 'Berthing'),
    ('cargo_handling', 'Cargo Handling'), ('service', 'Other Port Service')]


class PortEvent(models.Model):
    _inherit = 'mg.voyage.event'

    agency_event_kind = fields.Selection(KINDS, string='Filed Port Fact')
    service_end_at = fields.Datetime(string='Actual Service End')
    agency_reference = fields.Char(string='Agent / Port Reference')

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            kind = values.get('agency_event_kind', self.env.context.get('default_agency_event_kind'))
            if not kind:
                continue
            audit = {'create_uid', 'create_date', 'write_uid', 'write_date'}
            if audit & values.keys() or any('default_' + name in self.env.context for name in audit):
                raise AccessError(_('Filed port facts retain their original actor and recording clock.'))
            call = target(self.env['mg.voyage.port.call'], values.get('port_call_id', self.env.context.get('default_port_call_id')))
            if values.get('voyage_id', call.voyage_id.id) != call.voyage_id.id:
                raise ValidationError(_('A port-service fact must belong to its source voyage.'))
            if values.get('location_id', call.port_id.id) != call.port_id.id:
                raise ValidationError(_('A port-service fact must retain its source port.'))
            expected_type = 'nor' if kind == 'nor' else 'other'
            if values.get('event_type', expected_type) != expected_type:
                raise ValidationError(_('The retained voyage event classification must match its port fact.'))
            call._mg_touch_agency()
            values.update(voyage_id=call.voyage_id.id, port_call_id=call.id,
                location_id=call.port_id.id, event_type=expected_type, agency_event_kind=kind)
        return super().create(vals_list)

    @api.constrains('agency_event_kind', 'service_end_at', 'occurred_at', 'agency_reference', 'port_call_id')
    def _check_port_fact(self):
        for record in self.filtered('agency_event_kind'):
            if not record.port_call_id or not (record.agency_reference or '').strip():
                raise ValidationError(_('A filed port fact requires its actual port call and source reference.'))
            if (record.occurred_at > fields.Datetime.now()
                    or (record.service_end_at and (record.service_end_at < record.occurred_at
                        or record.service_end_at > fields.Datetime.now()))):
                raise ValidationError(_('Filed port facts require actual ordered times, not future service estimates.'))

    def write(self, vals):
        self.check_access('write'); self.lock_for_update()
        if any(self.mapped('agency_event_kind')) or vals.get('agency_event_kind'):
            raise AccessError(_('Filed port facts are immutable; append a separately referenced correction fact.'))
        return super().write(vals)

    def unlink(self):
        self.check_access('unlink'); self.lock_for_update()
        if any(self.mapped('agency_event_kind')):
            raise AccessError(_('Keep filed port-service facts as operational history.'))
        return super().unlink()


class PortCall(models.Model):
    _inherit = 'mg.voyage.port.call'

    def action_filed_port_facts(self):
        self.ensure_one(); self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Filed Port Facts and Services'),
            'res_model': 'mg.voyage.event', 'view_mode': 'list,form',
            'views': [(self.env.ref('mg_port_agency.port_event_list').id, 'list'),
                      (self.env.ref('mg_port_agency.port_event_form').id, 'form')],
            'domain': [('port_call_id', '=', self.id), ('agency_event_kind', '!=', False)],
            'context': {'default_port_call_id': self.id, 'default_voyage_id': self.voyage_id.id}}

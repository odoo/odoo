"""First SP05 increment: preserve voyage identities and extend operational reports."""
from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class Voyage(models.Model):
    _inherit = 'mg.voyage'

    voyage_type = fields.Selection([
        ('commercial', 'Commercial'), ('laden', 'Laden'),
        ('ballast', 'Ballast'), ('multiport', 'Multiport'),
        ('positioning', 'Positioning'), ('technical', 'Technical'),
        ('internal', 'Internal'),
    ], default='commercial', required=True, tracking=True,
        help='Operational classification. Existing voyages retain the commercial default; readiness policies are unchanged in this increment.')

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {'voyage_type'}


class VoyageOperationalReport(models.Model):
    _inherit = 'mg.voyage.noon.report'

    report_type = fields.Selection([
        ('noon', 'Noon'), ('departure', 'Departure'), ('arrival', 'Arrival'),
        ('in_port', 'In port'), ('loading', 'Loading'), ('discharge', 'Discharge'),
        ('bunker', 'Bunkering'), ('delay', 'Delay'), ('sea_passage', 'Sea passage'),
        ('technical', 'Technical'),
    ], default='noon', required=True, index=True)
    event_id = fields.Many2one('mg.voyage.event', string='Related operational event',
        check_company=True, ondelete='restrict', index=True, copy=False)
    port_id = fields.Many2one('mg.location', check_company=True, ondelete='restrict')
    position_recorded = fields.Boolean(help='Explicitly confirms that latitude and longitude were recorded; zero is a valid coordinate.')
    speed_knots = fields.Float()
    rob_tonnes = fields.Float(string='Fuel remaining on board (t)')
    fuel_received_tonnes = fields.Float(help='Reported quantity only; does not create inventory or accounting transactions.')
    weather_note = fields.Text()
    equipment_note = fields.Text()
    forecast_eta = fields.Datetime(help='Reported forecast only; does not modify approved voyage dates.')

    @api.constrains('report_type', 'event_id', 'voyage_id', 'reported_at', 'port_id',
                    'position_recorded', 'latitude', 'longitude', 'speed_knots',
                    'rob_tonnes', 'fuel_received_tonnes', 'forecast_eta',
                    'weather_note', 'equipment_note', 'remarks', 'sailing_hours',
                    'distance_nm', 'fuel_consumed_tonnes')
    def _sp05_validate_payload(self):
        event_types = {
            'departure': 'departure', 'arrival': 'arrival',
            'loading': 'loading', 'discharge': 'discharge', 'delay': 'delay',
        }
        for report in self:
            numeric = (report.speed_knots, report.rob_tonnes, report.fuel_received_tonnes,
                       report.latitude, report.longitude, report.sailing_hours,
                       report.distance_nm, report.fuel_consumed_tonnes)
            if not all(isfinite(value) for value in numeric):
                raise ValidationError(_('Operational report quantities must be finite.'))
            if min(report.speed_knots, report.rob_tonnes, report.fuel_received_tonnes) < 0:
                raise ValidationError(_('Speed and fuel quantities cannot be negative.'))
            event = report.event_id
            if event:
                event.check_access('read')
                if event.voyage_id != report.voyage_id or event.company_id != report.company_id:
                    raise ValidationError(_('The event must belong to the same voyage and company.'))
                if event.occurred_at > report.reported_at:
                    raise ValidationError(_('A report cannot precede its linked actual event.'))
            expected = event_types.get(report.report_type)
            if expected and (not event or event.event_type != expected):
                raise ValidationError(_('This report requires a matching voyage event.'))
            if report.forecast_eta and report.forecast_eta < report.reported_at:
                raise ValidationError(_('A forecast ETA cannot precede its report time.'))
            if report.report_type == 'in_port' and not report.port_id:
                raise ValidationError(_('An in-port report requires a port.'))
            if report.report_type == 'sea_passage' and (not report.position_recorded or not report.forecast_eta):
                raise ValidationError(_('Sea passage reports require an explicit position and forecast ETA.'))
            if report.report_type == 'bunker' and report.fuel_received_tonnes <= 0:
                raise ValidationError(_('A bunkering report requires a positive reported fuel receipt.'))
            if report.report_type == 'delay' and not (report.remarks or '').strip():
                raise ValidationError(_('A delay report requires an explanation.'))
            if report.report_type == 'technical' and not (report.equipment_note or '').strip():
                raise ValidationError(_('A technical report requires an equipment note.'))

    @api.model_create_multi
    def create(self, vals_list):
        reports = super().create(vals_list)
        # Also cover context defaults and omitted fields on RPC creation.
        reports._sp05_validate_payload()
        return reports


class VoyageEvent(models.Model):
    _inherit = 'mg.voyage.event'

    def write(self, vals):
        # Referenced clocks and event types cannot be edited in place. A future
        # explicit correction workflow will provide versioned evidence.
        if {'event_type', 'occurred_at', 'company_id', 'voyage_id'} & vals.keys():
            self.check_access('write')
            if self.env['mg.voyage.noon.report'].search_count([('event_id', 'in', self.ids)], limit=1):
                raise ValidationError(_('An event linked to a report cannot change its type, time or voyage.'))
        return super().write(vals)

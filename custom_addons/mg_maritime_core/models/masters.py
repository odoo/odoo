import re
import pytz

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class Company(models.Model):
    _inherit = 'res.company'

    mg_maritime_enabled = fields.Boolean(string='Maritime Operations Enabled')
    mg_maritime_role = fields.Selection([
        ('group_management', 'Group Management'),
        ('ship_operating', 'Ship Operating Company'),
        ('ship_management', 'Ship Management Company'),
        ('mixed', 'Combined Maritime Activities'),
    ], string='Maritime Business Role',
        help='Describes this legal entity; it does not merge company books or grant cross-company access.')


class Partner(models.Model):
    _inherit = 'res.partner'

    mg_is_vessel_owner = fields.Boolean(string='Vessel Owner')
    mg_is_maritime_operator = fields.Boolean(string='Maritime Operator')
    mg_is_technical_manager = fields.Boolean(string='Technical Manager')
    mg_is_port_agent = fields.Boolean(string='Port Agent')
    mg_is_charterer = fields.Boolean(string='Charterer')
    mg_is_crew_agency = fields.Boolean(string='Crew Agency')
    mg_is_classification_society = fields.Boolean(string='Classification Society')
    mg_is_shipyard = fields.Boolean(string='Shipyard')


class MaritimeLocation(models.Model):
    _inherit = 'mg.location'

    unlocode = fields.Char(string='UN/LOCODE', index=True, copy=False,
                           help='Five-character country/location identifier. Validation checks syntax and country prefix, not registration in a UN directory.')
    maritime_timezone = fields.Selection(lambda self: [(tz, tz) for tz in pytz.all_timezones],
                                        string='Local Maritime Timezone')
    parent_port_id = fields.Many2one('mg.location', string='Parent Port', check_company=True,
                                    ondelete='restrict', domain=[('kind', '=', 'port')])
    terminal_ids = fields.One2many('mg.location', 'parent_port_id', string='Terminals')
    maritime_restrictions = fields.Html(string='Port and Terminal Restrictions')
    _unlocode_company_unique = models.Constraint('UNIQUE(company_id, unlocode)',
        'UN/LOCODE must be unique within a company.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            code = vals.get('unlocode', self.env.context.get('default_unlocode'))
            if code:
                vals['unlocode'] = ''.join(code.upper().split())
        return super().create(vals_list)

    def write(self, vals):
        vals = dict(vals)
        if vals.get('unlocode'):
            vals['unlocode'] = ''.join(vals['unlocode'].upper().split())
        if 'company_id' in vals and any(rec.company_id.id != vals['company_id'] for rec in self):
            raise UserError(_('Archive a location and create a new record to change its company.'))
        result = super().write(vals)
        if {'kind', 'country_id', 'company_id'} & vals.keys():
            self.mapped('terminal_ids')._check_maritime_location()
        return result

    @api.constrains('unlocode', 'country_id', 'kind', 'parent_port_id', 'company_id')
    def _check_maritime_location(self):
        for location in self:
            if location.unlocode:
                if not re.fullmatch(r'[A-Z]{2}[A-Z2-9]{3}', location.unlocode):
                    raise ValidationError(_('UN/LOCODE must contain a two-letter country prefix and three location letters or digits 2–9.'))
                if location.unlocode[:2] != location.country_id.code:
                    raise ValidationError(_('UN/LOCODE country prefix must match the selected country.'))
            if location.parent_port_id:
                if location.kind != 'terminal' or location.parent_port_id.kind != 'port':
                    raise ValidationError(_('Only a terminal can be linked to a parent port.'))
                if location.parent_port_id == location:
                    raise ValidationError(_('A location cannot be its own parent port.'))
                if location.country_id != location.parent_port_id.country_id:
                    raise ValidationError(_('A terminal and its parent port must be in the same country.'))


class MaritimeReferenceType(models.Model):
    _inherit = 'mg.reference.type'

    kind = fields.Selection(selection_add=[
        ('cargo_package', 'Cargo Package Type'), ('operation_area', 'Maritime Operation Area'),
    ], ondelete={'cargo_package': 'cascade', 'operation_area': 'cascade'})
    source_reference = fields.Char(string='Reference Source')
    source_version = fields.Char(string='Source Version')
    effective_from = fields.Date(string='Effective From')
    effective_until = fields.Date(string='Effective Until')

    @api.constrains('effective_from', 'effective_until')
    def _check_reference_dates(self):
        if any(rec.effective_from and rec.effective_until and rec.effective_until < rec.effective_from
               for rec in self):
            raise ValidationError(_('Reference effective end cannot precede its start.'))

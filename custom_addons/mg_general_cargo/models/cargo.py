"""Customer cargo planning over retained shipments, lines and voyage allocations.

Cargo quantities are operational observations and plans, never company-owned
inventory or a parallel financial balance. Explicitly enabled maritime shipments
use the extra schema; upgrading an existing shipment does not classify it.
"""
from math import isfinite
import re

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


PLAN_STATES = ('draft', 'planned', 'rejected')
SHIPMENT_PLAN = frozenset({'maritime_cargo', 'notify_party_id', 'fixture_id',
    'freight_basis', 'freight_terms', 'customs_reference', 'stowage_plan_reference',
    'partner_id', 'shipper_id', 'consignee_id', 'origin_id', 'destination_id',
    'service', 'line_ids', 'reference'})
LINE_NUMBERS = ('quantity', 'gross_weight', 'volume', 'net_weight_kg', 'length_m',
    'width_m', 'height_m', 'stowage_factor')
PACKAGE_NUMBERS = ('gross_weight_kg', 'net_weight_kg', 'volume_m3',
    'length_m', 'width_m', 'height_m')
ALLOCATION_FACTS = frozenset({'tally_ids', 'survey_ids', 'has_filed_tally',
    'loaded_weight_tonnes', 'discharged_weight_tonnes', 'onboard_weight_tonnes',
    'loaded_package_count', 'discharged_package_count', 'onboard_package_count'})


def _finite_nonnegative(records, names):
    if any(not isfinite(record[name]) or record[name] < 0
           for record in records for name in names):
        raise ValidationError(_('Cargo measurements must be finite and nonnegative.'))


def _target(model, identifier, label):
    if type(identifier) is not int or identifier <= 0:
        raise ValidationError(_('Select a valid %s identifier.') % label)
    record = model.browse(identifier).exists()
    if not record:
        raise ValidationError(_('Select an existing %s.') % label)
    record.check_access('read')
    return record


def _count(value):
    """Validate pieces before Integer fields can silently truncate RPC input."""
    if value is True:
        raise ValidationError(_('Cargo package counts must be whole numbers.'))
    if value is None or value is False or value == '':
        return 0
    if type(value) is str:
        text = value.strip()
        if not text:
            return 0
        if not re.fullmatch(r'[+-]?[0-9]+', text):
            raise ValidationError(_('Cargo package counts must be whole numbers.'))
        result = int(text)
    elif type(value) is int:
        result = value
    elif type(value) is float and isfinite(value) and value.is_integer():
        result = int(value)
    else:
        raise ValidationError(_('Cargo package counts must be whole numbers.'))
    if not -(2 ** 31) <= result < 2 ** 31:
        raise ValidationError(_('Cargo package count exceeds the supported integer range.'))
    return result


def _normalise_count_input(model, values, field, creating=False):
    if field in values:
        values[field] = _count(values[field])
    elif creating and 'default_' + field in model.env.context:
        values[field] = _count(model.env.context['default_' + field])


class Shipment(models.Model):
    _inherit = 'mg.shipment'

    maritime_cargo = fields.Boolean(string='General Cargo / Breakbulk', default=False, tracking=True)
    notify_party_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    fixture_id = fields.Many2one('mg.charter.fixture', check_company=True, ondelete='restrict')
    freight_basis = fields.Char(help='Agreed freight basis; calculations remain in the commercial contract.')
    freight_terms = fields.Char()
    customs_reference = fields.Char()
    stowage_plan_reference = fields.Char(help='Reference to the authorized technical loading/stowage plan.')
    cargo_allocation_ids = fields.One2many('mg.voyage.cargo', 'shipment_id', string='Voyage Allocations')
    maritime_allocation_count = fields.Integer(compute='_compute_maritime_allocation_count')
    maritime_planning_locked = fields.Boolean(compute='_compute_maritime_planning_locked')

    @api.depends('cargo_allocation_ids')
    @api.depends_context('uid', 'company')
    def _compute_maritime_allocation_count(self):
        for shipment in self:
            shipment.maritime_allocation_count = self.env['mg.voyage.cargo'].search_count([
                ('shipment_id', '=', shipment.id)])

    def _mg_allocation_candidates(self):
        # Fixed source IDs only under elevation. Original-actor access is
        # restored before reading a candidate's voyage or business terms.
        identifiers = self.env['mg.voyage.cargo'].sudo().with_context(
            active_test=False, prefetch_fields=False).search([
                ('shipment_id', 'in', self.ids)]).ids
        return self.env['mg.voyage.cargo'].browse(identifiers)

    @api.depends('state', 'cargo_allocation_ids.voyage_id.state')
    @api.depends_context('uid', 'company')
    def _compute_maritime_planning_locked(self):
        for shipment in self:
            candidates = shipment._mg_allocation_candidates()
            try:
                candidates.check_access('read')
                candidates.voyage_id.check_access('read')
            except AccessError:
                shipment.maritime_planning_locked = True
            else:
                shipment.maritime_planning_locked = shipment.state != 'draft' or any(
                    voyage.state not in PLAN_STATES for voyage in candidates.voyage_id)

    def _mg_prepare_cargo_edit(self):
        """All source edits share the same voyage→shipment serialization order."""
        self.check_access('write')
        allocations = self._mg_allocation_candidates()
        allocations.check_access('read')
        voyages = allocations.voyage_id.sorted('id')
        voyages.check_access('write')
        voyages._mg_touch_operations()
        self.sorted('id')._lock_operations()
        if any(shipment.state != 'draft' for shipment in self):
            raise UserError(_('Cargo source terms and packages can only change in a draft shipment.'))
        if any(voyage.state not in PLAN_STATES for voyage in voyages):
            raise UserError(_('Cargo source terms are frozen by a committed voyage.'))
        self._touch_operation_revision()
        if voyages:
            voyages._approval_touch_content()
        return allocations

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            for field, model in [('notify_party_id', 'res.partner'), ('fixture_id', 'mg.charter.fixture')]:
                identifier = values.get(field, self.env.context.get('default_' + field))
                if identifier:
                    _target(self.env[model], identifier, _('cargo business source'))
        records = super().create(vals_list)
        if any(record.name == 'New' for record in records):
            raise UserError(_('Configure a shipment sequence before creating operational cargo.'))
        return records

    def write(self, vals):
        if 'name' in vals and any(shipment.name != vals['name'] for shipment in self):
            raise UserError(_('The operational shipment reference is permanent.'))
        for field, model in [('notify_party_id', 'res.partner'), ('fixture_id', 'mg.charter.fixture')]:
            if vals.get(field):
                _target(self.env[model], vals[field], _('cargo business source'))
        if SHIPMENT_PLAN & vals.keys():
            allocations = self._mg_prepare_cargo_edit()
            if vals.get('maritime_cargo') is False and allocations.filtered('shipment_line_id'):
                raise UserError(_('A shipment with detailed maritime allocations keeps its cargo classification.'))
        result = super().write(vals)
        if SHIPMENT_PLAN & vals.keys():
            self.env['mg.voyage.cargo'].search([('shipment_id', 'in', self.ids)])._mg_check_plan_limits()
        return result

    def unlink(self):
        if self.env['mg.voyage.cargo'].sudo().with_context(active_test=False).search_count([
                ('shipment_id', 'in', self.ids)]):
            raise UserError(_('Archive shipments used by voyage allocations instead of deleting them.'))
        return super().unlink()

    @api.constrains('fixture_id', 'company_id', 'maritime_cargo')
    def _check_maritime_fixture(self):
        for shipment in self:
            shipment.fixture_id.check_access('read')
            if shipment.fixture_id and shipment.fixture_id.company_id != shipment.company_id:
                raise ValidationError(_('Cargo fixture and shipment must belong to the same company.'))

    def action_cargo_allocations(self):
        self.ensure_one()
        self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Voyage Cargo Allocations'),
            'res_model': 'mg.voyage.cargo', 'view_mode': 'list,form',
            'domain': [('shipment_id', '=', self.id)],
            'context': {'default_shipment_id': self.id, 'default_company_id': self.company_id.id}}

    def action_cargo_packages(self):
        self.ensure_one()
        self.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Cargo Packages'),
            'res_model': 'mg.cargo.package', 'view_mode': 'list,form',
            'domain': [('shipment_id', '=', self.id)],
            'context': {'default_company_id': self.company_id.id}}


class ShipmentLine(models.Model):
    _inherit = 'mg.shipment.line'

    net_weight_kg = fields.Float(string='Net Weight (kg)')
    package_type_id = fields.Many2one('stock.package.type', check_company=True, ondelete='restrict')
    package_count = fields.Integer(string='Planned Packages')
    length_m = fields.Float(string='Length (m)')
    width_m = fields.Float(string='Width (m)')
    height_m = fields.Float(string='Height (m)')
    stowage_factor = fields.Float(string='Stowage Factor (m³/t)')
    handling_instructions = fields.Text()
    dg_class = fields.Char(string='Dangerous Goods Class')
    condition_notes = fields.Text()
    package_ids = fields.One2many('mg.cargo.package', 'shipment_line_id', copy=True)
    maritime_planning_locked = fields.Boolean(related='shipment_id.maritime_planning_locked')

    @api.constrains(*LINE_NUMBERS, 'package_count')
    def _check_maritime_measurements(self):
        _finite_nonnegative(self, LINE_NUMBERS)
        if any(line.quantity <= 0 or line.package_count < 0 or line.net_weight_kg > line.gross_weight for line in self):
            raise ValidationError(_('Cargo quantity must be positive; net weight and package counts must fit gross cargo.'))

    def _mg_check_package_limits(self):
        for line in self:
            packages = self.env['mg.cargo.package'].search([('shipment_line_id', '=', line.id)])
            if (sum(packages.mapped('gross_weight_kg')) > line.gross_weight + 1e-6
                    or (line.volume > 0 and sum(packages.mapped('volume_m3')) > line.volume + 1e-6)
                    or (line.shipment_id.maritime_cargo
                        and sum(packages.mapped('piece_count')) > line.package_count)):
                raise ValidationError(_('Recorded packages exceed the source cargo line quantities.'))

    @api.model_create_multi
    def create(self, vals_list):
        shipments = self.env['mg.shipment']
        for values in vals_list:
            _normalise_count_input(self, values, 'package_count', creating=True)
            identifier = values.get('shipment_id', self.env.context.get('default_shipment_id'))
            shipments |= _target(self.env['mg.shipment'], identifier, _('shipment'))
            package_type = values.get('package_type_id', self.env.context.get('default_package_type_id'))
            if package_type:
                _target(self.env['stock.package.type'], package_type, _('package type'))
        shipments._mg_prepare_cargo_edit()
        return super().create(vals_list)

    def write(self, vals):
        _normalise_count_input(self, vals, 'package_count')
        self.shipment_id._mg_prepare_cargo_edit()
        if vals.get('package_type_id'):
            _target(self.env['stock.package.type'], vals['package_type_id'], _('package type'))
        result = super().write(vals)
        self._mg_check_package_limits()
        self.env['mg.voyage.cargo'].search([('shipment_line_id', 'in', self.ids)])._mg_check_plan_limits()
        return result

    def unlink(self):
        self.shipment_id._mg_prepare_cargo_edit()
        if self.env['mg.voyage.cargo'].search_count([('shipment_line_id', 'in', self.ids)]):
            raise UserError(_('Keep cargo lines referenced by voyage allocations.'))
        return super().unlink()


class CargoPackage(models.Model):
    _name = 'mg.cargo.package'
    _description = 'Customer Cargo Package'
    _inherit = 'mg.shipment.child.mixin'
    _check_company_auto = True
    _rec_name = 'reference'
    _order = 'shipment_line_id, reference, id'

    shipment_line_id = fields.Many2one('mg.shipment.line', required=True, check_company=True,
        ondelete='cascade', index=True)
    shipment_id = fields.Many2one('mg.shipment', related='shipment_line_id.shipment_id',
        store=True, readonly=True, required=True, index=True, ondelete='cascade')
    reference = fields.Char(required=True)
    piece_count = fields.Integer(required=True, default=1)
    gross_weight_kg = fields.Float(string='Gross Weight (kg)')
    net_weight_kg = fields.Float(string='Net Weight (kg)')
    volume_m3 = fields.Float(string='Volume (m³)')
    length_m = fields.Float(string='Length (m)')
    width_m = fields.Float(string='Width (m)')
    height_m = fields.Float(string='Height (m)')
    marks = fields.Text()
    maritime_planning_locked = fields.Boolean(related='shipment_id.maritime_planning_locked')

    _line_reference_unique = models.Constraint('UNIQUE(shipment_line_id, reference)',
        'A package reference must be unique within its cargo line.')

    @api.constrains(*PACKAGE_NUMBERS, 'piece_count', 'shipment_line_id', 'shipment_id', 'company_id')
    def _check_package_values(self):
        _finite_nonnegative(self, PACKAGE_NUMBERS)
        for package in self:
            if package.piece_count <= 0 or package.net_weight_kg > package.gross_weight_kg:
                raise ValidationError(_('Package count must be positive and net weight cannot exceed gross weight.'))
            if not package.shipment_id.maritime_cargo:
                raise ValidationError(_('Detailed customer packages require an explicitly enabled maritime shipment.'))
        self.shipment_line_id._mg_check_package_limits()

    @api.model_create_multi
    def create(self, vals_list):
        shipments = self.env['mg.shipment']
        for values in vals_list:
            _normalise_count_input(self, values, 'piece_count', creating=True)
            line = _target(self.env['mg.shipment.line'],
                values.get('shipment_line_id', self.env.context.get('default_shipment_line_id')), _('cargo line'))
            if values.get('shipment_id', line.shipment_id.id) != line.shipment_id.id:
                raise ValidationError(_('Package source shipment must match its cargo line.'))
            if values.get('company_id', line.company_id.id) != line.company_id.id:
                raise ValidationError(_('Package company must match its cargo line.'))
            values.update(shipment_line_id=line.id, shipment_id=line.shipment_id.id, company_id=line.company_id.id)
            shipments |= line.shipment_id
        shipments._mg_prepare_cargo_edit()
        return super().create(vals_list)

    def write(self, vals):
        _normalise_count_input(self, vals, 'piece_count')
        if {'shipment_line_id', 'shipment_id', 'company_id'} & vals.keys():
            raise AccessError(_('Package source bindings are permanent; create another package.'))
        self.shipment_id._mg_prepare_cargo_edit()
        return super().write(vals)

    def unlink(self):
        self.shipment_id._mg_prepare_cargo_edit()
        return super().unlink()


class VoyageCargo(models.Model):
    _inherit = 'mg.voyage.cargo'
    _rec_name = 'description'

    shipment_line_id = fields.Many2one('mg.shipment.line', check_company=True, ondelete='restrict', index=True)
    hold_id = fields.Many2one('mg.vessel.hold', check_company=True, ondelete='restrict', index=True)
    hatch_id = fields.Many2one('mg.vessel.hatch', check_company=True, ondelete='restrict')
    planned_package_count = fields.Integer(string='Planned Packages')
    stowage_reference = fields.Char(help='Reference to the authorized loading/stowage plan for this allocation.')
    vessel_id = fields.Many2one('mg.vessel', related='voyage_id.vessel_id', store=True, index=True)

    @api.model
    def _mg_lock_cargo_targets(self, voyages, shipments):
        if not voyages and not shipments:
            return
        voyages = voyages.sorted('id')
        shipments = shipments.sorted('id')
        voyages.check_access('write')
        shipments.check_access('write')
        voyages._mg_touch_operations()
        if shipments.env.su:
            # Internal ORM/bootstrap callers already passed native write
            # authorization above. Acquire the same integrity lock without
            # requiring an operational role on the system user; ordinary
            # users retain the original role gate.
            shipments.flush_recordset()
            shipments.lock_for_update()
            shipments.invalidate_recordset(['state', 'operation_revision'])
        else:
            shipments._lock_operations()
        shipments._touch_operation_revision()
        voyages.vessel_id.sorted('id')._lock_reservations()

    def _mg_lock_cargo_sources(self):
        self.check_access('write')
        self._mg_lock_cargo_targets(self.voyage_id, self.shipment_id)
        return True

    @api.model_create_multi
    def create(self, vals_list):
        if any('default_' + field in self.env.context for field in ALLOCATION_FACTS):
            raise AccessError(_('Cargo observation history and actual totals are generated by typed server actions.'))
        voyages = self.env['mg.voyage']
        shipments = self.env['mg.shipment']
        defaults = self.default_get(['voyage_id', 'shipment_id', 'shipment_line_id', 'hold_id', 'hatch_id'])
        for values in vals_list:
            _normalise_count_input(self, values, 'planned_package_count', creating=True)
            if ALLOCATION_FACTS & values.keys():
                raise AccessError(_('Cargo observation history and actual totals are generated by typed server actions.'))
            voyage = _target(self.env['mg.voyage'], values.get('voyage_id', defaults.get('voyage_id')), _('voyage'))
            line_id = values.get('shipment_line_id', defaults.get('shipment_line_id'))
            line = _target(self.env['mg.shipment.line'], line_id, _('cargo line')) if line_id else self.env['mg.shipment.line']
            shipment_id = values.get('shipment_id', defaults.get('shipment_id')) or line.shipment_id.id
            shipment = _target(self.env['mg.shipment'], shipment_id, _('shipment'))
            if 'company_id' in values and values['company_id'] != voyage.company_id.id:
                raise AccessError(_('Cargo allocation company must match its voyage.'))
            values.update(voyage_id=voyage.id, shipment_id=shipment.id, company_id=voyage.company_id.id)
            if line:
                values['shipment_line_id'] = line.id
            for field, model in [('hold_id', 'mg.vessel.hold'), ('hatch_id', 'mg.vessel.hatch')]:
                identifier = values.get(field, defaults.get(field))
                if identifier:
                    values[field] = _target(self.env[model], identifier, _('technical stowage source')).id
            voyages |= voyage
            shipments |= shipment
        self._mg_lock_cargo_targets(voyages, shipments)
        return super().create(vals_list)

    def write(self, vals):
        if ALLOCATION_FACTS & vals.keys():
            raise AccessError(_('Cargo observation history and actual totals are generated by typed server actions.'))
        _normalise_count_input(self, vals, 'planned_package_count')
        self.check_access('write')
        shipments = self.shipment_id
        if vals.get('shipment_id'):
            shipments |= _target(self.env['mg.shipment'], vals['shipment_id'], _('shipment'))
        # A rebind must update both parent rows. Merely locking the destination
        # lets an older REPEATABLE READ edit miss the newly committed allocation.
        self._mg_lock_cargo_targets(self.voyage_id, shipments)
        plan_fields = {'shipment_id', 'shipment_line_id', 'hold_id', 'hatch_id',
            'description', 'weight_tonnes', 'volume_m3', 'planned_package_count', 'stowage_reference'}
        if plan_fields & vals.keys():
            for model in ('mg.cargo.tally', 'mg.cargo.survey'):
                if self.env[model].sudo().with_context(active_test=False).search_count([
                        ('cargo_id', 'in', self.ids)], limit=1):
                    raise UserError(_('Cargo with observations keeps its allocation plan; remove unfiled drafts before replanning.'))
        for field, model in [('shipment_line_id', 'mg.shipment.line'), ('hold_id', 'mg.vessel.hold'), ('hatch_id', 'mg.vessel.hatch')]:
            if vals.get(field):
                _target(self.env[model], vals[field], _('cargo allocation source'))
        result = super().write(vals)
        self._mg_check_plan_limits()
        self._mg_validate_tally_totals()
        return result

    def unlink(self):
        self._mg_lock_cargo_sources()
        return super().unlink()

    @api.constrains('shipment_id', 'shipment_line_id', 'hold_id', 'hatch_id', 'weight_tonnes',
        'volume_m3', 'planned_package_count', 'stowage_reference', 'voyage_id', 'company_id')
    def _mg_check_plan_limits(self):
        _finite_nonnegative(self, ('weight_tonnes', 'volume_m3'))
        for cargo in self:
            shipment, voyage = cargo.shipment_id, cargo.voyage_id
            shipment.check_access('read')
            if (not shipment.maritime_cargo and any((cargo.shipment_line_id,
                    cargo.hold_id, cargo.hatch_id, cargo.planned_package_count,
                    cargo.stowage_reference))):
                raise ValidationError(_('Detailed cargo allocations require an explicitly enabled maritime shipment.'))
            if cargo.planned_package_count < 0:
                raise ValidationError(_('Planned package counts cannot be negative.'))
            if cargo.shipment_line_id:
                cargo.shipment_line_id.check_access('read')
                if cargo.shipment_line_id.shipment_id != shipment:
                    raise ValidationError(_('Cargo allocation line must belong to its shipment.'))
            if cargo.hold_id:
                cargo.hold_id.check_access('read')
                if cargo.hold_id.vessel_id != voyage.vessel_id:
                    raise ValidationError(_('Cargo hold must belong to the allocated voyage vessel.'))
            if cargo.hatch_id:
                cargo.hatch_id.check_access('read')
                if cargo.hatch_id.vessel_id != voyage.vessel_id or cargo.hatch_id.hold_id != cargo.hold_id:
                    raise ValidationError(_('Cargo hatch must match the selected hold and vessel.'))
            if shipment.fixture_id and ((voyage.fixture_id and shipment.fixture_id != voyage.fixture_id)
                    or voyage.vessel_id not in shipment.fixture_id.vessel_ids):
                raise ValidationError(_('Cargo and voyage must use the same applicable commercial fixture.'))
            line = cargo.shipment_line_id
            if line:
                allocations = self.search([('voyage_id', '=', voyage.id), ('shipment_line_id', '=', line.id)])
                if (sum(allocations.mapped('weight_tonnes')) > line.gross_weight / 1000.0 + 1e-9
                        or (line.volume > 0 and sum(allocations.mapped('volume_m3')) > line.volume + 1e-6)
                        or sum(allocations.mapped('planned_package_count')) > line.package_count):
                    raise ValidationError(_('Voyage allocations exceed their source cargo line quantities.'))
            if cargo.hold_id:
                allocations = self.search([('voyage_id', '=', voyage.id), ('hold_id', '=', cargo.hold_id.id)])
                hold = cargo.hold_id
                if ((hold.maximum_weight_t > 0 and sum(allocations.mapped('weight_tonnes')) > hold.maximum_weight_t + 1e-9)
                        or (hold.volume_m3 > 0 and sum(allocations.mapped('volume_m3')) > hold.volume_m3 + 1e-6)):
                    raise ValidationError(_('Planned cargo exceeds a configured hold capacity.'))
            if shipment.maritime_cargo and shipment.total_weight > 0:
                allocations = self.search([('voyage_id', '=', voyage.id), ('shipment_id', '=', shipment.id)])
                if sum(allocations.mapped('weight_tonnes')) > shipment.total_weight / 1000.0 + 1e-9:
                    raise ValidationError(_('Voyage cargo exceeds the source shipment gross weight.'))

    def _mg_cargo_readiness_errors(self):
        errors = []
        for cargo in self.filtered(lambda rec: rec.shipment_id.maritime_cargo):
            if not cargo.shipment_line_id or not cargo.hold_id:
                errors.append(_('Managed maritime cargo requires a source line and a cargo hold.'))
            if not ((cargo.stowage_reference or '').strip()
                    or (cargo.shipment_id.stowage_plan_reference or '').strip()):
                errors.append(_('Record the authorized technical stowage plan reference.'))
            if cargo.hold_id and cargo.hold_id.maximum_weight_t <= 0:
                errors.append(_('Configure the technical hold weight limit before readiness.'))
            if cargo.hold_id and not cargo.hold_id.active:
                errors.append(_('Use an active cargo hold for managed cargo readiness.'))
            if cargo.hatch_id and not cargo.hatch_id.active:
                errors.append(_('Use an active cargo hatch for managed cargo readiness.'))
            if cargo.hold_id and cargo.volume_m3 > 0 and cargo.hold_id.volume_m3 <= 0:
                errors.append(_('Configure the technical hold volume before readiness.'))
            if cargo.voyage_id.vessel_id.dwt <= 0:
                errors.append(_('Configure vessel deadweight before managed cargo readiness.'))
            line = cargo.shipment_line_id
            if line.hazardous and (not line.un_number or not line.dg_class):
                errors.append(_('Dangerous cargo requires explicit UN identification and class.'))
        return list(dict.fromkeys(errors))


def _technical_active_allocations(records, binding):
    """Elevate only fixed-source candidate IDs, then restore source authority."""
    # A hidden reservation must not be silently omitted when changing a shared
    # technical limit. No cargo terms or quantities are read under elevation.
    identifiers = records.env['mg.voyage.cargo'].sudo().with_context(
        active_test=False, prefetch_fields=False).search([
            (binding, 'in', records.ids),
            ('voyage_id.state', 'not in', ('cancelled', 'completed', 'financial_review', 'closed'))]).ids
    allocations = records.env['mg.voyage.cargo'].browse(identifiers)
    allocations.check_access('read')
    allocations._mg_lock_cargo_sources()
    if any(voyage.state not in PLAN_STATES for voyage in allocations.voyage_id):
        raise UserError(_('Technical stowage sources are frozen by a committed active voyage.'))
    allocations.voyage_id._approval_touch_content()
    return allocations


class CargoHold(models.Model):
    _inherit = 'mg.vessel.hold'

    def write(self, vals):
        self.check_access('write')
        material = {'name', 'code', 'source_reference', 'active', 'volume_m3',
            'maximum_weight_t', 'tank_top_t_m2', 'length_m', 'width_m', 'height_m'}
        allocations = _technical_active_allocations(self, 'hold_id') if material & vals.keys() else self.env['mg.voyage.cargo']
        result = super().write(vals)
        allocations._mg_check_plan_limits()
        allocations._mg_validate_tally_totals()
        return result


class CargoHatch(models.Model):
    _inherit = 'mg.vessel.hatch'

    def write(self, vals):
        self.check_access('write')
        if 'hold_id' in vals and any(hatch.hold_id.id != vals['hold_id'] for hatch in self):
            used = self.env['mg.voyage.cargo'].sudo().with_context(active_test=False).search_count([
                ('hatch_id', 'in', self.ids)])
            if used:
                raise UserError(_('A hatch referenced by cargo keeps its original hold binding.'))
        material = {'name', 'code', 'source_reference', 'active', 'hold_id',
            'length_m', 'width_m', 'maximum_load_t'}
        allocations = _technical_active_allocations(self, 'hatch_id') if material & vals.keys() else self.env['mg.voyage.cargo']
        result = super().write(vals)
        allocations._mg_check_plan_limits()
        return result

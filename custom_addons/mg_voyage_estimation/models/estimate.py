"""Versioned commercial studies with immutable approval evidence and explicit TCE."""
from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


OPERATION_FIELDS = {
    'laden_distance_nm', 'ballast_distance_nm', 'laden_speed_knots', 'ballast_speed_knots',
    'loading_days', 'discharging_days', 'waiting_days', 'other_port_days', 'cargo_tonnes',
}
VERSION_FIELDS = {'estimate_kind', 'revision_number', 'original_id', 'previous_estimate_id',
                  'revision_reason', 'series_revision'}
DERIVED_FIELDS = {'laden_sea_days', 'ballast_sea_days', 'sea_days', 'port_days', 'total_days',
    'distance_nm', 'voyage_revenue', 'bunker_cost', 'voyage_expenses', 'operating_expenses',
    'total_expenses', 'voyage_contribution', 'operating_result', 'cost_per_tonne', 'cost_per_nm',
    'break_even_freight_rate', 'profitability_margin', 'tce', 'can_compute_tce',
    'can_compute_cost_per_tonne', 'can_compute_cost_per_nm', 'can_compute_break_even_freight',
    'can_compute_margin', 'amount'}
LINE_SNAPSHOT_FIELDS = {'description', 'line_type', 'revenue_kind', 'cost_category_id',
    'quantity_basis', 'quantity', 'unit_price', 'currency_id', 'fx_rate', 'fx_date',
    'effective_quantity', 'amount_source', 'amount', 'company_id'}
FUEL_SNAPSHOT_FIELDS = {'product_id', 'sea_laden_tpd', 'sea_ballast_tpd', 'port_tpd',
                        'unit_price', 'quantity', 'amount', 'currency_id', 'company_id'}


class VoyageEstimate(models.Model):
    _name = 'mg.voyage.estimate'
    _inherit = 'mg.approval.mixin'
    _description = 'Versioned Commercial Voyage Estimate'
    _order = 'id desc'
    _check_company_auto = True

    active = fields.Boolean(default=True)
    fixture_id = fields.Many2one('mg.charter.fixture', required=True, check_company=True,
        ondelete='restrict', index=True, tracking=True)
    vessel_id = fields.Many2one('mg.vessel', required=True, check_company=True,
        ondelete='restrict', index=True, tracking=True)
    estimate_date = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    analytic_account_id = fields.Many2one('account.analytic.account', check_company=True, ondelete='restrict')
    tce_policy_id = fields.Many2one('mg.voyage.tce.policy', check_company=True, ondelete='restrict',
        help='An explicit dated methodology is required before independent approval.')
    estimate_kind = fields.Selection([('original', 'Original Estimate'), ('forecast', 'Revised Forecast'),
        ('scenario', 'Scenario')], required=True, default='original', readonly=True, copy=False)
    revision_number = fields.Integer(default=1, required=True, readonly=True, copy=False)
    original_id = fields.Many2one('mg.voyage.estimate', check_company=True, ondelete='restrict',
        readonly=True, copy=False, index=True, string='Original Study')
    previous_estimate_id = fields.Many2one('mg.voyage.estimate', check_company=True,
        ondelete='restrict', readonly=True, copy=False)
    revision_reason = fields.Text(readonly=True, copy=False)
    series_revision = fields.Integer(default=0, readonly=True, copy=False)
    laden_distance_nm = fields.Float(string='Laden Distance (nm)')
    ballast_distance_nm = fields.Float(string='Ballast Distance (nm)')
    laden_speed_knots = fields.Float(string='Laden Speed (knots)')
    ballast_speed_knots = fields.Float(string='Ballast Speed (knots)')
    loading_days = fields.Float()
    discharging_days = fields.Float()
    waiting_days = fields.Float()
    other_port_days = fields.Float()
    cargo_tonnes = fields.Float()
    laden_sea_days = fields.Float(compute='_compute_operations', store=True)
    ballast_sea_days = fields.Float(compute='_compute_operations', store=True)
    sea_days = fields.Float(compute='_compute_operations', store=True)
    port_days = fields.Float(compute='_compute_operations', store=True)
    total_days = fields.Float(compute='_compute_operations', store=True)
    distance_nm = fields.Float(compute='_compute_operations', store=True)
    line_ids = fields.One2many('mg.voyage.estimate.line', 'estimate_id', copy=False)
    fuel_ids = fields.One2many('mg.voyage.estimate.bunker', 'estimate_id', copy=False)
    voyage_revenue = fields.Monetary(compute='_compute_results', store=True)
    bunker_cost = fields.Monetary(compute='_compute_results', store=True)
    voyage_expenses = fields.Monetary(compute='_compute_results', store=True)
    operating_expenses = fields.Monetary(compute='_compute_results', store=True)
    total_expenses = fields.Monetary(compute='_compute_results', store=True)
    voyage_contribution = fields.Monetary(compute='_compute_results', store=True)
    operating_result = fields.Monetary(compute='_compute_results', store=True)
    cost_per_tonne = fields.Monetary(compute='_compute_results', store=True)
    cost_per_nm = fields.Monetary(compute='_compute_results', store=True)
    break_even_freight_rate = fields.Monetary(compute='_compute_results', store=True)
    profitability_margin = fields.Float(compute='_compute_results', store=True)
    tce = fields.Monetary(compute='_compute_results', store=True,
        help='Commercial TCE under the selected methodology. This is not accounting net profit.')
    can_compute_tce = fields.Boolean(compute='_compute_results', store=True)
    can_compute_cost_per_tonne = fields.Boolean(compute='_compute_results', store=True)
    can_compute_cost_per_nm = fields.Boolean(compute='_compute_results', store=True)
    can_compute_break_even_freight = fields.Boolean(compute='_compute_results', store=True)
    can_compute_margin = fields.Boolean(compute='_compute_results', store=True)
    amount = fields.Monetary(compute='_compute_results', store=True, readonly=True,
        help='Approval exposure equals the complete estimated voyage and operating cost.')
    _revision_unique = models.Constraint('UNIQUE(original_id, revision_number)',
        'This original study already has this revision number.')
    _revision_positive = models.Constraint('CHECK(revision_number >= 1)',
        'Study revision numbers must be positive.')

    @api.depends(*sorted(OPERATION_FIELDS))
    def _compute_operations(self):
        for study in self:
            study.laden_sea_days = study.laden_distance_nm / study.laden_speed_knots / 24 if study.laden_speed_knots > 0 else 0.0
            study.ballast_sea_days = study.ballast_distance_nm / study.ballast_speed_knots / 24 if study.ballast_speed_knots > 0 else 0.0
            study.sea_days = study.laden_sea_days + study.ballast_sea_days
            study.port_days = study.loading_days + study.discharging_days + study.waiting_days + study.other_port_days
            study.total_days = study.sea_days + study.port_days
            study.distance_nm = study.laden_distance_nm + study.ballast_distance_nm
            if any(not isfinite(study[name]) for name in ('laden_sea_days', 'ballast_sea_days',
                    'sea_days', 'port_days', 'total_days', 'distance_nm')):
                raise ValidationError(_('Operational assumptions exceed a finite voyage calculation.'))

    @api.depends('line_ids.amount', 'line_ids.line_type', 'line_ids.revenue_kind',
        'line_ids.cost_category_id', 'fuel_ids.amount', 'cargo_tonnes', 'distance_nm', 'total_days',
        'sea_days', 'currency_id', 'tce_policy_id', 'tce_policy_id.denominator',
        'tce_policy_id.cost_category_ids', 'tce_policy_id.include_bunker')
    def _compute_results(self):
        for study in self:
            revenue = sum(study.line_ids.filtered(lambda line: line.line_type == 'revenue').mapped('amount'))
            bunker = sum(study.fuel_ids.mapped('amount'))
            voyage_cost = bunker + sum(study.line_ids.filtered(lambda line: line.line_type == 'voyage_cost').mapped('amount'))
            opex = sum(study.line_ids.filtered(lambda line: line.line_type == 'operating_cost').mapped('amount'))
            expense = voyage_cost + opex
            study.voyage_revenue = revenue
            study.bunker_cost = bunker
            study.voyage_expenses = voyage_cost
            study.operating_expenses = opex
            study.total_expenses = expense
            study.amount = expense
            study.voyage_contribution = revenue - voyage_cost
            study.operating_result = revenue - expense
            study.can_compute_cost_per_tonne = study.cargo_tonnes > 0
            study.can_compute_break_even_freight = study.cargo_tonnes > 0
            study.can_compute_cost_per_nm = study.distance_nm > 0
            study.can_compute_margin = revenue > 0
            study.cost_per_tonne = expense / study.cargo_tonnes if study.can_compute_cost_per_tonne else 0.0
            study.cost_per_nm = expense / study.distance_nm if study.can_compute_cost_per_nm else 0.0
            nonfreight = sum(study.line_ids.filtered(lambda line: line.line_type == 'revenue'
                and line.revenue_kind != 'freight').mapped('amount'))
            study.break_even_freight_rate = (expense - nonfreight) / study.cargo_tonnes if study.can_compute_break_even_freight else 0.0
            study.profitability_margin = (revenue - expense) / revenue * 100 if study.can_compute_margin else 0.0
            policy = study.tce_policy_id
            denominator = study[policy.denominator] if policy and policy.denominator else 0.0
            study.can_compute_tce = bool(policy and denominator > 0)
            selected = sum(study.line_ids.filtered(lambda line: line.line_type != 'revenue'
                and line.cost_category_id in policy.cost_category_ids).mapped('amount')) if policy else 0.0
            study.tce = (revenue - selected - (bunker if policy.include_bunker else 0.0)) / denominator if study.can_compute_tce else 0.0
            if any(not isfinite(study[name]) for name in DERIVED_FIELDS
                   if study._fields[name].type in ('float', 'monetary')):
                raise ValidationError(_('Commercial assumptions exceed finite result limits.'))

    @api.model
    def _validate_numeric_values(self, values):
        for name in OPERATION_FIELDS & values.keys():
            value = values[name]
            if not isinstance(value, (float, int)) or not isfinite(value) or value < 0:
                raise ValidationError(_('Operational quantities, distances, speeds and durations must be finite and nonnegative.'))

    def _check_estimate_scope(self):
        for study in self:
            study.check_access('write')
            study.fixture_id.check_access('read')
            study.vessel_id.check_access('write')
            if not study.fixture_id or not study.vessel_id or study.vessel_id not in study.fixture_id.vessel_ids:
                raise ValidationError(_('The study vessel must be covered by its chartering fixture.'))
            if study.fixture_id.company_id != study.company_id or study.vessel_id.company_id != study.company_id:
                raise ValidationError(_('The estimate, fixture and vessel must belong to the same legal entity.'))
            if not self.env.su and study.company_id not in self.env.companies:
                raise AccessError(_('Use an enabled company for the commercial study.'))

    @api.constrains('fixture_id', 'vessel_id', 'company_id', 'tce_policy_id',
                    'original_id', 'previous_estimate_id', 'estimate_kind', 'revision_number')
    def _check_scope(self):
        self._check_estimate_scope()
        for study in self:
            if study.tce_policy_id:
                study.tce_policy_id.check_access('read')
                if study.tce_policy_id.company_id != study.company_id:
                    raise ValidationError(_('The TCE methodology must belong to the study company.'))
            if study.estimate_kind == 'original':
                if study.original_id or study.previous_estimate_id or study.revision_number != 1:
                    raise ValidationError(_('An original estimate cannot point to another study or revision.'))
            else:
                root = study.original_id
                previous = study.previous_estimate_id
                if (not root or not previous or root.estimate_kind != 'original'
                        or root.original_id or study.revision_number <= root.revision_number
                        or previous.revision_number >= study.revision_number
                        or (previous.original_id or previous) != root):
                    raise ValidationError(_('A forecast or scenario must preserve its original study and predecessor lineage.'))
                root.check_access('read')
                previous.check_access('read')
                if (study.company_id != root.company_id or study.fixture_id != root.fixture_id
                        or study.vessel_id != root.vessel_id):
                    raise ValidationError(_('A revision must retain the original study company, fixture and vessel.'))

    @api.constrains(*sorted(OPERATION_FIELDS))
    def _check_operations(self):
        for study in self:
            study._validate_numeric_values({name: study[name] for name in OPERATION_FIELDS})
            if ((study.laden_distance_nm > 0 and study.laden_speed_knots <= 0)
                    or (study.ballast_distance_nm > 0 and study.ballast_speed_knots <= 0)):
                raise ValidationError(_('A positive sea distance requires a positive service speed.'))

    def _approval_material_fields(self):
        return super()._approval_material_fields() | OPERATION_FIELDS | (VERSION_FIELDS - {'series_revision'}) | {
            'name', 'fixture_id', 'vessel_id', 'estimate_date', 'analytic_account_id',
            'tce_policy_id', 'line_ids', 'fuel_ids'}

    def _approval_child_fields(self, field_name):
        if field_name == 'line_ids':
            return LINE_SNAPSHOT_FIELDS
        if field_name == 'fuel_ids':
            return FUEL_SNAPSHOT_FIELDS
        return super()._approval_child_fields(field_name)

    def _approval_material_payload(self):
        result = super()._approval_material_payload()
        result['tce_methodology'] = self.tce_policy_id._method_snapshot() if self.tce_policy_id else False
        return result

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if (VERSION_FIELDS | DERIVED_FIELDS) & values.keys():
                raise AccessError(_('Study revisions, exposure and calculated results are server controlled.'))
            numeric = self.default_get(list(OPERATION_FIELDS))
            numeric.update({name: values[name] for name in OPERATION_FIELDS & values.keys()})
            self._validate_numeric_values(numeric)
            fixture_id = values.get('fixture_id', self.default_get(['fixture_id']).get('fixture_id'))
            if fixture_id:
                fixture = self.env['mg.charter.fixture'].browse(fixture_id)
                fixture.check_access('read')
                values.setdefault('partner_id', fixture.partner_id.id)
            if values.get('name', self.default_get(['name']).get('name', 'New')) == 'New':
                company = self.env['res.company'].browse(values.get('company_id') or self.env.company.id)
                values['name'] = self.env['ir.sequence'].with_company(company).next_by_code('mg.voyage.estimate')
                if not values['name']:
                    raise UserError(_('Configure an available voyage estimate sequence for this company.'))
            values.update(estimate_kind='original', revision_number=1, original_id=False,
                previous_estimate_id=False, revision_reason=False, series_revision=0)
        context = {key: value for key, value in self.env.context.items()
                   if key not in {'default_' + name for name in DERIVED_FIELDS}}
        records = super(VoyageEstimate, self.with_context(context)).create(vals_list)
        records._check_estimate_scope()
        return records

    def write(self, values):
        if (VERSION_FIELDS | DERIVED_FIELDS) & values.keys():
            raise AccessError(_('Study revisions, exposure and calculated results are server controlled.'))
        self._validate_numeric_values(values)
        if 'company_id' in values and any(study.company_id.id != values['company_id'] for study in self):
            raise UserError(_('An original study and its revisions cannot move between legal entities.'))
        if {'fixture_id', 'vessel_id'} & values.keys() and any(
                study.series_revision and any(name in values and study[name].id != values[name]
                    for name in ('fixture_id', 'vessel_id')) for study in self):
            raise UserError(_('The study fixture and vessel cannot change after a forecast or scenario has been created.'))
        if self._approval_material_fields() & values.keys():
            self.check_access('write')
            self.lock_for_update()
            if any(study.state not in ('draft', 'rejected') for study in self):
                raise UserError(_('Approved and submitted studies are immutable. Revise an editable draft or create a new scenario or forecast.'))
        result = super().write(values)
        if {'fixture_id', 'vessel_id'} & values.keys():
            self._check_estimate_scope()
        if {'currency_id', 'estimate_date'} & values.keys():
            self.line_ids._refresh_fx()
        return result

    def _check_approval_method(self):
        self.ensure_one()
        self._check_estimate_scope()
        self._check_operations()
        policy = self.tce_policy_id
        if not policy:
            raise UserError(_('Choose an explicit TCE methodology before approving the commercial study.'))
        policy.check_access('read')
        if (not policy.active or policy.company_id != self.company_id
                or policy.effective_from > self.estimate_date
                or (policy.effective_until and policy.effective_until < self.estimate_date)):
            raise UserError(_('The TCE methodology must be active and effective on the estimate date.'))
        policy._check_method()
        self.line_ids._check_assumption()
        self.fuel_ids._check_assumption()
        if not self.can_compute_tce:
            raise UserError(_('The selected TCE methodology requires a positive operational denominator.'))

    def _submit_approval(self, *args, **kwargs):
        # Every public submission path, including emergency and ongoing
        # reapproval, uses the same typed validation and methodology lock.
        self.check_access('write')
        self.lock_for_update()
        for study in self:
            if not study.tce_policy_id:
                raise UserError(_('Choose an explicit TCE methodology before approving the commercial study.'))
            study.tce_policy_id._lock_for_estimate(study)
            study._check_approval_method()
        return super()._submit_approval(*args, **kwargs)

    def action_approve(self):
        self.check_access('write')
        self.lock_for_update()
        for study in self:
            if not study.tce_policy_id:
                raise UserError(_('Choose an explicit TCE methodology before approving the commercial study.'))
            study.tce_policy_id._lock_for_estimate(study)
            study._check_approval_method()
        result = super().action_approve()
        for study in self.filtered(lambda item: item.state == 'approved' and item.approval_valid):
            study.tce_policy_id._lock_for_estimate(study, freeze=True)
        return result

    def action_revise_draft(self):
        self._transition('draft', {'pending', 'rejected'})
        return True

    def action_reset_approval(self):
        return self.action_revise_draft()

    def action_create_revision(self):
        self.ensure_one()
        self.check_access('write')
        if self.state not in ('draft', 'approved'):
            raise UserError(_('Create a scenario or forecast from a draft or approved study.'))
        return {'type': 'ir.actions.act_window', 'name': _('Create Forecast or Scenario'),
            'res_model': 'mg.voyage.estimate.revision', 'view_mode': 'form',
            'views': [(False, 'form')], 'target': 'new',
            'context': {'default_estimate_id': self.id, 'default_estimate_date': fields.Date.context_today(self)}}

    def _lock_study_series(self):
        self.ensure_one()
        self.check_access('write')
        original = self.original_id or self
        original.check_access('write')
        original.lock_for_update()
        # Protected technical counter is not part of commercial terms. It makes
        # row locking effective against stale repeatable-read child snapshots.
        super(VoyageEstimate, original).write({'series_revision': original.series_revision + 1})
        original.flush_recordset(['series_revision'])
        self.lock_for_update()
        # Fixed root identity lookup only; never expose hidden study terms.
        ids = self.sudo().with_context(active_test=False).search([
            '|', ('id', '=', original.id), ('original_id', '=', original.id)]).ids
        series = self.browse(ids)
        series.check_access('read')
        return original, series

    def _create_revision(self, revision_kind, estimate_date, reason, fuel_price_factor=1.0,
                         duration_factor=1.0, distance_factor=1.0, cargo_factor=1.0, freight_factor=1.0):
        self.ensure_one()
        if revision_kind not in ('forecast', 'scenario'):
            raise ValidationError(_('Choose a forecast or scenario revision.'))
        factors = (fuel_price_factor, duration_factor, distance_factor, cargo_factor, freight_factor)
        if any(not isinstance(factor, (float, int)) or not isfinite(factor) or factor <= 0 for factor in factors):
            raise ValidationError(_('Every scenario factor must be finite and positive.'))
        date = fields.Date.to_date(estimate_date)
        if not date or not isinstance(reason, str) or not reason.strip():
            raise ValidationError(_('A revision date and reason are required.'))
        original, series = self._lock_study_series()
        self._check_estimate_scope()
        if self.state not in ('draft', 'approved'):
            raise UserError(_('Create a revision from a draft or approved commercial study.'))
        if revision_kind == 'forecast' and original.state != 'approved':
            raise UserError(_('A revised forecast requires an independently approved original estimate.'))
        if revision_kind == 'forecast':
            original._require_approved()
        number = max(series.mapped('revision_number')) + 1
        inputs = self._approval_material_fields() - DERIVED_FIELDS - VERSION_FIELDS - {'line_ids', 'fuel_ids', 'name'}
        values = {}
        for name in inputs:
            field = self._fields.get(name)
            if field and field.type not in ('many2many', 'one2many', 'binary'):
                values[name] = self[name].id if field.type == 'many2one' else self[name]
        for name in ('laden_distance_nm', 'ballast_distance_nm'):
            values[name] = self[name] * distance_factor
        for name in ('laden_speed_knots', 'ballast_speed_knots'):
            values[name] = self[name] / duration_factor
        for name in ('loading_days', 'discharging_days', 'waiting_days', 'other_port_days'):
            values[name] = self[name] * duration_factor
        values.update(cargo_tonnes=self.cargo_tonnes * cargo_factor, estimate_date=date,
            estimate_kind=revision_kind, revision_number=number, original_id=original.id,
            previous_estimate_id=self.id, revision_reason=reason.strip(), series_revision=0,
            approval_emergency_reason=False, name='%s / %s %s' % (original.name, revision_kind, number))
        self._validate_numeric_values(values)
        context = {key: value for key, value in self.env.context.items()
                   if not key.startswith('default_')}
        # Bypass only the public original-only constructor. Native access and
        # shared approval create protections remain in the ordinary ORM chain.
        revised = super(VoyageEstimate, self.with_context(context)).create([values])
        revised._check_estimate_scope()
        for line in self.line_ids:
            line_values = {'estimate_id': revised.id}
            for name in ('description', 'line_type', 'revenue_kind', 'cost_category_id',
                         'quantity_basis', 'quantity', 'unit_price', 'currency_id'):
                line_values[name] = line[name].id if line._fields[name].type == 'many2one' else line[name]
            if line.line_type == 'revenue' and line.revenue_kind == 'freight':
                line_values['unit_price'] *= freight_factor
            self.env['mg.voyage.estimate.line'].with_context(context).create(line_values)
        for line in self.fuel_ids:
            self.env['mg.voyage.estimate.bunker'].with_context(context).create({
                'estimate_id': revised.id, 'product_id': line.product_id.id,
                'sea_laden_tpd': line.sea_laden_tpd, 'sea_ballast_tpd': line.sea_ballast_tpd,
                'port_tpd': line.port_tpd, 'unit_price': line.unit_price * fuel_price_factor})
        revised._log_event('estimate_revision_created', 'Original %s; source %s; revision %s' % (
            original.id, self.id, number))
        return revised

    def copy(self, default=None):
        raise UserError(_('Use the forecast and scenario workflow to preserve the original study.'))

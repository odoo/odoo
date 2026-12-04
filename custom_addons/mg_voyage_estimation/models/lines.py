"""Commercial assumptions, captured FX and parent-serialized line mutations."""
from math import isfinite

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class EstimateLineMixin(models.AbstractModel):
    _name = 'mg.voyage.estimate.line.mixin'
    _inherit = 'mg.company.mixin'
    _description = 'Estimate Assumption Integrity'
    _check_company_auto = True

    estimate_id = fields.Many2one('mg.voyage.estimate', required=True, check_company=True,
        ondelete='cascade', index=True)

    @api.model
    def _check_numeric_inputs(self, values, names):
        if any(not isinstance(values[name], (int, float)) or not isfinite(values[name])
               or values[name] < 0 for name in set(names) & values.keys()):
            raise ValidationError(_('Estimate quantities, consumption rates and prices must be finite and nonnegative.'))

    def _lock_editable_parents(self):
        parents = self.estimate_id
        parents.check_access('write')
        parents.lock_for_update()
        parents._check_estimate_scope()
        if any(parent.state not in ('draft', 'rejected') for parent in parents):
            raise UserError(_('Only draft or rejected estimate assumptions can be changed.'))
        parents._approval_touch_content()
        return parents

    @api.model_create_multi
    def create(self, vals_list):
        parents = self.env['mg.voyage.estimate']
        default_parent = self.default_get(['estimate_id']).get('estimate_id')
        for values in vals_list:
            values.setdefault('estimate_id', default_parent)
            parent = self.env['mg.voyage.estimate'].browse(values.get('estimate_id')).exists()
            if not parent:
                raise ValidationError(_('Select an existing voyage estimate.'))
            parent.check_access('write')
            if values.get('company_id', parent.company_id.id) != parent.company_id.id:
                raise ValidationError(_('An assumption must belong to its estimate company.'))
            values['company_id'] = parent.company_id.id
            parents |= parent
        parents.lock_for_update()
        parents._check_estimate_scope()
        if any(parent.state not in ('draft', 'rejected') for parent in parents):
            raise UserError(_('Only draft or rejected estimate assumptions can be created.'))
        parents._approval_touch_content()
        return super().create(vals_list)

    def write(self, values):
        self.check_access('write')
        if {'estimate_id', 'company_id'} & values.keys():
            raise UserError(_('Estimate assumptions cannot be reassigned or transferred between companies.'))
        self._lock_editable_parents()
        return super().write(values)

    def unlink(self):
        self.check_access('unlink')
        self._lock_editable_parents()
        return super().unlink()

    @api.constrains('estimate_id', 'company_id')
    def _check_parent_company(self):
        for line in self:
            if line.company_id != line.estimate_id.company_id:
                raise ValidationError(_('An assumption company must match its estimate.'))


class EstimateLine(models.Model):
    _name = 'mg.voyage.estimate.line'
    _inherit = 'mg.voyage.estimate.line.mixin'
    _description = 'Voyage Estimate Revenue or Cost Assumption'
    _rec_name = 'description'
    _order = 'id'

    description = fields.Char(required=True)
    line_type = fields.Selection([('revenue', 'Revenue'), ('voyage_cost', 'Voyage Cost'),
        ('operating_cost', 'Operating Cost')], required=True)
    revenue_kind = fields.Selection([('freight', 'Freight'), ('hire', 'Hire'),
        ('additional', 'Additional Freight'), ('deadfreight', 'Deadfreight'),
        ('rebill', 'Rebillable Service'), ('other', 'Other Revenue')])
    cost_category_id = fields.Many2one('mg.reference.type', check_company=True,
        ondelete='restrict', domain=[('kind', '=', 'cost')])
    quantity_basis = fields.Selection([('fixed', 'Fixed Quantity'), ('tonnes', 'Cargo Tonnes'),
        ('days', 'Total Voyage Days'), ('nautical_miles', 'Nautical Miles')], required=True, default='fixed')
    quantity = fields.Float(default=1, required=True, help='Multiplier applied to the selected operational basis.')
    unit_price = fields.Monetary(required=True)
    currency_id = fields.Many2one('res.currency', required=True,
        default=lambda self: self.env.company.currency_id, ondelete='restrict')
    estimate_currency_id = fields.Many2one(related='estimate_id.currency_id', store=True)
    fx_rate = fields.Float(readonly=True, copy=False, digits=(20, 10),
        help='Captured standard Odoo currency conversion at the estimate date, before rounding.')
    fx_date = fields.Date(readonly=True, copy=False)
    effective_quantity = fields.Float(compute='_compute_amounts', store=True)
    amount_source = fields.Monetary(compute='_compute_amounts', store=True)
    amount = fields.Monetary(currency_field='estimate_currency_id', compute='_compute_amounts', store=True)

    def _derived_fields(self):
        return {'fx_rate', 'fx_date', 'effective_quantity', 'amount_source', 'amount', 'estimate_currency_id'}

    @api.model
    def _capture_rate(self, currency, parent):
        currency.ensure_one()
        parent.ensure_one()
        parent.check_access('write')
        currency.check_access('read')
        target = parent.currency_id
        if currency == target:
            return 1.0
        for used in (currency, target):
            if used != parent.company_id.currency_id and not self.env['res.currency.rate'].search_count([
                    ('currency_id', '=', used.id), ('name', '<=', parent.estimate_date),
                    ('company_id', 'in', [False, parent.company_id.root_id.id])], limit=1):
                raise ValidationError(_('A dated standard currency rate is required for %s. No implicit 1:1 conversion is permitted.', used.display_name))
        rate = currency._convert(1.0, target, parent.company_id, parent.estimate_date, round=False)
        if not isfinite(rate) or rate <= 0:
            raise ValidationError(_('The captured currency conversion must be finite and positive.'))
        return rate

    @api.model_create_multi
    def create(self, vals_list):
        defaults = self.default_get(['estimate_id', 'currency_id', 'quantity', 'unit_price'])
        for values in vals_list:
            self._check_numeric_inputs(dict(defaults, **values), ('quantity', 'unit_price'))
            if self._derived_fields() & values.keys():
                raise AccessError(_('Currency capture and computed commercial amounts are server controlled.'))
            parent = self.env['mg.voyage.estimate'].browse(values.get('estimate_id', defaults.get('estimate_id'))).exists()
            if not parent:
                raise ValidationError(_('Select an existing voyage estimate.'))
            currency = self.env['res.currency'].browse(values.get('currency_id', defaults.get('currency_id'))).exists()
            if not currency:
                raise ValidationError(_('Select a source currency.'))
            values.update(currency_id=currency.id, fx_rate=self._capture_rate(currency, parent), fx_date=parent.estimate_date)
        context = {key: value for key, value in self.env.context.items()
                   if key not in {'default_' + name for name in self._derived_fields()}}
        return super(EstimateLine, self.with_context(context)).create(vals_list)

    def write(self, values):
        self._check_numeric_inputs(values, ('quantity', 'unit_price'))
        if self._derived_fields() & values.keys():
            raise AccessError(_('Currency capture and computed commercial amounts are server controlled.'))
        if 'currency_id' in values:
            self.check_access('write')
            self._lock_editable_parents()
            currency = self.env['res.currency'].browse(values['currency_id']).exists()
            if not currency:
                raise ValidationError(_('Select a source currency.'))
            for line in self:
                captured = dict(values, fx_rate=self._capture_rate(currency, line.estimate_id),
                                fx_date=line.estimate_id.estimate_date)
                super(EstimateLine, line).write(captured)
            return True
        return super().write(values)

    def _refresh_fx(self):
        self.check_access('write')
        self._lock_editable_parents()
        for line in self:
            super(EstimateLine, line).write({'fx_rate': self._capture_rate(line.currency_id, line.estimate_id),
                'fx_date': line.estimate_id.estimate_date})

    @api.depends('quantity_basis', 'quantity', 'unit_price', 'currency_id', 'fx_rate',
        'estimate_id.cargo_tonnes', 'estimate_id.total_days', 'estimate_id.distance_nm', 'estimate_currency_id')
    def _compute_amounts(self):
        for line in self:
            basis = {'fixed': 1.0, 'tonnes': line.estimate_id.cargo_tonnes,
                'days': line.estimate_id.total_days, 'nautical_miles': line.estimate_id.distance_nm}.get(line.quantity_basis, 0.0)
            line.effective_quantity = line.quantity * basis
            source = line.effective_quantity * line.unit_price
            converted = source * line.fx_rate
            if not all(isfinite(value) for value in (line.effective_quantity, source, converted)):
                raise ValidationError(_('Commercial assumptions exceed finite line calculation limits.'))
            line.amount_source = line.currency_id.round(source) if line.currency_id else source
            line.amount = line.estimate_currency_id.round(converted) if line.estimate_currency_id else 0.0

    @api.constrains('quantity', 'unit_price', 'line_type', 'revenue_kind', 'cost_category_id', 'fx_rate', 'company_id')
    def _check_assumption(self):
        for line in self:
            if any(not isfinite(value) or value < 0 for value in (line.quantity, line.unit_price)):
                raise ValidationError(_('Commercial quantities and prices must be finite and nonnegative.'))
            if not isfinite(line.fx_rate) or line.fx_rate <= 0:
                raise ValidationError(_('A positive captured currency conversion is required.'))
            if line.line_type == 'revenue':
                if not line.revenue_kind or line.cost_category_id:
                    raise ValidationError(_('Revenue assumptions need a revenue kind and cannot carry a cost category.'))
            elif not line.cost_category_id or line.revenue_kind:
                raise ValidationError(_('Cost assumptions need a cost category and cannot carry a revenue kind.'))
            if line.cost_category_id and (line.cost_category_id.kind != 'cost'
                    or line.cost_category_id.company_id != line.company_id):
                raise ValidationError(_('Select a cost category belonging to this company.'))


class EstimateBunker(models.Model):
    _name = 'mg.voyage.estimate.bunker'
    _inherit = 'mg.voyage.estimate.line.mixin'
    _description = 'Voyage Estimate Bunker Assumption'
    _rec_name = 'product_id'

    product_id = fields.Many2one('product.product', required=True, check_company=True, ondelete='restrict')
    currency_id = fields.Many2one(related='estimate_id.currency_id', store=True)
    sea_laden_tpd = fields.Float(string='Laden Consumption (t/day)')
    sea_ballast_tpd = fields.Float(string='Ballast Consumption (t/day)')
    port_tpd = fields.Float(string='Port Consumption (t/day)')
    unit_price = fields.Monetary(required=True, help='Estimated price per tonne in the study currency.')
    quantity = fields.Float(compute='_compute_amounts', store=True, string='Estimated Tonnes')
    amount = fields.Monetary(compute='_compute_amounts', store=True)

    @api.model_create_multi
    def create(self, vals_list):
        numeric_names = ('sea_laden_tpd', 'sea_ballast_tpd', 'port_tpd', 'unit_price')
        defaults = self.default_get(numeric_names)
        for values in vals_list:
            self._check_numeric_inputs(dict(defaults, **values), numeric_names)
        protected = {'quantity', 'amount', 'currency_id'}
        if any(protected & values.keys() for values in vals_list):
            raise AccessError(_('Bunker quantities, currency and computed cost are server controlled.'))
        context = {key: value for key, value in self.env.context.items()
                   if key not in {'default_' + name for name in protected}}
        return super(EstimateBunker, self.with_context(context)).create(vals_list)

    def write(self, values):
        self._check_numeric_inputs(values, ('sea_laden_tpd', 'sea_ballast_tpd', 'port_tpd', 'unit_price'))
        if {'quantity', 'amount', 'currency_id'} & values.keys():
            raise AccessError(_('Bunker quantities, currency and computed cost are server controlled.'))
        return super().write(values)

    @api.depends('sea_laden_tpd', 'sea_ballast_tpd', 'port_tpd', 'unit_price', 'currency_id',
        'estimate_id.laden_sea_days', 'estimate_id.ballast_sea_days', 'estimate_id.port_days')
    def _compute_amounts(self):
        for line in self:
            parent = line.estimate_id
            line.quantity = (parent.laden_sea_days * line.sea_laden_tpd
                + parent.ballast_sea_days * line.sea_ballast_tpd + parent.port_days * line.port_tpd)
            value = line.quantity * line.unit_price
            if not isfinite(line.quantity) or not isfinite(value):
                raise ValidationError(_('Bunker assumptions exceed finite line calculation limits.'))
            line.amount = line.currency_id.round(value) if line.currency_id else 0.0

    @api.constrains('sea_laden_tpd', 'sea_ballast_tpd', 'port_tpd', 'unit_price')
    def _check_assumption(self):
        if any(not isfinite(line[name]) or line[name] < 0 for line in self
               for name in ('sea_laden_tpd', 'sea_ballast_tpd', 'port_tpd', 'unit_price')):
            raise ValidationError(_('Bunker consumption rates and price must be finite and nonnegative.'))

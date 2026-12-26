"""Accessible posted analytic results; native accounting remains authoritative.

This is the result of the configured analytic scope in company currency, not a
voyage closing statement or a second recognition/payment mechanism. Native
analytic allocations are summed once and credit entries keep their signed
amounts. No financial record is read with elevated privileges.
"""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError
from odoo.fields import Domain


INCOME_TYPES = ('income', 'income_other')
EXPENSE_TYPES = ('expense', 'expense_direct_cost', 'expense_depreciation')
ACTUAL_FIELDS = frozenset({
    'actual_state', 'actual_revenue', 'actual_cost', 'actual_result',
    'actual_currency_id', 'actual_line_count',
})


class VoyageEstimateActuals(models.Model):
    _inherit = 'mg.voyage.estimate'

    actual_state = fields.Selection([
        ('not_configured', 'Analytic Scope Not Configured'),
        ('restricted', 'Accounting Access Required'),
        ('no_data', 'No Accessible Posted Accounting Items'),
        ('available', 'Accessible Posted Analytic Result'),
    ], compute='_compute_actuals', compute_sudo=False)
    actual_currency_id = fields.Many2one('res.currency', string='Accounting Currency',
        related='company_id.currency_id', readonly=True)
    actual_revenue = fields.Monetary(compute='_compute_actuals',
        currency_field='actual_currency_id', compute_sudo=False)
    actual_cost = fields.Monetary(compute='_compute_actuals',
        currency_field='actual_currency_id', compute_sudo=False)
    actual_result = fields.Monetary(compute='_compute_actuals',
        currency_field='actual_currency_id', compute_sudo=False)
    actual_line_count = fields.Integer(compute='_compute_actuals', compute_sudo=False)

    @api.model_create_multi
    def create(self, vals_list):
        if any(ACTUAL_FIELDS & values.keys() for values in vals_list):
            raise AccessError(_('Posted accounting results cannot be supplied as estimate inputs.'))
        context = {key: value for key, value in self.env.context.items()
            if key not in {'default_' + name for name in ACTUAL_FIELDS}}
        return super(VoyageEstimateActuals, self.with_context(context)).create(vals_list)

    def write(self, values):
        if ACTUAL_FIELDS & values.keys():
            raise AccessError(_('Posted accounting results come from native analytic entries.'))
        return super().write(values)

    def _actual_lines_domain(self):
        self.ensure_one()
        self.check_access('read')
        self.fixture_id.check_access('read')
        self.vessel_id.check_access('read')
        self.analytic_account_id.check_access('read')
        analytic = self.env['account.analytic.line']
        journal_items = self.env['account.move.line']
        if not analytic.has_access('read') or not journal_items.has_access('read'):
            raise AccessError(_('Native analytic and journal-item read access are required.'))
        # The subquery retains the original actor's journal-item record rules.
        # Analytic visibility alone never grants access to a hidden journal item.
        visible_items = journal_items._search(Domain.AND([
            Domain('company_id', '=', self.company_id.id),
            Domain('move_id.state', '=', 'posted'),
            Domain('account_id.account_type', 'in', INCOME_TYPES + EXPENSE_TYPES),
        ]))
        return Domain.AND([
            Domain('company_id', '=', self.company_id.id),
            Domain('auto_account_id', '=', self.analytic_account_id.id),
            Domain('move_line_id', 'in', visible_items),
        ])

    @api.depends('analytic_account_id', 'company_id')
    @api.depends_context('uid', 'company')
    def _compute_actuals(self):
        for study in self:
            study.actual_revenue = study.actual_cost = study.actual_result = 0.0
            study.actual_line_count = 0
            study.actual_state = 'not_configured'
            study.check_access('read')
            if not study.analytic_account_id:
                continue
            try:
                lines = study.env['account.analytic.line'].search(study._actual_lines_domain())
                # Relation reads and financial rules are evaluated as the actor.
                income = sum(line.amount for line in lines
                    if line.move_line_id.account_id.account_type in INCOME_TYPES)
                cost = -sum(line.amount for line in lines
                    if line.move_line_id.account_id.account_type in EXPENSE_TYPES)
            except AccessError:
                study.actual_state = 'restricted'
                continue
            study.actual_line_count = len(lines)
            study.actual_revenue = income
            study.actual_cost = cost
            study.actual_result = income - cost
            study.actual_state = 'available' if lines else 'no_data'

    def action_actual_lines(self):
        self.ensure_one()
        self.check_access('read')
        if not self.analytic_account_id:
            raise AccessError(_('Configure an analytic account before opening accounting results.'))
        domain = self._actual_lines_domain()
        # Materialize only actor-visible IDs for a serializable native action.
        # The resulting list/form views apply native ACL and rules again.
        lines = self.env['account.analytic.line'].search(domain)
        return {
            'type': 'ir.actions.act_window',
            'name': _('Accessible Posted Analytic Items'),
            'res_model': 'account.analytic.line',
            'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('id', 'in', lines.ids)],
            'context': {'default_analytic_plan_id': self.analytic_account_id.plan_id.id,
                        'analytic_plan_id': self.analytic_account_id.plan_id.id},
        }

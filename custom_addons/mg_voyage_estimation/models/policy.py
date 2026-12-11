"""Explicit, version-preserving commercial TCE methodology; never accounting profit."""
from odoo import api, Command, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class VoyageTCEPolicy(models.Model):
    _name = 'mg.voyage.tce.policy'
    _inherit = 'mg.company.mixin'
    _description = 'Voyage TCE Calculation Policy'
    _order = 'name, id'
    _check_company_auto = True

    name = fields.Char(required=True)
    definition = fields.Text(required=True,
        help='Explain the operating model, contractual interpretation and costs deducted. TCE is not net profit.')
    active = fields.Boolean(default=True)
    denominator = fields.Selection([('total_days', 'Total Voyage Days'), ('sea_days', 'Sea Days')],
        required=True, help='Choose an explicit denominator; no financial methodology is supplied by default.')
    include_bunker = fields.Boolean()
    cost_category_ids = fields.Many2many('mg.reference.type', 'mg_tce_policy_cost_rel',
        'policy_id', 'category_id', check_company=True, domain=[('kind', '=', 'cost')])
    effective_from = fields.Date(required=True)
    effective_until = fields.Date(help='Inclusive end date; empty means open ended.')
    locked = fields.Boolean(readonly=True, copy=False, default=False,
        help='The methodology becomes immutable after its first completed independent approval.')
    use_revision = fields.Integer(readonly=True, copy=False, default=0)

    def _method_fields(self):
        return {'name', 'definition', 'denominator', 'include_bunker', 'cost_category_ids',
                'effective_from', 'effective_until', 'company_id'}

    def _check_category_commands(self, commands):
        for command in commands or []:
            if not isinstance(command, (tuple, list)) or not command or command[0] not in (
                    Command.SET, Command.LINK, Command.UNLINK, Command.CLEAR):
                raise ValidationError(_('Select existing cost categories; maintain their definitions separately.'))

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if {'locked', 'use_revision'} & values.keys():
                raise AccessError(_('TCE methodology usage evidence is server controlled.'))
            values.update(locked=False, use_revision=0)
            commands = values.get('cost_category_ids', self.default_get(['cost_category_ids']).get('cost_category_ids', []))
            self._check_category_commands(commands)
            values['cost_category_ids'] = commands
        return super().create(vals_list)

    def write(self, values):
        self.check_access('write')
        if {'locked', 'use_revision'} & values.keys():
            raise AccessError(_('TCE methodology usage evidence is server controlled.'))
        self.lock_for_update()
        if 'company_id' in values and any(policy.company_id.id != values['company_id'] for policy in self):
            raise UserError(_('A calculation methodology cannot move between legal entities.'))
        if self._method_fields() & values.keys() and any(policy.locked for policy in self):
            raise UserError(_('This TCE methodology has approved results. Create another policy for revised terms.'))
        if 'cost_category_ids' in values:
            self._check_category_commands(values['cost_category_ids'])
        return super().write(values)

    @api.constrains('effective_from', 'effective_until', 'cost_category_ids', 'company_id')
    def _check_method(self):
        for policy in self:
            if policy.effective_until and policy.effective_until < policy.effective_from:
                raise ValidationError(_('The TCE methodology end cannot precede its start.'))
            policy.cost_category_ids.check_access('read')
            if any(category.kind != 'cost' or category.company_id != policy.company_id
                   for category in policy.cost_category_ids):
                raise ValidationError(_('Use cost categories belonging to the methodology company.'))

    def _method_snapshot(self):
        self.ensure_one()
        self.check_access('read')
        policy = self.with_context(lang=False)
        # Archiving and technical serialization counters do not rewrite history.
        return {'id': policy.id, 'name': policy.name, 'definition': policy.definition,
            'company_id': policy.company_id.id, 'denominator': policy.denominator,
            'include_bunker': policy.include_bunker,
            'cost_category_ids': sorted(policy.cost_category_ids.ids),
            'effective_from': fields.Date.to_string(policy.effective_from),
            'effective_until': fields.Date.to_string(policy.effective_until)}

    def _lock_for_estimate(self, estimate, freeze=False):
        """Serialize formula edits with approval, without granting policy configuration rights."""
        self.ensure_one()
        estimate.ensure_one()
        estimate.check_access('write')
        self.check_access('read')
        if estimate.tce_policy_id != self or estimate.company_id != self.company_id:
            raise AccessError(_('The calculation methodology must belong to this estimate.'))
        if freeze and (estimate.state != 'approved' or not estimate.approval_valid):
            raise AccessError(_('Only a completed independent estimate approval can freeze methodology.'))
        self.lock_for_update()
        # Narrow elevation: only a typed usage counter and irreversible lock.
        # Approvers need read access to methodology, not permission to configure it.
        values = {'use_revision': self.use_revision + 1}
        if freeze:
            values['locked'] = True
        super(VoyageTCEPolicy, self.sudo()).write(values)
        self.flush_recordset(['use_revision', 'locked'])

    @api.ondelete(at_uninstall=False)
    def _prevent_used_delete(self):
        if any(policy.locked for policy in self):
            raise UserError(_('Archive used TCE methodologies to preserve approved commercial results.'))

"""Versioned vessel agreements and explicit contractual responsibilities.

Activation records a business authorization once. Contractual effectiveness then
follows the declared dates and amendment cutover, not a later approval expiry.
No contract type supplies a default party, cost allocation or accounting entry.
"""
from odoo import api, Command, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


AGREEMENT_TYPES = [
    ('owned', 'Owned Vessel'), ('time_charter_in', 'Time Charter In'),
    ('time_charter_out', 'Time Charter Out'), ('voyage_charter_in', 'Voyage Charter In'),
    ('voyage_charter_out', 'Voyage Charter Out'), ('bareboat', 'Bareboat Charter'),
    ('managed', 'Managed Vessel'), ('commercial_management', 'Commercial Management'),
    ('technical_management', 'Technical Management'), ('coa', 'Contract of Affreightment'),
]
PARTY_ROLES = [
    ('legal_owner', 'Legal Owner'), ('beneficial_owner', 'Beneficial Owner'),
    ('commercial_operator', 'Commercial Operator'), ('technical_manager', 'Technical Manager'),
    ('commercial_manager', 'Commercial Manager'), ('ism_company', 'ISM Company'),
    ('crew_manager', 'Crew Responsibility'), ('bunker', 'Bunker Responsibility'),
    ('ports', 'Port Responsibility'), ('maintenance', 'Maintenance Responsibility'),
    ('insurance', 'Insurance Responsibility'),
]
RESPONSIBILITY_FIELDS = {
    'vessel_id', 'cost_category_id', 'responsible_partner_id', 'cost_bearer_id',
    'payer_id', 'revenue_beneficiary_id', 'rebillable', 'rebill_to_id', 'company_id',
}


class VesselAgreement(models.Model):
    _name = 'mg.vessel.agreement'
    _inherit = 'mg.approval.mixin'
    _description = 'Versioned Vessel Ownership and Management Agreement'
    _order = 'reference, version_number desc, id desc'
    _check_company_auto = True

    reference = fields.Char(required=True, index=True, copy=False, tracking=True)
    version_number = fields.Integer(default=1, readonly=True, copy=False)
    previous_version_id = fields.Many2one('mg.vessel.agreement', readonly=True,
        check_company=True, ondelete='restrict', copy=False)
    agreement_type = fields.Selection(AGREEMENT_TYPES, required=True, tracking=True)
    vessel_ids = fields.Many2many('mg.vessel', 'mg_agreement_vessel_rel',
        'agreement_id', 'vessel_id', check_company=True, string='Covered Vessels')
    effective_from = fields.Date(required=True, tracking=True)
    effective_until = fields.Date(tracking=True, help='Inclusive contractual end date; empty means open ended.')
    amendment_reason = fields.Text(copy=False)
    party_ids = fields.One2many('mg.vessel.agreement.party', 'agreement_id', copy=False)
    responsibility_ids = fields.One2many('mg.vessel.responsibility', 'agreement_id', copy=False)
    activated_by_id = fields.Many2one('res.users', readonly=True, ondelete='restrict', copy=False)
    activated_at = fields.Datetime(readonly=True, copy=False)
    superseded_on = fields.Date(readonly=True, copy=False,
        help='Exclusive cutover to an approved amendment; original contractual dates remain unchanged.')
    amendment_revision = fields.Integer(default=0, readonly=True, copy=False)
    state = fields.Selection(selection_add=[('active', 'Activated'), ('superseded', 'Superseded')],
        ondelete={'active': 'set default', 'superseded': 'set default'})
    _series_version_unique = models.Constraint('UNIQUE(company_id, reference, version_number)',
        'This agreement reference and version already exist in this company.')

    def _agreement_protected_fields(self):
        return {'version_number', 'previous_version_id', 'activated_by_id', 'activated_at',
                'superseded_on', 'amendment_revision'}

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {
            'name', 'reference', 'version_number', 'previous_version_id', 'agreement_type',
            'vessel_ids', 'effective_from', 'effective_until', 'amendment_reason',
            'party_ids', 'responsibility_ids',
        }

    def _approval_child_fields(self, field_name):
        if field_name == 'vessel_ids':
            return {'company_id'}
        if field_name == 'party_ids':
            return {'vessel_id', 'role', 'partner_id', 'company_id'}
        if field_name == 'responsibility_ids':
            return RESPONSIBILITY_FIELDS
        return super()._approval_child_fields(field_name)

    def _check_vessel_commands(self, commands):
        """Link existing authorized assets; never edit an asset via contract terms."""
        target_ids = set()
        for command in commands or []:
            if not isinstance(command, (list, tuple)) or not command:
                raise ValidationError(_('Select covered vessels using relation commands.'))
            if command[0] == Command.SET:
                target_ids.update(command[2])
            elif command[0] == Command.LINK:
                target_ids.add(command[1])
            elif command[0] not in (Command.CLEAR, Command.UNLINK):
                raise ValidationError(_('Create or edit vessel assets in the vessel register before linking them.'))
        if any(type(value) is not int or value <= 0 for value in target_ids):
            raise ValidationError(_('Select valid covered vessel identifiers.'))
        if target_ids:
            vessels = self.env['mg.vessel'].browse(target_ids).exists()
            if len(vessels) != len(target_ids):
                raise ValidationError(_('A covered vessel does not exist.'))
            vessels.check_access('write')

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if self._agreement_protected_fields() & values.keys():
                raise AccessError(_('Agreement versions and activation evidence are server controlled.'))
            values.update(version_number=1, previous_version_id=False, activated_by_id=False,
                activated_at=False, superseded_on=False, amendment_revision=0)
            commands = values.get('vessel_ids', self.default_get(['vessel_ids']).get('vessel_ids', []))
            self._check_vessel_commands(commands)
            values['vessel_ids'] = commands
            reference = values.get('reference') or self.env.context.get('default_reference')
            company = self.env['res.company'].browse(values.get('company_id') or self.env.company.id)
            if not self.env.su and company not in self.env.companies:
                raise AccessError(_('Create an agreement only within your enabled companies.'))
            if reference and self.sudo().search_count([('company_id', '=', company.id),
                    ('reference', '=', reference)], limit=1):
                raise UserError(_('This contract reference already exists. Use its amendment workflow.'))
            if reference and values.get('name', 'New') == 'New':
                values['name'] = '%s / v1' % reference
        records = super().create(vals_list)
        records.mapped('vessel_ids').check_access('write')
        return records

    def write(self, values):
        if self._agreement_protected_fields() & values.keys():
            raise AccessError(_('Agreement versions and activation evidence are server controlled.'))
        if 'reference' in values and any(record.reference != values['reference'] for record in self):
            raise UserError(_('The contract reference is permanent. Create a new agreement for a different contract.'))
        if 'company_id' in values and any(record.company_id.id != values['company_id'] for record in self):
            raise UserError(_('An agreement and its history cannot be transferred to another company.'))
        if self._approval_material_fields() & values.keys():
            self.check_access('write')
            self.lock_for_update()
            if any(record.state not in ('draft', 'rejected') for record in self):
                raise UserError(_('Return an unactivated agreement to draft, or create an amendment to activated terms.'))
        if 'vessel_ids' in values:
            self._check_vessel_commands(values['vessel_ids'])
        result = super().write(values)
        if 'vessel_ids' in values:
            self.mapped('vessel_ids').check_access('write')
        return result

    @api.constrains('effective_from', 'effective_until', 'vessel_ids', 'party_ids', 'responsibility_ids')
    def _check_agreement_terms(self):
        for record in self:
            if record.effective_until and record.effective_until < record.effective_from:
                raise ValidationError(_('The agreement end cannot precede its start.'))
            if (record.party_ids.vessel_id | record.responsibility_ids.vessel_id) - record.vessel_ids:
                raise ValidationError(_('Every responsibility and party must refer to a covered vessel.'))

    def _write_lifecycle_metadata(self, values):
        if set(values) - self._agreement_protected_fields():
            raise AccessError(_('Only typed agreement lifecycle metadata may be changed internally.'))
        self.check_access('write')
        return super().write(values)

    def _lock_series(self):
        self.ensure_one()
        self.check_access('write')
        # Fixed identity lookup only: hidden historical versions must not permit
        # an independently selected series root or a stale version allocation.
        root_id = self.sudo().search([('company_id', '=', self.company_id.id),
            ('reference', '=', self.reference)], order='version_number, id', limit=1).id
        root = self.browse(root_id)
        root.check_access('write')
        root.lock_for_update()
        root._write_lifecycle_metadata({'amendment_revision': root.amendment_revision + 1})
        root.flush_recordset(['amendment_revision'])
        self.lock_for_update()
        ids = self.sudo().search([('company_id', '=', self.company_id.id),
            ('reference', '=', self.reference)], order='version_number, id').ids
        series = self.browse(ids)
        series.check_access('write')
        return series

    def action_revise_draft(self):
        self._transition('draft', {'pending', 'approved', 'rejected'})
        return True

    def action_reset_approval(self):
        self.check_access('write')
        if any(record.state == 'cancelled' for record in self):
            raise UserError(_('Cancelled contract versions remain historical. Create a new amendment.'))
        return super().action_reset_approval()

    def action_activate(self):
        if not self.env.su and not self.env.user.has_group('mg_vessel_management.group_agreement_manager'):
            raise AccessError(_('Explicit vessel agreement manager permission is required to activate terms.'))
        for record in self:
            series = record._lock_series()
            if record.state != 'approved':
                raise UserError(_('Only an independently approved agreement can be activated.'))
            record._require_approved()
            record._check_company()
            if not record.vessel_ids:
                raise UserError(_('Select at least one covered vessel.'))
            record.vessel_ids.check_access('write')
            record.party_ids._check_line_terms()
            record.responsibility_ids._check_line_terms()
            record.party_ids._check_company()
            record.responsibility_ids._check_company()
            if (record.vessel_ids - record.party_ids.vessel_id
                    or record.vessel_ids - record.responsibility_ids.vessel_id):
                raise UserError(_('Every covered vessel needs explicit parties and at least one cost responsibility.'))
            previous = record.previous_version_id
            published = series.filtered(lambda item: item.state in ('active', 'superseded'))
            if previous:
                if (previous.state != 'active' or published[-1:] != previous
                        or record.effective_from <= previous.effective_from):
                    raise UserError(_('Activate an amendment only after the latest activated predecessor and a later start date.'))
                previous._write_lifecycle_metadata({'superseded_on': record.effective_from})
                previous._transition('superseded', {'active'})
            elif published:
                raise UserError(_('This contract already has activated terms. Use the amendment workflow.'))
            record._write_lifecycle_metadata({'activated_by_id': self.env.uid,
                'activated_at': fields.Datetime.now()})
            record._transition('active', {'approved'})
            record._log_event('agreement_activated', 'Version %s; previous record %s' % (
                record.version_number, previous.id or 0))
        return True

    def action_new_version(self):
        self.ensure_one()
        self.check_access('write')
        if self.state != 'active':
            raise UserError(_('Create an amendment from the latest activated agreement.'))
        return {'type': 'ir.actions.act_window', 'name': _('Agreement Amendment'),
            'res_model': 'mg.vessel.agreement.amendment', 'view_mode': 'form',
            'views': [(False, 'form')], 'target': 'new',
            'context': {'default_agreement_id': self.id}}

    def _create_amendment(self, effective_from, effective_until, reason):
        self.ensure_one()
        series = self._lock_series()
        start = fields.Date.to_date(effective_from)
        end = fields.Date.to_date(effective_until) if effective_until else False
        if (self.state != 'active' or not start or start <= self.effective_from
                or (end and end < start) or not reason or not reason.strip()):
            raise UserError(_('An amendment needs the latest activated agreement, a later start, valid dates and a reason.'))
        if series.filtered(lambda item: item.version_number > self.version_number and item.state != 'cancelled'):
            raise UserError(_('Complete or cancel the outstanding amendment before creating another version.'))
        self.vessel_ids.check_access('write')
        number = max(series.mapped('version_number')) + 1
        names = self._approval_material_fields() - {'party_ids', 'responsibility_ids', 'vessel_ids',
            'name', 'reference', 'version_number', 'previous_version_id', 'effective_from', 'effective_until',
            'amendment_reason', 'approval_emergency_reason'}
        values = {}
        for name in names:
            if name not in self._fields:
                continue
            field = self._fields[name]
            if field.type not in ('many2many', 'one2many', 'binary'):
                values[name] = self[name].id if field.type == 'many2one' else self[name]
        values.update(name='%s / v%s' % (self.reference, number), reference=self.reference,
            version_number=number, previous_version_id=self.id, effective_from=start,
            effective_until=end, amendment_reason=reason.strip(),
            vessel_ids=[Command.set(self.vessel_ids.ids)], approval_emergency_reason=False,
            activated_by_id=False, activated_at=False, superseded_on=False, amendment_revision=0)
        # Typed internal construction intentionally bypasses only this class's
        # public version1 guard. Native create permissions and approval guards run.
        amended = super(VesselAgreement, self).create([values])
        for line in self.party_ids:
            self.env['mg.vessel.agreement.party'].create({'agreement_id': amended.id,
                'company_id': amended.company_id.id, 'vessel_id': line.vessel_id.id,
                'role': line.role, 'partner_id': line.partner_id.id})
        for line in self.responsibility_ids:
            copy_values = {'agreement_id': amended.id, 'company_id': amended.company_id.id}
            for name in RESPONSIBILITY_FIELDS - {'company_id'}:
                copy_values[name] = line[name].id if line._fields[name].type == 'many2one' else line[name]
            self.env['mg.vessel.responsibility'].create(copy_values)
        amended._log_event('agreement_amendment_created', 'Previous record %s' % self.id)
        return amended

    def copy(self, default=None):
        raise UserError(_('Use the agreement amendment workflow to preserve contract version history.'))


class AgreementLine(models.AbstractModel):
    _name = 'mg.vessel.agreement.line.mixin'
    _inherit = 'mg.company.mixin'
    _description = 'Agreement Version Line Integrity'
    _check_company_auto = True

    agreement_id = fields.Many2one('mg.vessel.agreement', required=True, check_company=True,
        ondelete='cascade', index=True)
    vessel_id = fields.Many2one('mg.vessel', required=True, check_company=True,
        ondelete='restrict', index=True)

    @api.model_create_multi
    def create(self, vals_list):
        parents = self.env['mg.vessel.agreement']
        targets = self.env['mg.vessel']
        defaults = self.default_get(['agreement_id', 'vessel_id'])
        for values in vals_list:
            for name in ('agreement_id', 'vessel_id'):
                values.setdefault(name, defaults.get(name))
            parent = self.env['mg.vessel.agreement'].browse(values.get('agreement_id')).exists()
            vessel = self.env['mg.vessel'].browse(values.get('vessel_id')).exists()
            if not parent or not vessel:
                raise ValidationError(_('A valid agreement and covered vessel are required.'))
            parent.check_access('write')
            vessel.check_access('write')
            if vessel not in parent.vessel_ids:
                raise ValidationError(_('The line vessel must belong to the agreement.'))
            if values.get('company_id', parent.company_id.id) != parent.company_id.id:
                raise ValidationError(_('The line company must match its agreement.'))
            values['company_id'] = parent.company_id.id
            parents |= parent
            targets |= vessel
        parents.lock_for_update()
        if any(parent.state not in ('draft', 'rejected') for parent in parents):
            raise UserError(_('Only draft agreement terms can be changed.'))
        parents._approval_touch_content()
        return super().create(vals_list)

    def write(self, values):
        self.check_access('write')
        if {'agreement_id', 'company_id'} & values.keys():
            raise UserError(_('Agreement lines cannot be reassigned or transferred between companies.'))
        parents = self.agreement_id
        parents.check_access('write')
        parents.lock_for_update()
        if any(parent.state not in ('draft', 'rejected') for parent in parents):
            raise UserError(_('Only draft agreement terms can be changed.'))
        if values.get('vessel_id'):
            target = self.env['mg.vessel'].browse(values['vessel_id'])
            target.check_access('write')
            if any(target not in parent.vessel_ids for parent in parents):
                raise ValidationError(_('The line vessel must belong to the agreement.'))
        parents._approval_touch_content()
        return super().write(values)

    def unlink(self):
        self.check_access('unlink')
        parents = self.agreement_id
        parents.check_access('write')
        parents.lock_for_update()
        if any(parent.state not in ('draft', 'rejected') for parent in parents):
            raise UserError(_('Activated or submitted agreement lines cannot be deleted.'))
        parents._approval_touch_content()
        return super().unlink()

    @api.constrains('agreement_id', 'vessel_id', 'company_id')
    def _check_line_terms(self):
        for line in self:
            if line.vessel_id not in line.agreement_id.vessel_ids or line.company_id != line.agreement_id.company_id:
                raise ValidationError(_('Agreement line scope and company must match the parent agreement.'))


class AgreementParty(models.Model):
    _name = 'mg.vessel.agreement.party'
    _inherit = 'mg.vessel.agreement.line.mixin'
    _description = 'Explicit Vessel Agreement Party'
    _rec_name = 'partner_id'

    role = fields.Selection(PARTY_ROLES, required=True)
    partner_id = fields.Many2one('res.partner', required=True, check_company=True, ondelete='restrict')
    _party_unique = models.Constraint('UNIQUE(agreement_id, vessel_id, role)',
        'A vessel role must have one explicit party in this agreement version.')


class VesselResponsibility(models.Model):
    _name = 'mg.vessel.responsibility'
    _inherit = 'mg.vessel.agreement.line.mixin'
    _description = 'Contractual Vessel Cost Responsibility'
    _rec_name = 'cost_category_id'

    cost_category_id = fields.Many2one('mg.reference.type', required=True, check_company=True,
        ondelete='restrict', domain=[('kind', '=', 'cost')])
    responsible_partner_id = fields.Many2one('res.partner', required=True, check_company=True, ondelete='restrict')
    cost_bearer_id = fields.Many2one('res.partner', required=True, check_company=True, ondelete='restrict')
    payer_id = fields.Many2one('res.partner', required=True, check_company=True, ondelete='restrict')
    revenue_beneficiary_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    rebillable = fields.Boolean()
    rebill_to_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    _responsibility_unique = models.Constraint('UNIQUE(agreement_id, vessel_id, cost_category_id)',
        'A cost category must have one explicit responsibility per vessel and agreement version.')

    @api.constrains('cost_category_id', 'rebillable', 'rebill_to_id', 'agreement_id', 'vessel_id', 'company_id')
    def _check_line_terms(self):
        super()._check_line_terms()
        for line in self:
            if line.cost_category_id.kind != 'cost':
                raise ValidationError(_('Select a cost classification for contractual responsibility.'))
            if line.rebillable and not line.rebill_to_id:
                raise ValidationError(_('A rebillable cost requires an explicit rebill recipient.'))
            if not line.rebillable and line.rebill_to_id:
                raise ValidationError(_('Clear the rebill recipient when the cost is not rebillable.'))

    @api.model
    def resolve_for(self, vessel_id, cost_category_id, on_date, agreement_id=False):
        if type(vessel_id) is not int or type(cost_category_id) is not int:
            raise ValidationError(_('Use valid vessel and cost category identifiers.'))
        vessel = self.env['mg.vessel'].browse(vessel_id).exists()
        category = self.env['mg.reference.type'].browse(cost_category_id).exists()
        if not vessel or not category:
            raise ValidationError(_('The vessel or cost classification does not exist.'))
        vessel.check_access('read')
        category.check_access('read')
        if vessel.company_id not in self.env.companies or category.company_id != vessel.company_id or category.kind != 'cost':
            raise AccessError(_('Resolve contractual responsibility only within the vessel company and cost scope.'))
        try:
            day = fields.Date.to_date(on_date)
        except (AssertionError, TypeError, ValueError) as exc:
            raise ValidationError(_('Provide a valid contractual event date.')) from exc
        if not day:
            raise ValidationError(_('Provide a contractual event date.'))
        domain = [('company_id', '=', vessel.company_id.id), ('vessel_id', '=', vessel.id),
            ('cost_category_id', '=', category.id), ('agreement_id.state', 'in', ['active', 'superseded']),
            ('agreement_id.effective_from', '<=', day),
            '|', ('agreement_id.effective_until', '=', False), ('agreement_id.effective_until', '>=', day),
            '|', ('agreement_id.superseded_on', '=', False), ('agreement_id.superseded_on', '>', day)]
        if agreement_id:
            if type(agreement_id) is not int:
                raise ValidationError(_('Use a valid agreement identifier.'))
            agreement = self.env['mg.vessel.agreement'].browse(agreement_id).exists()
            agreement.check_access('read')
            if not agreement or agreement.company_id != vessel.company_id:
                raise AccessError(_('The selected agreement must belong to the vessel company.'))
            domain.append(('agreement_id.reference', '=', agreement.reference))
        # Scope-fixed existence/ID lookup only. Invisible competing agreements
        # must fail closed rather than silently choosing the one visible row.
        ids = self.sudo().search(domain, limit=2).ids
        candidates = self.browse(ids)
        candidates.check_access('read')
        candidates.agreement_id.check_access('read')
        if len(candidates) != 1:
            raise UserError(_('Exactly one effective contractual responsibility must match; select the contract or review missing/ambiguous terms.'))
        line = candidates[0]
        line._check_company()
        line._check_line_terms()
        result = {'agreement_id': line.agreement_id.id, 'reference': line.agreement_id.reference,
            'version_number': line.agreement_id.version_number, 'vessel_id': vessel.id,
            'cost_category_id': category.id, 'on_date': fields.Date.to_string(day)}
        for name in RESPONSIBILITY_FIELDS - {'vessel_id', 'cost_category_id', 'company_id'}:
            result[name] = line[name].id if line._fields[name].type == 'many2one' else line[name]
        return result

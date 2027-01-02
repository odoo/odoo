from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError


SECURITY_GROUP_XMLIDS = (
    'mg_maritime_security.group_vessel_restricted',
    'mg_maritime_security.group_fleet_wide',
)


def _system_actor(env):
    return env.su or env.user.has_group('base.group_system')


def _scope_administrator(env):
    return _system_actor(env) or env.user.has_group('mg_maritime_governance.group_governance_officer')


def _membership_ids(initial, commands):
    """Only membership operations belong in user/group membership fields."""
    result = set(initial)
    for command in commands:
        operation = command[0]
        if operation == 4:
            result.add(command[1])
        elif operation == 3:
            result.discard(command[1])
        elif operation == 5:
            result.clear()
        elif operation == 6:
            result = set(command[2])
        else:
            raise AccessError(_('Create or edit access-group definitions separately from membership changes.'))
    return result


def _security_groups(env):
    return env['res.groups'].browse([
        group.id for xmlid in SECURITY_GROUP_XMLIDS
        if (group := env.ref(xmlid, raise_if_not_found=False))
    ])


def _effective_group_ids(env, direct_ids):
    # Group structure is permission metadata only; no user or business payload
    # is returned from this narrow inspection.
    groups = env['res.groups'].sudo().browse(direct_ids)
    return set((groups | groups.all_implied_ids).ids)


class Users(models.Model):
    _inherit = 'res.users'

    mg_allowed_vessel_ids = fields.Many2many(
        'mg.vessel', 'mg_maritime_user_vessel_rel', 'user_id', 'vessel_id',
        string='Assigned Maritime Vessels', copy=False, groups='mg_logistics_core.group_logistics_user',
        help='Static vessel assignments. The Assigned Vessels Only role activates this restriction; company rules always remain in force.')

    @property
    def SELF_READABLE_FIELDS(self):
        return super().SELF_READABLE_FIELDS + ['mg_allowed_vessel_ids']

    def _mg_check_scope_administration(self):
        if not _scope_administrator(self.env):
            raise AccessError(_('Only a settings administrator or governance officer may change vessel access.'))
        if not _system_actor(self.env) and self.env.user in self:
            raise AccessError(_('A governance officer cannot change their own vessel access.'))

    def _mg_check_security_group_change(self, values):
        if 'group_ids' not in values or _system_actor(self.env):
            return
        protected = set(_security_groups(self.env).ids)
        for user in self:
            before = _effective_group_ids(self.env, user.sudo().group_ids.ids)
            after = _effective_group_ids(self.env, _membership_ids(user.sudo().group_ids.ids, values['group_ids']))
            if (before & protected) != (after & protected):
                user._mg_check_scope_administration()

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            assignment = values.get('mg_allowed_vessel_ids', self.env.context.get('default_mg_allowed_vessel_ids'))
            if assignment:
                self._mg_check_scope_administration()
            # Normalize only caller-supplied assignments. Injecting this restricted
            # field on every native user creation would require maritime field
            # access from a settings administrator who manages ordinary users.
            if 'mg_allowed_vessel_ids' in values or 'default_mg_allowed_vessel_ids' in self.env.context:
                values['mg_allowed_vessel_ids'] = assignment or [(5, 0, 0)]
            if not _system_actor(self.env):
                group_ids = values.get('group_ids', self.default_get(['group_ids']).get('group_ids', []))
                prospective = _effective_group_ids(self.env, _membership_ids([], group_ids))
                if prospective & set(_security_groups(self.env).ids):
                    self._mg_check_scope_administration()
        records = super().create(vals_list)
        records._mg_check_assignment_companies()
        if any(values.get('mg_allowed_vessel_ids') for values in vals_list):
            self.env.registry.clear_cache()
        return records

    def write(self, values):
        if 'mg_allowed_vessel_ids' in values:
            self._mg_check_scope_administration()
        self._mg_check_security_group_change(values)
        result = super().write(values)
        if {'mg_allowed_vessel_ids', 'company_ids'} & values.keys():
            self._mg_check_assignment_companies()
            self.env.registry.clear_cache()
        if 'mg_allowed_vessel_ids' in values:
            self._mg_log_access_change('vessel_access_changed')
        return result

    @api.constrains('mg_allowed_vessel_ids', 'company_ids')
    def _mg_check_assignment_companies(self):
        for user in self:
            # Relationship/company IDs only, because a configurator may be
            # narrower than the target user's existing company membership.
            assigned_companies = user.sudo().mg_allowed_vessel_ids.mapped('company_id')
            if assigned_companies - user.sudo().company_ids:
                raise ValidationError(_('Every assigned vessel must belong to one of the user\'s allowed companies.'))

    def _mg_log_access_change(self, event):
        for target in self:
            for company in target.sudo().company_ids:
                # Narrow append-only audit elevation, no before/after personal
                # payload or vessel names; actor is the real initiating user.
                self.env['mg.audit.event'].sudo().create({
                    'company_id': company.id, 'res_model': 'res.users',
                    'res_id': target.id, 'actor_id': self.env.uid,
                    'event': event, 'detail': 'Static maritime vessel assignments changed.',
                })

    def action_set_maritime_vessels(self, vessel_ids):
        """Allowlisted administration operation without granting user-admin ACLs."""
        self.ensure_one()
        self._mg_check_scope_administration()
        self.check_access('read')
        if self.sudo().share or not isinstance(vessel_ids, list) or any(type(value) is not int or value <= 0 for value in vessel_ids):
            raise ValidationError(_('Select an internal user and valid vessel identifiers.'))
        vessels = self.env['mg.vessel'].browse(vessel_ids).exists()
        if len(vessels) != len(set(vessel_ids)):
            raise ValidationError(_('An assigned vessel does not exist.'))
        vessels.check_access('read')
        if not _system_actor(self.env):
            if self.sudo().company_ids - self.env.companies:
                raise AccessError(_('A governance officer may only manage users within their enabled companies.'))
        if vessels.mapped('company_id') - self.sudo().company_ids:
            raise ValidationError(_('Assigned vessels must belong to the target user\'s allowed companies.'))
        # Typed, single-field elevation after explicit actor/target/company
        # authorization. Never forward arbitrary caller values or context flags.
        self.sudo().write({'mg_allowed_vessel_ids': [(6, 0, vessels.ids)]})
        # The single-field change and explicit administration operation are
        # separately attributable to the original environment user.
        self._mg_log_access_change('vessel_access_administered')
        self.env.registry.clear_cache()
        return True


class Groups(models.Model):
    _inherit = 'res.groups'

    @api.model_create_multi
    def create(self, vals_list):
        if not _system_actor(self.env):
            protected = set(_security_groups(self.env).ids)
            for values in vals_list:
                for field in ('implied_ids', 'implied_by_ids'):
                    commands = values.get(field, self.default_get([field]).get(field, []))
                    related = _membership_ids([], commands)
                    if _effective_group_ids(self.env, related) & protected:
                        raise AccessError(_('Only a settings administrator may create vessel-scope group implications.'))
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _mg_protect_security_groups(self):
        if self & _security_groups(self.env):
            raise AccessError(_('Vessel-scope security groups cannot be deleted. Uninstall their addon through the standard administration procedure.'))

    def write(self, values):
        if not _system_actor(self.env):
            protected = set(_security_groups(self.env).ids)
            if set(self.ids) & protected and set(values) - {'user_ids', 'all_user_ids'}:
                raise AccessError(_('Only a settings administrator may alter vessel-scope group definitions.'))
            if {'implied_ids', 'implied_by_ids'} & values.keys():
                affected = _effective_group_ids(self.env, self.ids)
                incoming = set()
                for field in ('implied_ids', 'implied_by_ids'):
                    if field in values:
                        incoming |= _membership_ids([], values[field])
                if (affected | _effective_group_ids(self.env, incoming)) & protected:
                    raise AccessError(_('Only a settings administrator may alter vessel-scope group implications.'))
            for field in ('user_ids', 'all_user_ids'):
                if field not in values:
                    continue
                affected = _effective_group_ids(self.env, self.ids)
                if affected & protected:
                    if not _scope_administrator(self.env):
                        raise AccessError(_('Only a settings administrator or governance officer may alter vessel-scope memberships.'))
                    prospective = _membership_ids(self.sudo().mapped(field).ids, values[field])
                    if self.env.uid in (set(self.sudo().mapped(field).ids) ^ prospective):
                        raise AccessError(_('A governance officer cannot change their own vessel-scope membership.'))
        return super().write(values)

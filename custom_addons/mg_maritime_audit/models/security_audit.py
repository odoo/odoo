"""Audit successful native security mutations without changing their authority.

Snapshots contain identifiers, booleans, permission bits and hashes only. No
login, password, token, API-key description/value/hash or medical data is read.
"""
import hashlib
import json

from odoo import api, models
from odoo.tools.sql import table_exists


USER_PERMISSION_FIELDS = frozenset({
    'group_ids', 'all_group_ids', 'company_id', 'company_ids', 'active', 'role',
    'mg_allowed_vessel_ids',
})
USER_SECRET_MUTATIONS = frozenset({'login', 'password', 'new_password', 'totp_secret'})
GROUP_PERMISSION_FIELDS = frozenset({
    'user_ids', 'all_user_ids', 'implied_ids', 'implied_by_ids',
    'api_key_duration', 'model_access', 'rule_groups',
})
ACL_FIELDS = frozenset({
    'model_id', 'group_id', 'perm_read', 'perm_write', 'perm_create',
    'perm_unlink', 'active',
})
RULE_FIELDS = frozenset({
    'model_id', 'groups', 'domain_force', 'perm_read', 'perm_write',
    'perm_create', 'perm_unlink', 'active',
})
AUDITED_MODELS = frozenset({
    'res.users', 'res.groups', 'ir.model.access', 'ir.rule', 'res.users.apikeys',
})


def _ready(env):
    # Dependency ordering normally guarantees this. The structural check also
    # permits native bootstrap before the inherited audit table is initialized.
    # It cannot be switched off by an RPC/import context key.
    return 'mg.audit.event' in env and table_exists(env.cr, env['mg.audit.event']._table)


def _state(record, names):
    """Return a permission-only snapshot through the caller's native read rights."""
    result = {}
    for name in sorted(names):
        field = record._fields.get(name)
        if name == 'mg_allowed_vessel_ids' and field:
            # Permission relationship IDs only. Native user administrators need
            # not gain vessel business-record access to audit an authorized change.
            result[name] = record.sudo()[name].ids
            continue
        if not field or not record._has_field_access(field, 'read'):
            continue
        value = record[name]
        if name == 'domain_force':
            # A rule may contain arbitrary text; retain evidence without copying
            # user-supplied names or other private information into the log.
            result['domain_sha256'] = hashlib.sha256((value or '').encode()).hexdigest()
        elif field.type == 'many2one':
            result[name] = value.id or False
        elif field.type in ('one2many', 'many2many'):
            result[name] = sorted(value.ids)
        else:
            result[name] = value
    return result


def _user_companies(state):
    return set(state.get('company_ids', [])) | ({state['company_id']} if state.get('company_id') else set())


def _group_companies(record):
    # The model's native permissions govern reading these relationship IDs. An
    # unauthorized write is never attempted merely to create audit evidence.
    return set(record.all_user_ids.company_ids.ids)


def _append(env, model, res_id, event, changed_fields, before, after, companies=()):
    if model not in AUDITED_MODELS:
        raise ValueError('Only reviewed native security models may use this audit helper')
    if not _ready(env):
        return
    company_ids = sorted(set(companies) or {env.company.id})
    detail = json.dumps({
        'changed_fields': sorted(changed_fields), 'before': before, 'after': after,
    }, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
    actor = env.uid
    # Narrow elevation: append one metadata-only event to each company affected
    # by a mutation that has already passed the native model's access checks.
    # Neither source reads nor the source write receive elevated authority.
    env['mg.audit.event'].sudo().create([{
        'company_id': company_id, 'res_model': model, 'res_id': res_id,
        'actor_id': actor, 'event': event, 'detail': detail,
    } for company_id in company_ids])


class Users(models.Model):
    _inherit = 'res.users'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            after = _state(record, USER_PERMISSION_FIELDS)
            _append(self.env, self._name, record.id, 'security.user_created',
                    USER_PERMISSION_FIELDS & set(record._fields), {}, after, _user_companies(after))
        return records

    def write(self, vals):
        touched = set(vals) & (USER_PERMISSION_FIELDS | USER_SECRET_MUTATIONS)
        if not touched or not self:
            return super().write(vals)
        # Never elevate the original operation. Self preference/company switches
        # continue to use Odoo's own safe-field logic and native checks.
        before = {record.id: _state(record, USER_PERMISSION_FIELDS) for record in self}
        result = super().write(vals)
        for record in self:
            after = _state(record, USER_PERMISSION_FIELDS)
            if before[record.id] != after or touched & USER_SECRET_MUTATIONS:
                _append(self.env, self._name, record.id, 'security.user_changed',
                        touched, before[record.id], after,
                        _user_companies(before[record.id]) | _user_companies(after))
        return result

    def unlink(self):
        before = {record.id: _state(record, USER_PERMISSION_FIELDS) for record in self}
        result = super().unlink()
        for record_id, snapshot in before.items():
            _append(self.env, self._name, record_id, 'security.user_deleted',
                    USER_PERMISSION_FIELDS & set(self._fields), snapshot, {}, _user_companies(snapshot))
        return result


class Groups(models.Model):
    _inherit = 'res.groups'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            _append(self.env, self._name, record.id, 'security.group_created',
                    GROUP_PERMISSION_FIELDS & set(record._fields), {},
                    _state(record, GROUP_PERMISSION_FIELDS), _group_companies(record))
        return records

    def write(self, vals):
        touched = set(vals) & GROUP_PERMISSION_FIELDS
        if not touched or not self:
            return super().write(vals)
        before = {record.id: (_state(record, GROUP_PERMISSION_FIELDS), _group_companies(record))
                  for record in self}
        result = super().write(vals)
        for record in self:
            after = _state(record, GROUP_PERMISSION_FIELDS)
            if before[record.id][0] != after:
                _append(self.env, self._name, record.id, 'security.group_changed',
                        touched, before[record.id][0], after,
                        before[record.id][1] | _group_companies(record))
        return result

    def unlink(self):
        before = {record.id: (_state(record, GROUP_PERMISSION_FIELDS), _group_companies(record))
                  for record in self}
        result = super().unlink()
        for record_id, (snapshot, companies) in before.items():
            _append(self.env, self._name, record_id, 'security.group_deleted',
                    GROUP_PERMISSION_FIELDS & set(self._fields), snapshot, {}, companies)
        return result


class ModelAccess(models.Model):
    _inherit = 'ir.model.access'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            _append(self.env, self._name, record.id, 'security.acl_created',
                    ACL_FIELDS, {}, _state(record, ACL_FIELDS))
        return records

    def write(self, vals):
        touched = set(vals) & ACL_FIELDS
        if not touched or not self:
            return super().write(vals)
        before = {record.id: _state(record, ACL_FIELDS) for record in self}
        result = super().write(vals)
        for record in self:
            after = _state(record, ACL_FIELDS)
            if before[record.id] != after:
                _append(self.env, self._name, record.id, 'security.acl_changed', touched, before[record.id], after)
        return result

    def unlink(self):
        before = {record.id: _state(record, ACL_FIELDS) for record in self}
        result = super().unlink()
        for record_id, snapshot in before.items():
            _append(self.env, self._name, record_id, 'security.acl_deleted', ACL_FIELDS, snapshot, {})
        return result


class RecordRules(models.Model):
    _inherit = 'ir.rule'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            _append(self.env, self._name, record.id, 'security.rule_created',
                    RULE_FIELDS, {}, _state(record, RULE_FIELDS))
        return records

    def write(self, vals):
        touched = set(vals) & RULE_FIELDS
        if not touched or not self:
            return super().write(vals)
        before = {record.id: _state(record, RULE_FIELDS) for record in self}
        result = super().write(vals)
        for record in self:
            after = _state(record, RULE_FIELDS)
            if before[record.id] != after:
                _append(self.env, self._name, record.id, 'security.rule_changed', touched, before[record.id], after)
        return result

    def unlink(self):
        before = {record.id: _state(record, RULE_FIELDS) for record in self}
        result = super().unlink()
        for record_id, snapshot in before.items():
            _append(self.env, self._name, record_id, 'security.rule_deleted', RULE_FIELDS, snapshot, {})
        return result


class ApiKeys(models.Model):
    _inherit = 'res.users.apikeys'

    def _generate(self, scope, name, expiration_date):
        key = super()._generate(scope, name, expiration_date)
        # The generated secret is returned untouched and is never passed to the
        # audit serializer; names/descriptions/scopes supplied by users are omitted.
        _append(self.env, 'res.users', self.env.uid, 'security.api_key_generated',
                {'api_key'}, {}, {'user_id': self.env.uid})
        return key

    def unlink(self):
        self.check_access('unlink')
        metadata = {record.id: record.user_id.id for record in self}
        result = super().unlink()
        for key_id, user_id in metadata.items():
            _append(self.env, self._name, key_id, 'security.api_key_removed',
                    {'api_key'}, {'user_id': user_id}, {})
        return result

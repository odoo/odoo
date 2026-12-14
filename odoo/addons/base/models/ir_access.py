import ast
import logging
import typing
from collections import defaultdict
from collections.abc import Iterator

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain
from odoo.orm.environments import AccessRule
from odoo.tools import SQL, frozendict
from odoo.tools.safe_eval import safe_eval, time
from odoo.tools.translate import _lt

_logger = logging.getLogger(__name__)

CRUD_SELECTION = {
    'crud': 'Create, Read, Update, Delete',
    'cru': 'Create, Read, Update',
    'crd': 'Create, Read, Delete',
    'cud': 'Create, Update, Delete',
    'rud': 'Read, Update, Delete',
    'cr': 'Create, Read',
    'cu': 'Create, Update',
    'cd': 'Create, Delete',
    'ru': 'Read, Update',
    'rd': 'Read, Delete',
    'ud': 'Update, Delete',
    'c': 'Create',
    'r': 'Read',
    'u': 'Update',
    'd': 'Delete',
}

IN_SELECTION = {
    'read': frozenset(key for key in CRUD_SELECTION if 'r' in key),
    'write': frozenset(key for key in CRUD_SELECTION if 'u' in key),
    'create': frozenset(key for key in CRUD_SELECTION if 'c' in key),
    'unlink': frozenset(key for key in CRUD_SELECTION if 'd' in key),
}

OPERATION_NAME = {
    'read': _lt("read"),
    'write': _lt("write"),
    'create': _lt("create"),
    'unlink': _lt("delete"),
}

ACCESS_ERROR_MESSAGE = {
    'read': _lt("You are not allowed to access '%(document_kind)s' (%(document_model)s) records."),
    'write': _lt("You are not allowed to modify '%(document_kind)s' (%(document_model)s) records."),
    'create': _lt("You are not allowed to create '%(document_kind)s' (%(document_model)s) records."),
    'unlink': _lt("You are not allowed to delete '%(document_kind)s' (%(document_model)s) records."),
}


class ScopedUser:
    """ The user as seen by access domains when the access scope of the
    environment adjusts its groups: ``all_group_ids`` are the effective groups
    (see :meth:`~odoo.models.BaseModel.with_group`), the rest is the record.

    ``group_ids`` are the effective groups as well, so that domains written on
    the direct groups of the user do not see its real membership.

    Only attribute access is delegated to the record: special methods (``==``,
    ``user[...]``, ``int(user)``, ``iter(user)``, ...) are not, and
    ``isinstance(user, BaseModel)`` is false, so domains must use attributes
    like ``user.id`` and not the user itself.
    """
    __slots__ = ('_user', 'all_group_ids', 'group_ids')

    def __init__(self, user):
        self._user = user
        self.all_group_ids = user.env['res.groups'].browse(user._get_group_ids())
        self.group_ids = self.all_group_ids

    def __getattr__(self, name):
        return getattr(self._user, name)

    def __repr__(self):
        return f"ScopedUser({self._user!r})"


class AccessInfo(typing.NamedTuple):
    """ The data of an ir.access record for a given model, for caching purpose. """
    id: int
    group_id: int  # may be False
    operation: str
    domain: Domain | str


class IrAccess(models.Model):
    """ Access control records with domains. """
    _name = 'ir.access'
    _description = "Access"
    _order = 'model_id, group_id, id'
    _allow_sudo_commands = False

    name = fields.Char(required=True)
    active = fields.Boolean(default=True, help="Only active accesses are taken into account when checking access rights.")
    model_id = fields.Many2one('ir.model', string="Model", required=True, ondelete='cascade', index=True)
    group_id = fields.Many2one('res.groups', string="Group", ondelete='cascade', index=True)
    operation = fields.Selection(
        list(CRUD_SELECTION.items()), required=True,
        help="Which operation(s) this access applies to, a subset of 'crud'.",
    )
    domain = fields.Char(
        help="The operations will only be allowed for records in this domain",
    )

    kind = fields.Selection(
        [('permission', 'Permission'), ('restriction', 'Restriction')],
        compute='_compute_kind', compute_sql='_compute_sql_kind', compute_sudo=True,
        help="Whether this record adds (permission) or restricts (restriction) access to the given model",
    )
    is_standard = fields.Boolean(
        compute='_compute_is_standard',
        compute_sql='_compute_sql_is_standard',
        compute_sudo=True,
        help="Whether the access is defined by a module",
    )
    for_read = fields.Boolean(
        string="Read",
        compute=lambda self: self._compute_for('read'), depends=['operation'],
        compute_sql=lambda self, table: self._compute_sql_for(table, 'read'),
        compute_sudo=False,
        inverse='_inverse_for_operations',
        help="Whether this access record applies for operation 'read'",
    )
    for_write = fields.Boolean(
        string="Update",
        compute=lambda self: self._compute_for('write'), depends=['operation'],
        compute_sql=lambda self, table: self._compute_sql_for(table, 'write'),
        compute_sudo=False,
        inverse='_inverse_for_operations',
        help="Whether this access record applies for operation 'write'",
    )
    for_create = fields.Boolean(
        string="Create",
        compute=lambda self: self._compute_for('create'), depends=['operation'],
        compute_sql=lambda self, table: self._compute_sql_for(table, 'create'),
        compute_sudo=False,
        inverse='_inverse_for_operations',
        help="Whether this access record applies for operation 'create'",
    )
    for_unlink = fields.Boolean(
        string="Delete",
        compute=lambda self: self._compute_for('unlink'), depends=['operation'],
        compute_sql=lambda self, table: self._compute_sql_for(table, 'unlink'),
        compute_sudo=False,
        inverse='_inverse_for_operations',
        help="Whether this access record applies for operation 'unlink'",
    )
    note = fields.Html(string='Note')

    @api.depends('group_id')
    def _compute_kind(self):
        for access in self:
            access.kind = 'permission' if access.group_id else 'restriction'

    def _compute_sql_kind(self, table):
        return SQL(
            "CASE WHEN %s IS NULL THEN %s ELSE %s END",
            table.group_id, 'restriction', 'permission',
        )

    def _compute_is_standard(self):
        xids = self._get_external_ids()
        for access in self:
            access.is_standard = any(
                not xid.startswith(('__export__', '__custom__', 'studio_customization'))
                for xid in xids[access.id]
            )

    def _compute_sql_is_standard(self, table):
        return SQL(
            """ EXISTS (
                    SELECT
                    FROM ir_model_data d
                    WHERE d.model = %s AND d.res_id = %s AND d.module NOT IN %s
                )
            """,
            table._model._name, table.id, ('__export__', '__custom__', 'studio_customization'),
        )

    def _compute_for(self, operation: str):
        field_name = f'for_{operation}'
        operations = IN_SELECTION[operation]
        for access in self:
            access[field_name] = access.operation in operations

    # enables searching, grouping and ordering
    def _compute_sql_for(self, table, operation: str):
        operations = tuple(IN_SELECTION[operation])
        return SQL("%s IN %s", table.operation, operations)

    @api.onchange('for_create', 'for_read', 'for_write', 'for_unlink')
    def _inverse_for_operations(self):
        for access in self:
            access.operation = ''.join((
                'c' if access.for_create else '',
                'r' if access.for_read else '',
                'u' if access.for_write else '',
                'd' if access.for_unlink else '',
            )) or 'r'

    @api.constrains('model_id')
    def _check_model_name(self):
        # Don't allow rules on rules records (this model).
        if any(access.model_id.model == self._name and access.domain for access in self):
            raise ValidationError(self.env._('Accesses with domain can not be applied on model Access itself.'))

    @api.constrains('active', 'domain', 'model_id')
    def _check_domain(self):
        # When validating an access' domain, don't evaluate 'access' conditions,
        # as those involve other ir.access domains, which should are validated
        # separately. This is necessary when upgrading modules, since other
        # ir.access domains may be invalid while the registry is not fully
        # loaded.
        def skip_access(condition):
            if condition.operator == 'access':
                return Domain(condition.field_expr, '!=', False)
            if (
                condition.operator in ('any', 'not any', 'any!', 'not any!')
                and isinstance(condition.value, (list, Domain))
            ):
                subdomain = Domain(condition.value).map_conditions(skip_access)
                return Domain(condition.field_expr, condition.operator, subdomain)
            return condition

        eval_context = self._eval_context()
        for access in self:
            if access.active and access.domain:
                try:
                    domain = safe_eval(access.domain, eval_context)
                    model = self.env[access.model_id.model].sudo()
                    Domain(domain).map_conditions(skip_access).validate(model)
                except Exception as e:  # noqa: BLE001
                    raise ValidationError(self.env._('Invalid domain %(domain)s: %(error)s', domain=access.domain, error=e))

    #
    # access cache invalidation
    #

    @api.model_create_multi
    def create(self, vals_list):
        def with_operation(vals):
            if 'operation' not in vals and (operation := ''.join((
                'c' if vals.get('for_create') else '',
                'r' if vals.get('for_read') else '',
                'u' if vals.get('for_write') else '',
                'd' if vals.get('for_unlink') else '',
            ))):
                return dict(vals, operation=operation)
            return vals

        # process all pending recomputations with current access rights
        self.env._recompute_all()
        vals_list = [with_operation(vals) for vals in vals_list]
        accesses = super().create(vals_list)
        self._clear_caches()
        return accesses

    def write(self, vals):
        # process all pending recomputations with current access rights
        self.env._recompute_all()
        result = super().write(vals)
        if any(self._ids):
            self._clear_caches()
        return result

    @api.ondelete(at_uninstall=True)
    def _unlink_clear_caches(self):
        # process all pending recomputations with current access rights
        self.env._recompute_all()
        return self._clear_caches

    def _clear_caches(self):
        """ Invalidate all the caches related to access rights. """
        self.env.invalidate_all()
        self.env.transaction.invalidate_access_cache()
        self.env.transaction.invalidate_ormcache('stable')

    #
    # Copy and customization
    #

    def customize(self):
        """ Customize some access.  If the access comes from a module,
        deactivate it and edit a copy.
        """
        self.ensure_one()
        if self.is_standard:
            access = self.copy()
            self.active = False
        else:
            access = self
        return {
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': self._name,
            'res_id': access.id,
        }

    #
    # access domains and error messages
    #

    @api.ormcache(cache='stable')
    def _get_all_access(self) -> dict[str, tuple[AccessInfo, ...]]:
        """Return all the active access records as ``AccessInfo`` objects, grouped by model name."""
        accesses = self.sudo().search_fetch(
            [('active', '=', True)],
            ['model_id', 'group_id', 'operation', 'domain'],
            order='id',
        )
        # group accesses by model, and pre-evaluate domains if possible
        result = defaultdict(list)
        env = self.env(su=True)
        for access in accesses:
            model_name = access.model_id.model
            if model_name not in self.env.registry:
                continue
            domain = (access.domain or "").strip()
            try:
                domain = Domain(ast.literal_eval(domain)) if domain else Domain.TRUE
                domain = domain.optimize(env[model_name])
            except ValueError:
                _logger.debug("_get_all_access: failed to evaluate domain", exc_info=True)
            info = AccessInfo(access.id, access.group_id.id, access.operation, domain)
            result[model_name].append(info)

        return frozendict({model_name: tuple(infos) for model_name, infos in result.items()})

    @api.model
    def _get_scope_rules(self, rules) -> tuple[AccessRule, ...]:
        """ Return the given ``(model_name, operations, domain)`` triples as
        access rules, for :meth:`~odoo.models.BaseModel.with_permission` and
        :meth:`~odoo.models.BaseModel.with_restriction`.

        :raise ValueError: if a model, the operations or a domain is not valid,
            or if a domain uses the operator ``'access'``
        :raise TypeError: if a domain is a string
        """
        def check_conditions(domain):
            for condition in domain.iter_conditions():
                if condition.operator == 'access':
                    # it would evaluate the access domain that contains the rule
                    raise ValueError(f"Invalid condition {condition!r}: operator 'access' is not supported")
                if condition.operator in ('any', 'not any', 'any!', 'not any!') and isinstance(condition.value, (list, Domain)):
                    check_conditions(Domain(condition.value))

        result = []
        for model_name, operations, domain in rules:
            if model_name not in self.env:
                raise ValueError(f"Unknown model {model_name!r}")
            if not isinstance(operations, str) or not operations or not set(operations) <= set('crud'):
                raise ValueError(f"Invalid operations {operations!r}, expected a subset of 'crud'")
            if isinstance(domain, str):
                # unlike ir.access, there is no evaluation context
                raise TypeError(f"Invalid domain {domain!r}, expected a list or a Domain")
            model = self.env[model_name].sudo()
            domain = Domain(domain)
            check_conditions(domain)
            domain.validate(model)
            # like the domains of ir.access; this also makes the domain
            # independent from the values given by the caller (e.g. lists)
            domain = domain.optimize(model)
            operations = ''.join(letter for letter in 'crud' if letter in operations)
            result.append(AccessRule(model_name, operations, domain))
        return tuple(result)

    def _get_access_context(self) -> Iterator:
        """ Return the context values that the evaluation of the access domain depends on. """
        yield tuple(self.env.context.get('allowed_company_ids', ()))

    def _eval_context(self):
        """Returns a dictionary to use as evaluation context for access domains.
       Note: ``company_ids`` contains the ids of the activated companies by the
       user with the switch company menu. These companies are filtered and trusted.
        """
        # use an empty context for 'user' to make the domain evaluation
        # independent from the context
        user = self.env.user.with_context({})
        if user and self.env.access_scope.group_ids is not None:
            # domains read the groups of the user: give them the effective ones
            user = ScopedUser(user)
        return {
            'user': user,
            'time': time,
            'company_ids': self.env.companies.ids,
            'company_id': self.env.company.id,
        }

    def _make_model_access_error(self, model_name: str, operation: str) -> AccessError:
        """ Return the exception to be raised in case of access error, if the
        current user has no permission at all to perform ``operation`` on the model.
        """
        operation_error = self.env._(ACCESS_ERROR_MESSAGE[operation]) % dict(  # pylint: disable=gettext-variable
            document_kind=self.env['ir.model']._get(model_name).name or model_name,
            document_model=model_name,
        )

        if self.env.access_scope:
            # the details would describe the user, not the access scope (see AccessScope)
            scope_info = self.env._("This operation is not allowed by the access scope of the current session.")
            return AccessError(f"{operation_error}\n\n{scope_info}")

        groups = self._get_groups_with_access(model_name, operation)
        if groups:
            group_info = self.env._(
                "This operation is allowed for the following groups:\n%(groups_list)s",
                groups_list="\n".join(f"\t- {group.display_name}" for group in groups),
            )
        else:
            group_info = self.env._("No group currently allows this operation.")

        resolution_info = self.env._("Contact your administrator to request access if necessary.")

        message = f"{operation_error}\n\n{group_info}\n\n{resolution_info}"
        return AccessError(message)

    def _get_groups_with_access(self, model_name: str, operation: str) -> models.Model:
        """ Return the groups that provide permissions for ``operation`` on ``model_name``. """
        assert operation in IN_SELECTION, f"Invalid access operation {operation!r} (expected {", ".join(map(repr, IN_SELECTION))}"
        operations = IN_SELECTION[operation]

        # groups that imply some group having some access record for model
        groups = self.env['res.groups'].sudo()
        model = self.env[model_name]
        for access in self._get_all_access().get(model_name, ()):
            if not (access.group_id and access.operation in operations):
                continue
            # extract the necessary 'access' conditions from the access' domain
            domain_access_only = (
                access.domain.map_conditions(lambda c: c if c.operator == 'access' else Domain.TRUE)
                if isinstance(access.domain, Domain) else
                Domain.TRUE
            )
            # domain_access_only is either TRUE, FALSE, an 'access' condition or
            # a logical combination of 'access' conditions
            if domain_access_only.is_false():
                # no group of users can satisfy this domain
                continue

            if domain_access_only.is_true():
                # no 'access' conditions, add the group
                groups |= groups.browse(access.group_id).all_implied_by_ids
                continue

            # 'access' conditions found: for each of them, get all the user
            #  groups satisfying them, logically combine them, and intersect
            #  them with the groups of the access itself
            def groups_satisfying(domain: Domain):
                if domain.is_condition():
                    assert domain.operator == 'access'
                    comodel_name = model._fields[domain.field_expr].comodel_name
                    return self._get_groups_with_access(comodel_name, domain.value)
                if not hasattr(domain, 'OPERATOR'):  # custom domain
                    return all_groups
                if domain.OPERATOR == '|':
                    return groups.browse().union(map(groups_satisfying, domain.children))
                if domain.OPERATOR == '&':
                    g = all_groups
                    for d in domain.children:
                        g &= groups_satisfying(d)
                    return g
                assert domain.OPERATOR == '!'
                return all_groups - groups_satisfying(domain.child)

            all_groups = groups.browse(groups._get_group_definitions().get_all_ids())
            access_groups = groups.browse(access.group_id).all_implied_by_ids
            groups |= access_groups & groups_satisfying(domain_access_only)

        groups = groups.with_prefetch()

        if model._inherits:
            # groups must also have access to all parent models
            # FIXME: does not take into account overrides of method has_access()
            for parent_model_name in model._inherits:
                groups &= self._get_groups_with_access(parent_model_name, operation)

        return groups.sorted()

    def _make_record_access_error(self, records, operation: str) -> AccessError:
        """ Return the exception to be raised in case of access error. """
        _logger.info(
            "Access Denied for operation: %s on record ids: %r, uid: %s, model: %s",
            operation, records.ids[:6], self.env.uid, records._name,
            stack_info=_logger.isEnabledFor(logging.DEBUG),
        )
        self = self.with_context(self.env.user.context_get())  # noqa: PLW0642

        model_name = records._name
        model_description = self.env['ir.model']._get(model_name).name or model_name
        user_description = f"{self.env.user.name} (id={self.env.uid})"
        operation_error = self.env._(
            "Uh-oh! Looks like you have stumbled upon some top-secret records.\n\n"
            "Sorry, %(user)s doesn't have '%(operation)s' access to:",
            user=user_description,
            operation=self.env._(OPERATION_NAME[operation]),  # pylint: disable=gettext-variable
        )
        failing_model = self.env._(
            "- %(description)s (%(model)s)",
            description=model_description, model=model_name,
        )

        if self.env.access_scope:
            # the details would describe the user, not the access scope (see AccessScope)
            scope_info = self.env._("This operation is not allowed by the access scope of the current session.")
            return AccessError(f"{operation_error}\n{failing_model}\n\n{scope_info}")

        resolution_info = self.env._(
            "If you really, really need access, perhaps you can win over your "
            "friendly administrator with a batch of freshly baked cookies."
        )

        # This extended AccessError is only displayed in debug mode.
        # Note that by default, public and portal users do not have the
        # group "base.group_no_one", even if debug mode is enabled, so it is
        # relatively safe here to include the list of accesses and record names.
        accesses = self._get_failed_accesses(records, operation)

        records_sudo = records[:6].sudo()
        company_related = any('company_id' in (access.domain or '') for access in accesses)

        def get_description(record):
            # If the user has access to the company of the record, add this
            # information in the description to help them to change company
            if company_related and 'company_id' in record and record.company_id in self.env.user.company_ids:
                return f'{model_description}, {record.display_name} ({model_name}: {record.id}, company={record.company_id.display_name})'
            return f'{model_description}, {record.display_name} ({model_name}: {record.id})'

        context = None
        if company_related:
            suggested_company = records_sudo._get_redirect_suggested_company()
            if suggested_company and len(suggested_company) > 1:
                resolution_info += "\n\n" + self.env._(
                    "Note: this might be a multi-company issue. "
                    "Switching company may help - in Odoo, not in real life!"
                )
            elif suggested_company and suggested_company in self.env.user.company_ids:
                context = {'suggested_company': {
                    'id': suggested_company.id,
                    'display_name': suggested_company.display_name,
                }}
                resolution_info += "\n\n" + self.env._(
                    "This seems to be a multi-company issue, you might be able "
                    "to access the record by switching to the company: %s.",
                    suggested_company.display_name,
                )
            elif suggested_company:
                resolution_info += "\n\n" + self.env._(
                    "This seems to be a multi-company issue, but you do not "
                    "have access to the proper company to access the record anyhow."
                )

        if self.env.user.has_group('base.group_no_one') and self.env.user._is_internal():
            # this extended AccessError is only displayed in debug mode
            failing_records = '\n'.join(f'- {get_description(record)}' for record in records_sudo)
            access_description = '\n'.join(f'- {access.display_name}' for access in accesses)
            failing_rules = self.env._("Blame the following accesses:\n%s", access_description)
            message = f"{operation_error}\n{failing_records}\n\n{failing_rules}\n\n{resolution_info}"
        else:
            message = f"{operation_error}\n{failing_model}\n\n{resolution_info}"

        # clean up the cache of records prefetched with display_name above
        records.invalidate_recordset()

        exception = AccessError(message)
        if context:
            exception.context = context
        return exception

    def _get_failed_accesses(self, records, operation: str):
        """ Return the access records for the given operation for the current
        user that fail on the given records.

        Can return any permission and/or restriction (since permissions are
        OR-ed together, the entire group succeeds or fails, while restrictions
        are AND-ed and can each fail independently.)
        """
        operations = IN_SELECTION[operation]
        model = records.browse().sudo().with_context(active_test=False)
        eval_context = self._eval_context()

        def eval_domain(access: AccessInfo) -> Domain:
            domain = access.domain
            if isinstance(domain, Domain):
                return domain
            return Domain(safe_eval(domain, eval_context))

        accesses = [
            access
            for access in self._get_all_access().get(model._name, ())
            if access.operation in operations
        ]
        group_ids = set(self.env.user._get_group_ids())

        # first check if the permissions fail for any record (aka if searching
        # on (records, permissions) filters out some of the records)
        permission_domain = Domain.OR([
            *(eval_domain(access) for access in accesses if access.group_id in group_ids),
            *(rule.domain for rule in self.env.access_scope.permissions
              if rule.model_name == model._name and rule.operations in operations),
        ])
        # if all records get returned, the group accesses are not failing
        if len(records.with_env(model.env).filtered_domain(permission_domain)) == len(records):
            group_ids = set()

        # failing accesses are previously selected permissions or any failing restriction
        def is_failing(access: AccessInfo):
            if access.group_id:
                return access.group_id in group_ids
            return len(records.with_env(model.env).filtered_domain(eval_domain(access))) < len(records)

        # FIXME: does not take into account parent model domains (_inherits),
        # the restrictions of the environment and overrides of method has_access()
        return self.sudo().browse(access.id for access in accesses if is_failing(access))

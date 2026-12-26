# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""The Odoo API module defines Odoo Environments.
"""
from __future__ import annotations

import functools
import inspect
import logging
import typing
from collections import defaultdict, deque
from collections.abc import Mapping, MutableMapping
from contextlib import contextmanager, nullcontext
from datetime import UTC
from weakref import ref as weakref
from zoneinfo import ZoneInfo

from odoo.exceptions import AccessError, UserError
from odoo.sql_db import Cursor
from odoo.tools import clean_context, frozendict, reset_cached_properties, OrderedSet, SQL
from odoo.tools.func import deprecated
from odoo.tools.lru import LRU
from odoo.tools.translate import get_translation, get_translated_module, LazyGettext
from odoo.tools.misc import StackMap, SENTINEL

from .registry import _CACHES_BY_KEY, _REGISTRY_CACHES, Registry
from .utils import SUPERUSER_ID

if typing.TYPE_CHECKING:
    from collections.abc import Collection, Iterator
    from datetime import tzinfo
    from weakref import ReferenceType
    from .identifiers import IdType
    from .types import BaseModel, Field

_logger = logging.getLogger('odoo.api')
_logger_signaling = logging.getLogger('odoo.registry')

MAX_FIXPOINT_ITERATIONS = 10
ENVS_SIZE = 20  # used as a reference size in a transaction's environments


class AccessRule:
    """ A permission or restriction on the records of a model matching a domain
    for some operations, like an ``ir.access`` record, given by the code.

    Rules are immutable, as they are part of access scopes; their domain must
    not share mutable values with the caller (see ``ir.access._get_scope_rules``).
    """
    __slots__ = ('_hash', '_key', 'domain', 'model_name', 'operations')

    model_name: str
    operations: str  # a key of CRUD_SELECTION, like 'cru'
    domain: typing.Any  # Domain

    def __init__(self, model_name: str, operations: str, domain):
        # domains are not hashable, but access scopes must be: rules are compared
        # on a key computed once, as scopes are hashed on every access check
        key = (model_name, operations, str(domain))
        for name, value in (
            ('model_name', model_name), ('operations', operations), ('domain', domain),
            ('_key', key), ('_hash', hash(key)),
        ):
            object.__setattr__(self, name, value)

    def __setattr__(self, name, value):
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __delattr__(self, name):
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __hash__(self):
        return self._hash

    def __eq__(self, other):
        return isinstance(other, AccessRule) and self._key == other._key

    def __repr__(self):
        return f"AccessRule({self.model_name!r}, {self.operations!r}, {self.domain!r})"


class AccessScope(typing.NamedTuple):
    """ The adjustments of the access rights of the user of an environment.

    They are made by the methods :meth:`~odoo.models.BaseModel.with_group`,
    :meth:`~odoo.models.BaseModel.with_permission` and
    :meth:`~odoo.models.BaseModel.with_restriction`, and are not part of the
    context, which comes from the clients.  They are immutable and hashable, as
    they are part of the keys of the access caches.
    """
    # the effective groups of the user, fixed by with_group(), even if they
    # equal its own groups; None if the groups are not scoped
    group_ids: tuple[int, ...] | None = None
    # access rules OR-ed with the permissions of the user
    permissions: tuple[AccessRule, ...] = ()
    # access rules AND-ed with the restrictions of the user
    restrictions: tuple[AccessRule, ...] = ()

    def __bool__(self):
        return self.group_ids is not None or bool(self.permissions or self.restrictions)


NO_ACCESS_SCOPE = AccessScope()


class Environment(Mapping[str, "BaseModel"]):
    """ The environment stores various contextual data used by the ORM:

    - :attr:`cr`: the current database cursor (for database queries);
    - :attr:`uid`: the current user id (for access rights checks);
    - :attr:`context`: the current context dictionary (arbitrary metadata);
    - :attr:`su`: whether in superuser mode;
    - :attr:`access_scope`: the adjustments of the access rights of the user.

    It provides access to the registry by implementing a mapping from model
    names to models. It also holds a cache for records, and a data
    structure to manage recomputations.
    """

    cr: Cursor
    uid: int
    context: frozendict
    su: bool
    access_scope: AccessScope
    transaction: Transaction

    def __new__(cls, cr: Cursor, uid: int, context: dict, su: bool = False, access_scope: AccessScope = NO_ACCESS_SCOPE):
        assert isinstance(cr, Cursor)
        access_scope = access_scope or NO_ACCESS_SCOPE
        if uid == SUPERUSER_ID:
            su = True

        # determine transaction object
        transaction = cr.transaction
        if transaction is None:
            if cr._closing:
                _logger.error("The cursor is being closed, but starts a new transaction", stack_info=True)
            transaction = Transaction(Registry(cr.dbname))
            transaction._check_signaling(cr)
            # assign the transaction only when it is correctly initialized
            cr.transaction = transaction

        else:
            # if env already exists, return it
            env = transaction.lookup_env(uid, context, su, access_scope)
            if env is not None:
                return env

        # otherwise create environment, and add it in the set
        self = object.__new__(cls)
        self.cr, self.uid, self.su = cr, uid, su
        self.access_scope = access_scope
        self.context = frozendict(context)
        self.transaction = transaction
        transaction.add_env(self)
        return self

    def __setattr__(self, name: str, value: typing.Any) -> None:
        # once initialized, attributes are read-only
        if name in vars(self):
            raise AttributeError(f"Attribute {name!r} is read-only, call `env()` instead")
        return super().__setattr__(name, value)

    #
    # Mapping methods
    #

    def __contains__(self, model_name) -> bool:
        """ Test whether the given model exists. """
        return model_name in self.registry

    def __getitem__(self, model_name: str) -> BaseModel:
        """ Return an empty recordset from the given model. """
        return self.registry[model_name](self, (), ())

    def __iter__(self):
        """ Return an iterator on model names. """
        return iter(self.registry)

    def __len__(self):
        """ Return the size of the model registry. """
        return len(self.registry)

    def __eq__(self, other):
        return self is other

    def __ne__(self, other):
        return self is not other

    def __hash__(self):
        return object.__hash__(self)

    def __call__(
        self,
        cr: Cursor | None = None,
        user: IdType | BaseModel | None = None,
        context: dict | None = None,
        su: bool | None = None,
        access_scope: AccessScope | None = None,
    ) -> Environment:
        """ Return an environment based on ``self`` with modified parameters.

        The adjustments of the access rights (see :class:`AccessScope`) are kept
        unless the user changes: they only concern the user they were made for.

        :param cr: optional database cursor to change the current cursor
        :param user: optional user/user id to change the current user
        :type user: int or :class:`res.users record<~odoo.addons.base.models.res_users.ResUsers>`
        :param dict context: optional context dictionary to change the current context
        :param bool su: optional boolean to change the superuser mode
        :param access_scope: optional adjustments of the access rights, given
            explicitly whatever the user is (``NO_ACCESS_SCOPE`` resets them)
        :returns: environment with specified args (new or existing one)
        """
        cr = self.cr if cr is None else cr
        uid = self.uid if user is None else int(user)  # type: ignore
        if context is None:
            context = clean_context(self.context) if su and not self.su else self.context
        su = (user is None and self.su) if su is None else su
        if access_scope is None:
            access_scope = self.access_scope if uid == self.uid else NO_ACCESS_SCOPE
        return Environment(cr, uid, context, su, access_scope)

    @typing.overload
    def ref(self, xml_id: str, raise_if_not_found: typing.Literal[True] = True) -> BaseModel:
        ...

    @typing.overload
    def ref(self, xml_id: str, raise_if_not_found: typing.Literal[False]) -> BaseModel | None:
        ...

    def ref(self, xml_id: str, raise_if_not_found: bool = True) -> BaseModel | None:
        """ Return the record corresponding to the given ``xml_id``.

        :param str xml_id: record xml_id, under the format ``<module.id>``
        :param bool raise_if_not_found: whether the method should raise if xml_id is not found
        :returns: record or None
        :raise ValueError: if xml_id wasn't found and ``raise_if_not_found`` is True
        """
        res_model, res_id = self['ir.model.data']._xmlid_to_res_model_res_id(
            xml_id, raise_if_not_found=raise_if_not_found
        )

        if res_id and res_model in self:
            return self[res_model].browse(res_id)
        return None

    @deprecated("Since 21.0, use env.su")
    def is_superuser(self) -> bool:
        """ Return whether the environment is in superuser mode. """
        return self.su

    @deprecated("Since 21.0, use env.su or env.user._is_admin()")
    def is_admin(self) -> bool:
        """ Return whether the current user has group "Access Rights", or is in
            superuser mode. """
        return self.su or self.user._is_admin()

    @deprecated("Since 21.0, use env.su or env.user._is_system()")
    def is_system(self) -> bool:
        """ Return whether the current user has group "Settings", or is in
            superuser mode. """
        return self.su or self.user._is_system()

    @functools.cached_property
    def registry(self) -> Registry:
        """Return the registry associated with the transaction."""
        return self.transaction.registry

    @functools.cached_property
    def _protected(self):
        """Return the protected map of the transaction."""
        return self.transaction.protected

    @property
    def _access_context(self) -> tuple:
        """Return the context values used by the access caches."""
        return (self.uid, self.access_scope, *self['ir.access']._get_access_context())

    @functools.cached_property
    def _access_cache(self):
        """Get the cache for READ access (model -> ids -> bool).

        Storing True means that we have access to the record.
        We store False to avoid worst case complexity when re-checking all
        records in the prefetch: see `Model.__check_access_fill_cache`.
        """
        return self.transaction.access_read[self._access_context]

    def _add_to_access_cache(self, records: BaseModel) -> None:
        """ Patch the read access cache so that the user has access to a record. """
        cache = self._access_cache
        cache[records._name].update(dict.fromkeys(records._ids, True))

    @functools.cached_property
    def user(self) -> BaseModel:
        """Return the current user (as an instance).

        :returns: current user - sudoed
        :rtype: :class:`res.users record<~odoo.addons.base.models.res_users.ResUsers>`"""
        return self(su=True)['res.users'].browse(self.uid)

    @functools.cached_property
    def company(self) -> BaseModel:
        """Return the current company (as an instance).

        If not specified in the context (`allowed_company_ids`),
        fallback on current user main company.

        :raise AccessError: invalid or unauthorized `allowed_company_ids` context key content.
        :return: current company (default=`self.user.company_id`), with the current environment
        :rtype: :class:`res.company record<~odoo.addons.base.models.res_company.ResCompany>`

        .. warning::

            No sanity checks applied in sudo mode!
            When in sudo mode, a user can access any company,
            even if not in his allowed companies.

            This allows to trigger inter-company modifications,
            even if the current user doesn't have access to
            the targeted company.
        """
        company_ids = self.context.get('allowed_company_ids', [])
        if company_ids:
            if not self.su:
                user_company_ids = self.user._get_company_ids()
                if set(company_ids) - set(user_company_ids):
                    raise AccessError(self._("Access to unauthorized or invalid companies."))
            return self['res.company'].browse(company_ids[0])
        return self.user.company_id.with_env(self)

    @functools.cached_property
    def companies(self) -> BaseModel:
        """Return a recordset of the enabled companies by the user.

        If not specified in the context(`allowed_company_ids`),
        fallback on current user companies.

        :raise AccessError: invalid or unauthorized `allowed_company_ids` context key content.
        :return: current companies (default=`self.user.company_ids`), with the current environment
        :rtype: :class:`res.company recordset<~odoo.addons.base.models.res_company.ResCompany>`

        .. warning::

            No sanity checks applied in sudo mode !
            When in sudo mode, a user can access any company,
            even if not in his allowed companies.

            This allows to trigger inter-company modifications,
            even if the current user doesn't have access to
            the targeted company.
        """
        company_ids = self.context.get('allowed_company_ids', [])
        user_company_ids = self.user._get_company_ids()
        if company_ids:
            if not self.su:
                if set(company_ids) - set(user_company_ids):
                    raise AccessError(self._("Access to unauthorized or invalid companies."))
            return self['res.company'].browse(company_ids)
        # By setting the default companies to all user companies instead of the main one
        # we save a lot of potential trouble in all "out of context" calls, such as
        # /mail/redirect or /web/image, etc. And it is not unsafe because the user does
        # have access to these other companies. The risk of exposing foreign records
        # (wrt to the context) is low because all normal RPCs will have a proper
        # allowed_company_ids.
        # Examples:
        #   - when printing a report for several records from several companies
        #   - when accessing to a record from the notification email template
        #   - when loading an binary image on a template
        return self['res.company'].browse(user_company_ids)

    @functools.cached_property
    def website(self) -> BaseModel:
        """Return the current website (as an instance).

        :returns: current website (possibly empty)
        :rtype: :class:`website record<~odoo.addons.base.models.website.Website>`
        """
        return self['website'].browse(self.context.get('website_id'))

    @functools.cached_property
    def tz(self) -> tzinfo:
        """Return the current timezone info, defaults to UTC."""
        timezone = self.context.get('tz') or self.user.tz
        if timezone:
            try:
                return ZoneInfo(timezone)
            except Exception:  # noqa: BLE001
                _logger.debug("Invalid timezone %r", timezone, exc_info=True)
        return UTC

    @functools.cached_property
    def lang(self) -> str | None:
        """Return the current language code."""
        lang = self.context.get('lang')
        if lang and lang != 'en_US' and not self['res.lang']._lang_get(lang):
            # cannot translate here because we do not have a valid language
            raise UserError(f'Invalid language code: {lang}')  # pylint: disable=missing-gettext
        return lang or None

    @functools.cached_property
    def _lang(self) -> str:
        """Return the technical language code of the current context for **model_terms** translated field
        """
        context = self.context
        lang = self.lang or 'en_US'
        if context.get('edit_translations') or context.get('check_translations'):
            lang = '_' + lang
        return lang

    def _(self, source: str | LazyGettext, *args, **kwargs) -> str:
        """Translate the term using current environment's language.

        Usage::

            self.env._("hello world")  # dynamically get module name
            self.env._("hello %s", "test")
            self.env._(LAZY_TRANSLATION)

        :param source: String to translate or lazy translation
        :param args: positional arguments for ``%`` formatting
        :param kwargs: keyword arguments for ``%(name)s`` formatting
            (use either ``args`` or ``kwargs``, not both)
        :return: The translated string
        """
        lang = self.lang or 'en_US'
        if isinstance(source, str):
            assert not (args and kwargs), "Use args or kwargs, not both"
            format_args = args or kwargs
        elif isinstance(source, LazyGettext):
            # translate a lazy text evaluation
            assert not args and not kwargs, "All args should come from the lazy text"
            return source._translate(lang)
        else:
            raise TypeError(f"Cannot translate {source!r}")
        if lang == 'en_US':
            # we ignore the module as en_US is not translated
            return get_translation('base', 'en_US', source, format_args)
        try:
            module = get_translated_module(2)
            return get_translation(module, lang, source, format_args)
        except Exception:  # noqa: BLE001
            _logger.debug('translation went wrong for "%r", skipped', source, exc_info=True)
        return source

    def invalidate_all(self, flush: bool = True) -> None:
        """ Invalidate the cache of all records.

        :param flush: whether pending updates should be flushed before invalidation.
            It is ``True`` by default, which ensures cache consistency.
            Do not use this parameter unless you know what you are doing.
        """
        if flush:
            self.flush_all()
        self.transaction.invalidate_field_data()

    def _recompute_all(self) -> None:
        """ Process all pending computations. """
        for _ in range(MAX_FIXPOINT_ITERATIONS):
            # fields to compute on real records (new records are not recomputed)
            fields_ = [field for field, ids in self.transaction.tocompute.items() if any(ids)]
            if not fields_:
                break
            for field in fields_:
                if ids := self.transaction.tocompute.get(field):
                    field.recompute(self[field.model_name].browse(id_ for id_ in ids if id_))
        else:
            _logger.warning("Too many iterations for recomputing fields!")

    def flush_all(self) -> None:
        """ Flush all pending computations and updates to the database. """
        for _ in range(MAX_FIXPOINT_ITERATIONS):
            self._recompute_all()
            model_names = OrderedSet(field.model_name for field in self._field_dirty)
            if not model_names:
                break
            for model_name in model_names:
                self[model_name].flush_model()
        else:
            _logger.warning("Too many iterations for flushing fields!")

    def is_protected(self, field: Field, record: BaseModel) -> bool:
        """ Return whether `record` is protected against invalidation or
            recomputation for `field`.
        """
        return record.id in self._protected.get(field, ())

    def protected(self, field: Field) -> BaseModel:
        """ Return the recordset for which ``field`` should not be invalidated or recomputed. """
        return self[field.model_name].browse(self._protected.get(field, ()))

    @typing.overload
    def protecting(self, what: Collection[Field], records: BaseModel) -> typing.ContextManager[None]:
        ...

    @typing.overload
    def protecting(self, what: Collection[tuple[Collection[Field], BaseModel]]) -> typing.ContextManager[None]:
        ...

    @contextmanager
    def protecting(self, what, records=None) -> Iterator[None]:
        """ Prevent the invalidation or recomputation of fields on records.
        The parameters are either:

        - ``what`` a collection of fields and ``records`` a recordset, or
        - ``what`` a collection of pairs ``(fields, records)``.
        """
        protected = self._protected
        try:
            protected.pushmap()
            if records is not None:  # convert first signature to second one
                what = [(what, records)]
            ids_by_field = defaultdict(list)
            for fields, what_records in what:
                for field in fields:
                    ids_by_field[field].extend(what_records._ids)

            for field, rec_ids in ids_by_field.items():
                ids = protected.get(field)
                protected[field] = ids.union(rec_ids) if ids else frozenset(rec_ids)
            yield
        finally:
            protected.popmap()

    def fields_to_compute(self) -> Collection[Field]:
        """ Return a view on the field to compute. """
        return self.transaction.tocompute.keys()

    def records_to_compute(self, field: Field) -> BaseModel:
        """ Return the records to compute for ``field``, only the real ones. """
        ids = self.transaction.tocompute.get(field, ())
        return self[field.model_name].browse(id_ for id_ in ids if id_)

    def is_to_compute(self, field: Field, record: BaseModel) -> bool:
        """ Return whether ``field`` must be computed on ``record``. """
        return record.id in self.transaction.tocompute.get(field, ())

    def not_to_compute(self, field: Field, records: BaseModel) -> BaseModel:
        """ Return the subset of ``records`` for which ``field`` must not be computed. """
        ids = self.transaction.tocompute.get(field, ())
        return records.browse(id_ for id_ in records._ids if id_ not in ids)

    def add_to_compute(self, field: Field, records: BaseModel) -> None:
        """ Mark ``field`` to be computed on ``records``. """
        if not records:
            return
        assert field.store and field.compute, "Cannot add to recompute no-store or no-computed field"
        self.transaction.tocompute[field].update(records._ids)

    def remove_to_compute(self, field: Field, records: BaseModel) -> None:
        """ Mark ``field`` as computed on ``records``. """
        if not records:
            return
        ids = self.transaction.tocompute.get(field, None)
        if ids is None:
            return
        ids.difference_update(records._ids)
        if not ids:
            del self.transaction.tocompute[field]

    def cache_key(self, field: Field) -> typing.Any:
        """ Return the cache key of the given ``field``. """
        def get(key, get_context=self.context.get):
            if key == 'company':
                return self.company.id
            elif key == 'uid':
                # the access scope adjusts what the user can do (and see)
                if field.compute_sudo:
                    return (self.uid, self.access_scope) if self.access_scope else self.uid
                return (self.uid, self.su, self.access_scope) if self.access_scope else (self.uid, self.su)
            elif key == 'lang':
                return get_context('lang') or None
            elif key == 'active_test':
                return get_context('active_test', field.context.get('active_test', True))
            else:
                val = get_context(key)
                if type(val) is list:
                    val = tuple(val)
                try:
                    hash(val)
                except TypeError:
                    raise TypeError(
                        "Can only create cache keys from hashable values, "
                        f"got non-hashable value {val!r} at context key {key!r} "
                        f"(dependency of field {field})"
                    ) from None  # we don't need to chain the exception created 2 lines above
                else:
                    return val

        return tuple(get(key) for key in self.registry.field_depends_context[field])

    @functools.cached_property
    def _field_cache_memo(self) -> dict[Field, MutableMapping[IdType, typing.Any]]:
        """Memo for `Field._get_cache(env)`.  Do not use it."""
        return {}

    @functools.cached_property
    def _field_access_memo(self) -> set[Field]:
        """Memo for `model.has_field_access(field, 'read')`.  Do not use it."""
        return set()

    @functools.cached_property
    def _field_dirty(self):
        """ Map fields to set of dirty ids. """
        return self.transaction.field_dirty

    @functools.cached_property
    def _field_depends_context(self):
        return self.registry.field_depends_context

    def execute_query(self, query: SQL) -> list[tuple]:
        """ Execute the given query, fetch its result and return it as a list of
        tuples (or an empty list if no result to fetch). The method
        automatically flushes all the fields in the metadata of the query.
        """
        assert isinstance(query, SQL)
        _, _, fields_to_flush = query._sql_tuple
        if fields_to_flush:
            fnames_to_flush = defaultdict[str, OrderedSet[str]](OrderedSet)
            for field in fields_to_flush:
                fnames_to_flush[field.model_name].add(field.name)
            for model_name, field_names in fnames_to_flush.items():
                self[model_name].flush_model(field_names)
        self.cr.execute(query)
        return [] if self.cr.description is None else self.cr.fetchall()

    def execute_query_dict(self, query: SQL) -> list[dict]:
        """ Execute the given query, fetch its results as a list of dicts.
        The method automatically flushes fields in the metadata of the query.
        """
        rows = self.execute_query(query)
        if not rows:
            return []
        description = self.cr.description
        assert description is not None, "No cr.description, the executed query does not return a table."
        return [
            {column.name: row[index] for index, column in enumerate(description)}
            for row in rows
        ]


class Transaction:
    """ An object holding ORM data structures for a transaction.

    Signaling summary:

    - Creating the first `Environment` for a cursor triggers checks signaling.
    - `cr.commit` signals changes and resets the transaction.
    - `cr.rollback` resets the transaction without signaling.
    - Resetting a transaction checks signaling unless we are closing the
      cursor and won't be using the transaction anymore.

    Notes:

    - `transaction.will_change_registry()` before modifying registry
    - `Registry.new` should be followed by `cr.rollback()`.

    """
    __slots__ = (
        '_Transaction__file_open_tmp_paths', '_recent_envs',
        '_registry_caches__', '_registry_invalidated', '_registry_sequence',
        '_state_stack__', '_weak_envs', '_wrote__',
        'access_read', 'default_env',
        'field_data', 'field_data_patches', 'field_dirty',
        'ormcaches__', 'protected', 'registry', 'tocompute',
    )

    def __init__(self, registry: Registry):
        self.registry = registry
        # recently used environments (maximum 2 * ENVS_SIZE)
        self._recent_envs: deque[Environment] = deque()
        # all environments in order of creation (weak)
        self._weak_envs: list[ReferenceType[Environment]] = []

        # default environment (for flushing)
        self.default_env: Environment | None = None
        self._registry_invalidated: int = 0
        self._registry_sequence = registry.registry_sequence
        # detecting the point from where we started, copy of what is on the Registry
        self._registry_caches__: dict[str, tuple[int, MutableMapping]] = {}
        # current ormcache data for the transaction
        self.ormcaches__: dict[str, CacheLayer] = {}
        # transaction state manipulated by savepoints
        self._state_stack__: list[TransactionState] = []
        # indicates whether updates were done in this transaction,
        # if so, rollback should not update the parent ormcache
        self._wrote__: bool = False
        # There is always one more ormcache layer than the number of state
        # stacks. Therefore the parent of a cache layer when the state stack is
        # empty is the mapping referenced in registry_caches unless that cache
        # has been invalidated.

        # cache data {field: cache_data_managed_by_field} often uses a dict
        # to store a mapping from id to a value, but fields may use this field
        # however they need
        self.field_data = defaultdict["Field", typing.Any](dict)
        # {field: set[id]} stores the fields and ids that are changed in the
        # cache, but not yet written in the database; their changed values are
        # in `data`
        self.field_dirty = defaultdict["Field", OrderedSet["IdType"]](OrderedSet)
        # {field: {record_id: ids}} record ids to be added to the values of
        # x2many fields if they are not in cache yet
        self.field_data_patches = defaultdict["Field", defaultdict["IdType", list["IdType"]]](lambda: defaultdict(list))
        # fields to protect {field: ids}
        self.protected = StackMap["Field", OrderedSet["IdType"]]()
        # pending computations {field: ids}
        self.tocompute = defaultdict["Field", OrderedSet["IdType"]](OrderedSet)

        # permission cache for record access by user
        # {access_context: {model_name: {record_id: bool}}}
        self.access_read = defaultdict[tuple, defaultdict[str, dict["IdType", bool]]](lambda: defaultdict(dict))
        # temporary directories (managed in odoo.tools.file_open_temporary_directory)
        self.__file_open_tmp_paths = []  # type: ignore # noqa: PLE0237

    @property
    def envs(self):
        for ref in self._weak_envs:
            if env := ref():
                yield env

    def lookup_env(self, uid: int, context: dict, su: bool, access_scope: AccessScope = NO_ACCESS_SCOPE) -> Environment | None:
        """ Return the environment that matches the given parameters, or ``None`` if not found. """
        recent_envs = self._recent_envs
        # Look up in recently accessed environments first
        for env_index, env in enumerate(recent_envs):
            if env.uid == uid and env.su == su and env.context == context and env.access_scope == access_scope:
                # move env first for faster access next time
                if env_index > 0:
                    del recent_envs[env_index]
                    recent_envs.appendleft(env)
                return env

        if len(self._weak_envs) <= len(recent_envs):
            return None

        # Check only the oldest environments, as they were probably created by
        # the original transaction, and we don't want to scan too many of them.
        for env_index, ref in enumerate(self._weak_envs):
            env = ref()
            if env is None:
                continue
            if env.uid == uid and env.su == su and env.context == context and env.access_scope == access_scope:
                # add to recent envs for faster access next time
                recent_envs.appendleft(env)
                if len(recent_envs) > ENVS_SIZE * 2:
                    self.compactify_envs()
                return env
            if env_index > ENVS_SIZE:
                break

        return None

    def add_env(self, env: Environment):
        """ Add ``env`` to the environments known by the transaction. """
        self._recent_envs.appendleft(env)
        self._weak_envs.append(weakref(env))
        # the default transaction's environment is the first one with a valid uid
        if self.default_env is None and env.uid and isinstance(env.uid, int):
            self.default_env = env
        # avoid filling the system with environments
        if len(self._recent_envs) > ENVS_SIZE * 2:
            self.compactify_envs()

    def compactify_envs(self) -> None:
        """ Deallocate environments to which nobody has a reference. """
        # Start by moving environments from the environment to a weak set.
        # Here cpython will start freeing environments that are only weakly
        # referenced because of reference counting.
        while len(self._recent_envs) > ENVS_SIZE:
            self._recent_envs.pop()

        ref_list = self._weak_envs
        if len(ref_list) <= ENVS_SIZE:
            return

        ref_list = [ref for ref in ref_list if ref() is not None]  # compactify

        # The following are heuristics to reduce the number of environments.
        # We call these only when the execution time can be bounded and give up
        # if the code references too many environments.
        if ENVS_SIZE * 3 <= len(ref_list) < ENVS_SIZE * 4:
            # Force a small GC run to remove environments that are in a
            # reference cycle. This includes, among others, the attributes
            # env.company and env.companies (that refers to env) and env.user
            # (that refers to env(su=True)).
            import gc  # noqa: PLC0415
            gc.collect(0)
            ref_list = [ref for ref in ref_list if ref() is not None]  # compactify

        if len(ref_list) > ENVS_SIZE * 10:
            _logger.debug("Creating too many environments: %d", len(ref_list))
        # Move back the environments to the queue
        self._weak_envs = ref_list

    def flush(self) -> None:
        """ Flush pending computations and updates in the transaction. """
        if self.default_env is not None:
            self.default_env.flush_all()
        else:
            for env in self.envs:
                _logger.warning("Missing default_env, flushing as public user")
                public_user = env.ref('base.public_user')
                Environment(env.cr, public_user.id, {}).flush_all()
                break

    def _check_signaling(self, cr: Cursor) -> None:
        """ Check the sequences in the database an invalidate accordingly.

        When the registry changed, create a new registry and rebind to it.
        Otherwise, invalidate named caches and their dependencies.
        """
        assert not self._registry_caches__, "Cannot check in the middle of a transaction"
        registry = self.registry
        with registry.registry_cache_lock:
            self._registry_caches__ = registry.registry_caches__.copy()
        for name, (seq, data) in self._registry_caches__.items():
            self.ormcaches__[name] = CacheLayer(data)
        if not registry.ready:
            _logger_signaling.debug("Skip signaling check, registry not ready")
            return

        db_registry_sequence, db_cache_sequences = registry.get_sequences(cr)
        changes = ''
        # Check if the model registry must be reloaded
        registry_sequence = registry.registry_sequence
        if registry_sequence != db_registry_sequence:
            _logger_signaling.info("Reloading the model registry after database signaling.")
            self.registry = registry = Registry.new(registry.db_name)
            self._registry_caches__ = registry.registry_caches__.copy()
            for name, (seq, data) in self._registry_caches__.items():
                self.ormcaches__[name] = CacheLayer(data)
            if _logger_signaling.isEnabledFor(logging.DEBUG):
                changes += "[Registry - %s -> %s]" % (registry_sequence, db_registry_sequence)
            # rebind all environments to the new registry
            self.clear()
        # Check if the model caches must be invalidated.
        else:
            invalidated = set()
            registry_caches = self._registry_caches__
            for cache_name, expected_sequence in db_cache_sequences.items():
                cache_sequence = registry_caches[cache_name][0]
                if cache_sequence == expected_sequence:
                    continue
                data = LRU(_REGISTRY_CACHES[cache_name])
                registry.registry_caches__[cache_name] = registry_caches[cache_name] = (expected_sequence, data)
                self.ormcaches__[cache_name] = CacheLayer(data)
                for name in _CACHES_BY_KEY[cache_name]:
                    if '.' in name:
                        data = LRU(_REGISTRY_CACHES[name])
                        registry.registry_caches__[name] = registry_caches[name] = (registry_caches[name][0] + 1, data)
                        self.ormcaches__[name] = CacheLayer(data)
                    invalidated.add(name)
                if _logger_signaling.isEnabledFor(logging.DEBUG):
                    changes += "[Cache %s - %s -> %s]" % (cache_name, cache_sequence, expected_sequence)
            if invalidated:
                _logger_signaling.info("Invalidating caches after database signaling: %s", sorted(invalidated))
        if changes:
            _logger_signaling.debug("Multiprocess signaling check: %s", changes)

    def will_change_registry(self) -> None:
        """ Invalidate the current registry.

        Note: registry changes are not thread-safe.
        """
        if self._registry_invalidated == 0 and self.registry.ready:
            # While we are invalidating the registry, prevent other workers from
            # loading it while it is being modified. This is similar to locking
            # it during registry loading, so we don't do it if the registry is
            # not ready.
            env = self.default_env or next(iter(self.envs), None)
            with Registry._lock:  # take the lock to avoid concurrent loads of the registry
                env.cr.execute("SELECT pg_advisory_xact_lock(hashtext('registry_loading'))", log_exceptions=False)
        self._registry_invalidated += 1

    def _reset_registry_change(self):
        """ When the registry was invalidated, re-setup models. """
        assert not self.field_data, "Transaction must be cleared"
        env = self.default_env or next(iter(self.envs), None)
        if env is None:
            raise RuntimeError("resetting registry changes, but no cursor found!")
        cr = env.cr

        # retrieve the latest registry sequence to avoid recreating the
        # registry while checking signaling
        registry = self.registry
        new_sequence, _caches = registry.get_sequences(cr)
        # if we are executing post-rollback and the registry sequence changed,
        # skip resetup of the registry, a new one will be created
        if cr._closing and registry.registry_sequence != new_sequence:
            return
        registry.registry_sequence = self._registry_sequence = new_sequence
        registry._setup_models__(cr)
        self._registry_invalidated = 0  # mark transaction with valid registry

    def invalidate_ormcache(self, cache_name: str = 'default') -> None:
        """ Clear the caches associated to methods decorated with
        ``api.ormcache`` if cache is in `cache_name` subset. """
        assert '.' not in cache_name

        if _logger_signaling.isEnabledFor(logging.DEBUG):
            # log information about invalidation_cause
            # could be interesting to log in info but this will need to minimize invalidation first,
            # mainly in some setupclass and crons
            frame = inspect.currentframe().f_back
            code = frame.f_code
            frame_self = frame.f_locals.get('self')
            frame_str = f'{code.co_filename}:{frame.f_lineno} ({type(frame_self)})'
            _logger_signaling.debug('Invalidating %r model cache from %s', cache_name, frame_str)

        for name in _CACHES_BY_KEY.get(cache_name, ()):
            self.ormcaches__[name] = CacheLayer(None)

    def invalidate_access_cache(self, model_name: str = '') -> None:
        """ Clear the access cache for record and fields rule checks. """
        # clear each context separately because it is cached in Environment
        for context_dict in self.access_read.values():
            if model_name:
                context_dict.pop(model_name, None)
            else:
                context_dict.clear()

        for env in self.envs:
            # rechecking field access is cheaper than finding the fields of a model
            env.__dict__.pop('_field_access_memo', None)

        self._wrote__ = True  # assume we wrote something

    def invalidate_field_data(self) -> None:
        """ Invalidate the cache of all the fields.

        This operation is unsafe by default, and must be used with care.
        Indeed, invalidating a dirty field on a record may lead to an error,
        because doing so drops the value to be written in database.
        """
        self.field_data.clear()
        # reset Field._get_cache()
        for env in self.envs:
            env.__dict__.pop('_field_cache_memo', None)
        self._wrote__ = True  # assume we wrote something

    def clear(self):
        """ Clear the transaction data (for testing or internal).

        Clear the caches and pending computations, access and updates in the
        transaction and linked environments.
        """
        self.access_read.clear()  # faster invalidate_access_cache
        self.invalidate_field_data()
        self.field_data_patches.clear()
        self.field_dirty.clear()
        self.tocompute.clear()
        self._recent_envs.clear()
        self.compactify_envs()
        env = None
        for env in self.envs:
            reset_cached_properties(env)
        if env is not None:
            # all envs of the transaction share the same cursor
            env.cr.cache.clear()

    def reset(self) -> None:
        """ Reset the transaction.

        This is performed automatically after a commit or rollback!

        This clears the transaction, and reassigns the registry on all its
        environments. Use it *only after a commit or rollback* when the registry
        may have changed!
        """
        # get the registry and rebuild the stack of states
        new_registry = Registry(self.registry.db_name)
        if self.registry is new_registry:
            if self._registry_invalidated:
                self.clear()  # clear existing data if any
                self._reset_registry_change()
        else:
            self.registry = new_registry
            self._registry_invalidated = 0
        # the registry sequence can change during testing, always copy it
        self._registry_sequence = self.registry.registry_sequence
        self._state_stack__ = [
            TransactionState(
                default_env=state.default_env,
                ormcaches__=state.ormcaches__,
                registry_invalidated=self._registry_invalidated,
                registry_sequence=self._registry_sequence,
            ) for state in self._state_stack__]

        self.clear()

        # recheck signaling for the ormcache
        env = self.default_env or next(iter(self.envs), None)
        if env is not None and not env.cr._closing:
            self._registry_caches__.clear()
            self._check_signaling(env.cr)

    @contextmanager
    def committing(self):
        """ Context for committing the connection. """
        assert not self._state_stack__, "Pending savepoints not released, cannot commit!"
        registry = self.registry
        env = self.default_env or next(iter(self.envs), None)
        if env is None:
            _logger_signaling.debug("no cursor to flush signaling", stack_info=True)
            self.flush()
            yield
            for layer in self.ormcaches__.values():
                layer.update_parent()
            self.reset()
            return
        cr = env.cr
        cr.flush()  # flush remaining changes

        # Signal changes
        push_caches = {}
        names = set()
        if self._registry_invalidated:
            names.add('registry')
        for name, (seq, _registry_data) in self._registry_caches__.items():
            layer = self.ormcaches__[name]
            if layer.parent is not None:
                if layer.parent.get('invalidated_in_setup'):
                    push_caches[name] = (seq, LRU(_REGISTRY_CACHES[name]))
                continue  # not invalidated
            if name in _CACHES_BY_KEY:
                names.add(name)
            layer.parent = LRU(_REGISTRY_CACHES[name])
            push_caches[name] = (seq + 1, layer.parent)

        # Propagate the cache to the registry after the commit.
        # We lock the registry so that another transaction cannot start checking
        # signaling between the commit and the push of the caches.
        if self._registry_invalidated:
            lock = registry._lock
        elif push_caches:
            lock = registry.registry_cache_lock
        else:
            lock = nullcontext()
        with lock:
            # signal changes just before committing to consume the sequence as late as possible
            registry._signal_changes(cr, names)
            # commit
            yield

            # Update caches
            registry.registry_caches__.update(push_caches)
            for layer in self.ormcaches__.values():
                layer.update_parent()

            # Skip resetting the registry because the transaction should leave
            # the registry in a correct state. Don't increment the sequence on
            # the registry to let the system cleanly setup the registry and
            # avoid potential memory leaks that may not be handled correctly by
            # the transaction.
            self._registry_invalidated = 0
            if registry._lock is lock:
                self.reset()
                if cr._closing:
                    # We are closing, reset() did not check signaling, force it so
                    # that the next transaction is ready.
                    self._registry_caches__.clear()
                    self._check_signaling(cr)
        if registry._lock is not lock:
            # reset() acquires Registry._lock, so it must not run while holding
            # registry_cache_lock: the registry branch above acquires them in the
            # opposite order, which would deadlock.
            self.reset()
        self._wrote__ = False

    @contextmanager
    def rollbacking(self):
        """ Context for rollbacking the connection. """
        assert not self._state_stack__, "Pending savepoints not released, cannot rollback!"
        yield
        self.restore_state()
        self._wrote__ = False

    def _free_resources(self) -> None:
        """ Free resources used by the transaction."""
        self.default_env = None  # break the cyclic reference
        self._recent_envs.clear()
        self._registry_caches__ = None
        self.ormcaches__ = None

    def save_state(self):
        """ Save the current state of the transaction for future restore. """
        self.flush()
        self._state_stack__.append(TransactionState(
            default_env=self.default_env,
            ormcaches__=self.ormcaches__,
            registry_invalidated=self._registry_invalidated,
            registry_sequence=self._registry_sequence,
        ))
        # create a new layer for the cache
        self.ormcaches__ = {
            name: CacheLayer(data)
            for name, data in self.ormcaches__.items()
        }

    def merge_state(self):
        """ Merge current state into the last saved state. """
        assert self._state_stack__, "no state to pop"
        state = self._state_stack__.pop()

        # merge into the parent layer
        for name, layer in self.ormcaches__.items():
            if layer.parent is None:
                # now, the parent layer invalidates the cache
                layer.parent = state.ormcaches__[name] = CacheLayer(None)
            layer.update_parent()
        self.ormcaches__ = state.ormcaches__

    def restore_state(self):
        """ Restore the previously saved state of the transaction after
        rollback execution (on savepoint or connection). """
        if self._state_stack__:
            state = self._state_stack__[-1]
            self.default_env = state.default_env
            parent_ormcaches = state.ormcaches__
            registry_invalidated = state.registry_invalidated
        else:
            parent_ormcaches = {
                name: data
                for name, (_seq, data) in self._registry_caches__.items()
            }
            registry_invalidated = 0

        if not self._wrote__:
            # if we rollback on a transaction that did not write anything, we
            # can still push the cached values to the parent layer
            for layer in self.ormcaches__.values():
                layer.update_parent()

        env = self.default_env or next(iter(self.envs), None)
        cr = env.cr if env is not None else None
        if (cr is None or not cr._closing or cr.postrollback) and (not self._state_stack__ or self.registry.registry_sequence != self._registry_sequence):
            # registry changed or rollback, reset the transaction
            self.reset()
            self._registry_invalidated = registry_invalidated
            return

        self.clear()
        self.ormcaches__ = {
            name: CacheLayer(data)
            for name, data in parent_ormcaches.items()
        }
        if self._registry_invalidated and self._registry_invalidated != registry_invalidated:
            self._reset_registry_change()
        self._registry_invalidated = registry_invalidated


class TransactionState(typing.NamedTuple):
    """ The state of the transaction that can be stacked for savepoint operations. """
    default_env: Environment | None
    ormcaches__: dict[str, CacheLayer]
    registry_invalidated: int
    registry_sequence: int


class CacheLayer(MutableMapping):
    """ Layered mapping for caches. """
    __slots__ = ('data', 'parent')

    def __init__(self, parent: MutableMapping | None):
        self.parent = parent
        self.data = LRU(self.count)

    def __getitem__(self, key):
        value = self.data.get(key, SENTINEL)
        if value is not SENTINEL:
            return value
        if self.parent is not None:
            return self.parent[key]
        raise KeyError(key)

    def __iter__(self):
        keys = self.data.keys()
        if self.parent is not None:
            yield from OrderedSet(self.parent.keys()) - keys
        yield from keys

    def __len__(self):
        # approximation
        return len(self.data) + len(self.parent or ())

    def __setitem__(self, key, value):
        self.data[key] = value

    def __delitem__(self, key):
        raise NotImplementedError("cannot remove from CacheLayer")

    @property
    def snapshot(self):
        """ Compatibility with the API of LRU for testing. See clear()."""
        return dict(self)

    @property
    def count(self):
        """ Compatibility with the API of LRU for testing. See clear()."""
        return 999999

    def clear(self):
        """ Compatibility with the API of LRU for testing.

        This is need for tests which put a CacheLayer on the registry.
        See `odoo.tests.common.flushing_cursor()`.
        """
        self.data.clear()
        if self.parent is not None:
            self.parent = {}

    def update_parent(self):
        """Move the data from this layer to the parent."""
        if self.parent is None:
            return
        self.parent.update(self.data)
        self.data.clear()

    def __str__(self):
        items = [len(self.data)]
        parent = self.parent
        if parent is None:
            parent = ()
        while isinstance(parent, CacheLayer):
            items.append(len(parent.data))
            parent = parent.parent
        items.append(f'{parent.__class__.__name__}({len(parent)})')
        return f'CacheLayer{id(self)}{items}'

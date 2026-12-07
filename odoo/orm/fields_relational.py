from __future__ import annotations

import copy
import itertools
import logging
import typing
from collections import defaultdict
from operator import attrgetter

from odoo.exceptions import AccessError, MissingError, UserError
from odoo.tools import SQL, OrderedSet, sql, unique
from odoo.tools.misc import SENTINEL, Sentinel, unquote

from .commands import Command
from .domains import Domain
from .fields import IR_MODELS, Field, _logger, determine
from .fields_reference import Many2oneReference
from .identifiers import NewId
from .models import BaseModel
from .query import FieldSQL, Query, TableSQL
from .utils import COLLECTION_TYPES, Prefetch, RegistrySetupError, SQL_OPERATORS, check_pg_name, setup_warning

if typing.TYPE_CHECKING:
    from collections.abc import Callable
    from odoo.tools.misc import Collector
    from collections.abc import Iterable
    from .types import CommandValue, ContextType, DomainType, Environment, IdType, Registry

    OnDelete = typing.Literal['cascade', 'set null', 'restrict']

_schema = logging.getLogger('odoo.schema')


class _Relational[C](Field[BaseModel, C]):
    """ Abstract class for relational fields. """
    relational: typing.Literal[True] = True
    comodel_name: str = ''
    domain: DomainType | Callable[[BaseModel], DomainType] = Domain.TRUE  # domain for searching values
    ui_domain: str | DomainType | Callable[[BaseModel], str | DomainType] | None = None  # domain used in views
    context: ContextType = {}       # context for searching values
    bypass_search_access: bool = False  # whether access rights are bypassed on the comodel
    check_company: bool = False

    def __get__(self, records: BaseModel, owner=None):
        # base case: do the regular access
        if records is None or len(records._ids) <= 1:
            return super().__get__(records, owner)

        # check field access
        env = records.env
        env.su or self in env._field_access_memo or records.check_field_access(self, 'read')

        # multi-record case
        if self.compute and self.store and env.transaction.tocompute.get(self):
            self.recompute(records)

        # get the cache
        try:
            field_cache = env._field_cache_memo[self]
        except KeyError:
            field_cache = self._get_cache(env)

        # retrieve values in cache, and fetch missing ones
        vals = []
        for record_id in records._ids:
            try:
                vals.append(field_cache[record_id])
            except KeyError:
                remaining = records.__class__(env, (record_id,), records._prefetch_ids)
                super().__get__(remaining, owner)
                # we have the record now
                vals.append(field_cache[record_id])

        return self.convert_to_record_multi(vals, records)

    def _update_inverse(self, records: BaseModel, value: BaseModel):
        """ Update the cached value of ``self`` for ``records`` with ``value``. """
        raise NotImplementedError

    def convert_to_record_multi(self, values, records):
        """ Convert a list of (relational field) values from the cache format to
        the record format, for the sake of optimization.
        """
        raise NotImplementedError

    def _setup(self, model):
        super()._setup(model)
        if self.comodel_name not in model.pool:
            raise RegistrySetupError(f"Field {self} with unknown comodel_name {self.comodel_name or '???'!r}")
        if isinstance(self.domain, str):
            setup_warning(self, "string is not accepted as domain, use ui_domain")
        if self.check_company:
            comodel_cls = model.pool[self.comodel_name]
            if (
                'company_id' not in comodel_cls._fields
                and comodel_cls._check_company_domain is BaseModel._check_company_domain
            ):
                setup_warning(
                    self,
                    f"check_company attribute makes no sense: {self.comodel_name} has no company_id field "
                    "and does not override _check_company_domain"
                )

    def setup_inverses(self, registry: Registry, inverses: Collector[Field, Field]):
        """ Populate ``inverses`` with ``self`` and its inverse fields. """

    def get_comodel_domain(self, model: BaseModel) -> Domain:
        """ Return a domain from the domain attribute. """
        domain = self.domain
        if callable(domain):
            # the callable can return either a list, Domain or a string
            domain = domain(model)
        if not domain:
            return Domain.TRUE
        if isinstance(domain, str):
            # domain=str is used only for the client-side
            setup_warning(self, "string is not accepted as domain, use ui_domain (compute)")
            return Domain.TRUE
        return Domain(domain)

    @property
    def _related_domain(self) -> DomainType | None:
        domain = self.domain
        if callable(domain):
            return lambda recs: domain(recs.env[self.model_name])
        return domain

    @property
    def _related_ui_domain(self) -> str | DomainType | Callable[[BaseModel], DomainType] | None:
        def validated(domain):
            if isinstance(domain, str) and not self.inherited:
                # string domains are expressions that are not valid for self's model
                return None
            return domain
        domain = self.ui_domain
        if callable(domain):
            return lambda recs: validated(domain(recs.env[self.model_name]))
        else:
            return validated(domain)

    _related_comodel_name = property(attrgetter('comodel_name'))
    _related_context = property(attrgetter('context'))

    _description_relation = property(attrgetter('comodel_name'))
    _description_context = property(attrgetter('context'))

    def _description_domain(self, env: Environment) -> str | list:
        domain = self._internal_description_domain_raw(env)
        if self.check_company:
            field_to_check = None
            if self.company_dependent:
                cids = '[allowed_company_ids[0]]'
            elif self.model_name == 'res.company':
                # when using check_company=True on a field on 'res.company', the
                # company_id comes from the id of the current record
                cids = '[id]'
            elif 'company_id' in env[self.model_name]:
                cids = '[company_id]'
                field_to_check = 'company_id'
            elif 'company_ids' in env[self.model_name]:
                cids = 'company_ids'
                field_to_check = 'company_ids'
            else:
                setup_warning(
                    self,
                    "Couldn't generate a company-dependent domain for field. "
                    "The model doesn't have a 'company_id' or 'company_ids' field, and isn't company-dependent either."
                )
                return domain
            company_domain = env[self.comodel_name]._check_company_domain(companies=unquote(cids))
            if not field_to_check:
                return f"{company_domain} + {domain or []}"
            else:
                no_company_domain = env[self.comodel_name]._check_company_domain(companies='')
                return f"({field_to_check} and {company_domain} or {no_company_domain}) + ({domain or []})"
        return domain

    def _description_allow_hierachy_operators(self, env):
        """ Return if the child_of/parent_of makes sense on this field """
        comodel = env[self.comodel_name]
        return comodel._parent_name in comodel._fields

    def _internal_description_domain_raw(self, env) -> str | list:
        domain = self.ui_domain if self.ui_domain is not None else self.domain
        if callable(domain):
            domain = domain(env[self.model_name])
        if isinstance(domain, Domain):
            domain = list(domain)
        return domain or []

    def filter_function(self, records, field_expr, operator, value):
        getter = self.expression_getter(field_expr)

        if (self.bypass_search_access or operator == 'any!') and not records.env.su:
            # When filtering with bypass access, search the corecords with sudo
            # and a special key in the context. To evaluate sub-domains, the
            # special key makes the environment un-sudoed before evaluation.
            expr_getter = getter
            sudo_env = records.sudo().with_context(filter_function_reset_sudo=True).env
            getter = lambda rec: expr_getter(rec.with_env(sudo_env))  # noqa: E731

        corecords = getter(records)
        if operator in ('any', 'any!'):
            assert isinstance(value, Domain)
            if operator == 'any' and records.env.context.get('filter_function_reset_sudo'):
                corecords = corecords.sudo(False)._filtered_access('read')
            corecords = corecords.filtered_domain(value)
        elif operator == 'in' and isinstance(value, COLLECTION_TYPES):
            value = set(value)
            if False in value:
                if not corecords:
                    # shortcut, we know none of records has a corecord
                    return lambda _: True
                if len(value) > 1:
                    value.discard(False)
                    filter_values = self.filter_function(records, field_expr, 'in', value)
                    return lambda rec: not getter(rec) or filter_values(rec)
                return lambda rec: not getter(rec)
            corecords = corecords.filtered_domain(Domain('id', 'in', value))
        else:
            corecords = corecords.filtered_domain(Domain('id', operator, value))

        if not corecords:
            return lambda _: False

        ids = set(corecords._ids)
        return lambda rec: any(id_ in ids for val in getter(rec) for id_ in val._ids)


class Many2one(_Relational['IdType']):
    """ The value of such a field is a recordset of size 0 (no
    record) or 1 (a single record).

    :param str comodel_name: name of the target model
        ``Mandatory`` except for related or extended fields.

    :param domain: no special effect, same as ``ui_domain``

    :param ui_domain: an optional domain to set on candidate values on the
        client side (domain or a python expression that will be evaluated
        to provide domain)

    :param dict context: an optional context to use on the client side when
        handling that field

    :param str ondelete: what to do when the referred record is deleted;
        possible values are: ``'set null'``, ``'restrict'``, ``'cascade'``

    :param bool bypass_search_access: whether access rights are bypassed on the
        comodel (default: ``False``)

    :param bool delegate: set it to ``True`` to make fields of the target model
        accessible from the current model (corresponds to ``_inherits``)

    :param bool check_company: Mark the field to be verified in
        :meth:`~odoo.models.Model._check_company`. Has a different behaviour
        depending on whether the field is company_dependent or not.
        Constrains non-company-dependent fields to target records whose
        company_id(s) are compatible with the record's company_id(s).
        Constrains company_dependent fields to target records whose
        company_id(s) are compatible with the currently active company.
    """
    type = 'many2one'
    _column_type = ('int4', 'int4')

    ondelete: OnDelete | None = None    # what to do when value is deleted
    delegate: bool = False              # whether self implements delegation

    def __init__(self, comodel_name: str | Sentinel = SENTINEL, string: str | Sentinel = SENTINEL, **kwargs):
        super().__init__(comodel_name=comodel_name, string=string, **kwargs)

    def _setup_attrs__(self, model_class, name):
        super()._setup_attrs__(model_class, name)
        # determine self.delegate
        if name in model_class._inherits.values():
            self.delegate = True
            # self.delegate implies self.bypass_search_access
            self.bypass_search_access = True
        elif self.delegate:
            comodel_name = self.comodel_name or 'comodel_name'
            raise RegistrySetupError(
                f"The delegate field {self} must be declared in the model class e.g.\n"
                f"_inherits = {{{comodel_name!r}: {name!r}}}"
            )

    def _setup(self, model):
        super()._setup(model)
        if self.store or self.delegate:
            # 3 cases:
            # 1) The ondelete attribute is not defined, we assign it a sensible default
            # 2) The ondelete attribute is defined and its definition makes sense
            # 3) The ondelete attribute is explicitly defined as 'set null' for a required m2o,
            #    this is considered a programming error.
            if not self.ondelete:
                comodel = model.env[self.comodel_name]
                # Safe to update shared fields' attributes
                # because _check_model_extension guarantees model_cls._transient is not overridable.
                if model.is_transient() and not comodel.is_transient():
                    # Many2one relations from TransientModel Model are annoying because
                    # they can block deletion due to foreign keys. So unless stated
                    # otherwise, we default them to ondelete='cascade'.
                    self.ondelete = 'cascade' if self.required else 'set null'
                else:
                    self.ondelete = 'restrict' if self.required else 'set null'
            if self.ondelete == 'set null' and self.required:
                raise RegistrySetupError(
                    "The m2o field %s of model %s is required but declares its ondelete policy "
                    "as being 'set null'. Only 'restrict' and 'cascade' make sense."
                    % (self.name, model._name)
                )
            if self.ondelete == 'restrict' and self.comodel_name in IR_MODELS:
                raise RegistrySetupError(
                    f"Field {self.name} of model {model._name} is defined as ondelete='restrict' "
                    f"while having {self.comodel_name} as comodel, the 'restrict' mode is not "
                    f"supported for this type of field as comodel."
                )
        elif self.ondelete:
            # no foreign key, hence no ondelete; delegate fields must declare
            # their ondelete, even when not stored
            setup_warning(self, "unexpected ondelete on non-stored field")

    def update_db(self, model, columns):
        comodel = model.env[self.comodel_name]
        if not model.is_transient() and comodel.is_transient():
            raise ValueError('Many2one %s from Model to TransientModel is forbidden' % self)
        return super().update_db(model, columns)

    def update_db_column(self, model, column, init_value=None):
        super().update_db_column(model, column, init_value)
        model.pool.post_init(self.update_db_foreign_key, model, column)

    def update_db_foreign_key(self, model, column):
        if self.company_dependent:
            return
        comodel = model.env[self.comodel_name]
        # foreign keys do not work on views, and users can define custom models on sql views.
        if not model._is_an_ordinary_table() or not comodel._is_an_ordinary_table():
            return
        # ir_actions is inherited, so foreign key doesn't work on it
        if not comodel._auto or comodel._table == 'ir_actions':
            return
        # create/update the foreign key, and reflect it in 'ir.model.constraint'
        model.pool.add_foreign_key(
            model._table, self.name, comodel._table, 'id', self.ondelete or 'set null',
            model, self._module
        )

    def _update_inverse(self, records, value):
        for record in records:
            self._update_cache(record, self.convert_to_cache(value, record, validate=False))

    def convert_to_column(self, value: IdType | typing.Literal[False] | None, record, values=None, validate=True) -> IdType | None:
        return value or None

    def convert_to_cache(self, value, records, validate=True):
        # cache format: id or None
        if type(value) is int or type(value) is NewId:
            id_ = value
        elif isinstance(value, BaseModel):
            if validate and (value._name != self.comodel_name or len(value) > 1):
                raise ValueError("Wrong value for %s: %r" % (self, value))
            id_ = value._ids[0] if value._ids else None
        elif isinstance(value, tuple):
            # value is either a pair (id, name), or a tuple of ids
            id_ = value[0] if value else None
        elif isinstance(value, dict):
            # return a new record (with the given field 'id' as origin)
            comodel = records.env[self.comodel_name]
            origin = comodel.browse(value.get('id'))
            id_ = comodel.new(value, origin=origin).id
        else:
            id_ = None

        if self.delegate and records and not any(records._ids):
            # if all records are new, then so is the parent
            id_ = id_ and NewId(id_)

        return id_

    def convert_to_record(self, value, record):
        # use registry to avoid creating a recordset for the model
        ids = () if value is None else (value,)
        prefetch_ids = Prefetch.relational(self, record)
        return record.pool[self.comodel_name](record.env, ids, prefetch_ids)

    def convert_to_record_multi(self, values: Iterable[IdType], records: BaseModel) -> BaseModel:
        # return the ids as a recordset without duplicates
        ids = tuple(unique(id_ for id_ in values if id_ is not None))
        prefetch_ids = Prefetch.relational(self, records, ids)
        return records.pool[self.comodel_name](records.env, ids, prefetch_ids)

    def convert_to_read(self, value, record, use_display_name=True) -> IdType | tuple[IdType, str] | typing.Literal[False]:
        if use_display_name and value:
            # evaluate display_name as superuser, because the visibility of a
            # many2one field value (id and name) depends on the current record's
            # access rights, and not the value's access rights.
            try:
                # performance: value.sudo() prefetches the same records as value
                return (value.id, value.sudo().display_name)
            except MissingError:
                # Should not happen, unless the foreign key is missing.
                return False
        else:
            return value.id

    def convert_to_write(self, value, record) -> IdType | typing.Literal[False]:
        if type(value) is int or type(value) is NewId:
            return value
        if not value:
            return False
        if isinstance(value, BaseModel) and value._name == self.comodel_name:
            return value.id
        if isinstance(value, tuple):
            # value is either a pair (id, name), or a tuple of ids
            return value[0] if value else False
        if isinstance(value, dict):
            return record.env[self.comodel_name].new(value).id
        raise ValueError("Wrong value for %s: %r" % (self, value))

    def convert_to_export(self, value, record):
        return value.display_name if value else ''

    def convert_to_display_name(self, value, record):
        return value.display_name

    def write(self, records, value):
        # discard recomputation of self on records
        records.env.remove_to_compute(self, records)

        # discard the records that are not modified
        cache_value = self.convert_to_cache(value, records)

        if self.bypass_search_access and not records.env.su:
            try:
                records.env[self.comodel_name].browse(cache_value).check_access('read')
            except AccessError as e:
                raise AccessError(records.env._("Failed to write field %s", self) + "\n" + str(e)) from e

        records = self._filter_not_equal(records, cache_value)
        if not records:
            return

        # remove records from the cache of one2many fields of old corecords
        self._remove_inverses(records, cache_value)

        # update the cache of self
        self._update_cache(records, cache_value, dirty=True)

        # update the cache of one2many fields of new corecord
        self._update_inverses(records, cache_value)

    def _remove_inverses(self, records: BaseModel, value):
        """ Remove `records` from the cached values of the inverse fields (o2m) of `self`. """
        inverse_fields = records.pool.field_inverses[self]
        if not inverse_fields:
            return

        record_ids = set(records._ids)
        # align(id) returns a NewId if records are new, a real id otherwise
        align = (lambda id_: id_) if all(record_ids) else (lambda id_: id_ and NewId(id_))
        field_cache = self._get_cache(records.env)
        corecords = records.env[self.comodel_name].browse(
            align(coid) for record_id in records._ids
            if (coid := field_cache.get(record_id)) is not None
        )

        for invf in inverse_fields:
            inv_cache = invf._get_cache(corecords.env)
            for corecord in corecords:
                ids0 = inv_cache.get(corecord.id)
                if ids0 is not None:
                    ids1 = tuple(id_ for id_ in ids0 if id_ not in record_ids)
                    invf._update_cache(corecord, ids1)

    def _update_inverses(self, records: BaseModel, value):
        """ Add `records` to the cached values of the inverse fields (o2m) of `self`. """
        if value is None:
            return
        corecord = self.convert_to_record(value, records)
        for invf in records.pool.field_inverses[self]:
            valid_records = records.filtered_domain(invf.get_comodel_domain(corecord))
            ids0 = invf._get_cache(corecord.env).get(corecord.id)
            # if the value for the corecord is not in cache, but this is a new
            # record, assign it anyway, as you won't be able to fetch it from
            # database (see `test_sale_order`)
            if ids0 is not None or not corecord.id:
                ids1 = tuple(unique((ids0 or ()) + valid_records._ids))
                invf._update_cache(corecord, ids1)

    def to_sql(self, table: TableSQL) -> SQL:
        sql_field = super().to_sql(table)
        if self.company_dependent:
            comodel = table._model.env[self.comodel_name]
            sql_field = SQL(
                '''(SELECT %(cotable_alias)s.id
                    FROM %(cotable)s AS %(cotable_alias)s
                    WHERE %(cotable_alias)s.id = %(ref)s)''',
                cotable=SQL.identifier(comodel._table),
                cotable_alias=SQL.identifier(Query.make_alias(comodel._table, 'exists')),
                ref=sql_field,
            )
        return sql_field

    def property_to_sql(self, field_sql: FieldSQL, property_name: str) -> SQL:
        # accessing a property on a many2one traverses the model
        # we can do this because it keeps the cardinality of the query the same
        cotable = self.join(field_sql._table)
        return cotable[property_name]

    def condition_to_sql(self, table: TableSQL, field_expr: str, operator: str, value) -> SQL:
        if operator not in ('any', 'not any', 'any!', 'not any!') or field_expr != self.name:
            # for other operators than 'any', just generate condition based on column type
            return super().condition_to_sql(table, field_expr, operator, value)

        model = table._model
        comodel = model.env[self.comodel_name]
        sql_field = table[field_expr]
        can_be_null = self not in model.env.registry.not_null_fields
        bypass_access = operator in ('any!', 'not any!') or self.bypass_search_access
        positive = operator in ('any', 'any!')

        # Decide whether to use a LEFT JOIN or JOIN
        use_join = bypass_access and isinstance(value, Domain)
        if use_join and not positive:
            # For 'not any!', we get a better query with a NOT EXISTS when we
            # have a lot of positive conditions which have a better chance to
            # use indexes.
            #   `NOT EXISTS (SELECT ... WHERE z = y AND id = field)` better than
            #   `LEFT JOIN ... ON field = id WHERE z <> y`
            # There are some exceptions: we filter on 'id'.
            use_join = sum(
                (-1 if cond.operator in Domain.NEGATIVE_OPERATORS else 1)
                for cond in value.iter_conditions()
            ) < 0 or any(
                cond.field_expr == 'id' and cond.operator not in Domain.NEGATIVE_OPERATORS
                for cond in value.iter_conditions()
            )

        if use_join:
            assert bypass_access
            cotable = self.join(table._sudo())
            cotable = cotable._with_model(comodel)  # reset env
            if not positive:
                value = (~value).optimize_full(comodel)
            sql = value._to_sql(cotable)
            if self.company_dependent:
                sql = self._condition_to_sql_company(table, sql, field_expr, operator, value)
            if can_be_null:
                if positive:
                    # PERF: Explicitly rejecting NULLs on the joined primary key allows PostgreSQL
                    # to reduce the LEFT JOIN to an INNER JOIN and potentially choose a better plan.
                    sql = SQL("(%s IS NOT NULL AND %s IS NOT NULL AND %s)", sql_field, cotable.id, sql)
                else:
                    sql = SQL("(%s IS NULL OR %s)", sql_field, sql)
            elif positive and table._query._joins[cotable._alias][0]._sql_tuple[0] == 'LEFT JOIN':
                # PERF: The field is required, but the join could not be turned
                # into a JOIN because the left table is itself LEFT JOINed.
                # PostgreSQL does not infer non-nullability from the foreign
                # key, so reject NULLs on the joined primary key explicitly.
                sql = SQL("(%s IS NOT NULL AND %s)", cotable.id, sql)
            return sql

        if isinstance(value, Domain):
            value = comodel._search(value, active_test=False, bypass_access=bypass_access, search_from_field=self)
        if isinstance(value, Query):
            subselect = value.subselect()
        elif isinstance(value, SQL):
            subselect = SQL("(%s)", value)
        else:
            raise TypeError(f"condition_to_sql() 'any' operator accepts Domain, SQL or Query, got {value}")
        if not positive and isinstance(value, Query) and value._ids is None:
            # PERF: NOT EXISTS is generally faster than NOT IN (SELECT ...)
            # because it can be planned as an anti-join. No `field IS NULL OR`:
            # it would prevent the anti-join and a NULL never matches anyway.
            coalias = table._make_alias(f"{self.name}__exists")
            sql = SQL(
                "NOT EXISTS (SELECT 1 FROM %s AS %s WHERE %s = %s)",
                subselect,
                coalias,
                coalias.id,
                sql_field,
            )
        else:
            sql = SQL(
                "%s%s%s",
                sql_field,
                SQL(" IN ") if positive else SQL(" NOT IN "),
                subselect,
            )
            if can_be_null and not positive:
                sql = SQL("(%s IS NULL OR %s)", sql_field, sql)
        if self.company_dependent:
            sql = self._condition_to_sql_company(table, sql, field_expr, operator, value)
        return sql

    def join(self, table: TableSQL, kind='LEFT JOIN') -> TableSQL:
        """ Add a LEFT JOIN to ``query`` by following field ``self``,
        and return the joined table's corresponding model and alias.
        """
        model = table._model
        comodel = model.env[self.comodel_name]
        can_be_null = self not in model.env.registry.not_null_fields
        if self.compute_sudo or self.delegate or model.env.su:
            coquery = None
        else:
            coquery = comodel.with_context(_generating_sql_for_fields=True)._search(Domain.TRUE, active_test=False, search_from_field=self)
            if not coquery.where_clause:
                coquery = None
        if coquery is None:
            coalias = table._make_alias(self.name, comodel)
            cotable = None
        else:
            coalias = table._make_alias(f'{self.name}__{model.env.uid}', comodel)
            cotable = coquery.subselect(SQL('%s.*', coquery.table))
        if kind == 'LEFT JOIN' and not can_be_null and not cotable:
            # [PERF]: 'JOIN' has better performance than 'LEFT JOIN'
            # Convert LEFT JOIN to JOIN when the required left-table reference
            # (table[self.name]) has a Foreign Key constraint on the right
            # table's ID, and the left table (table) is either the main query
            # table or already connected via JOIN. See TestMany2oneJoin.
            table_kind = table._query._joins[table._alias][0]
            if not table_kind or table_kind == SQL('JOIN'):
                kind = 'JOIN'
        table._query.add_join(kind, coalias, cotable, SQL(
            "%s = %s",
            table[self.name],
            coalias.id,
        ))
        return coalias


class _RelationalMulti(_Relational[tuple['IdType', ...]]):
    r"Abstract class for relational fields \*2many."
    # X2many fields must be written last, because they flush other fields when deleting lines.
    write_sequence = 20

    # Important: the cache contains the ids of all the records in the relation.

    def _setup(self, model):
        super()._setup(model)
        if self.required:
            setup_warning(self, "required not enforced, use @api.constrains that locks comodel records")
        if not self.domain:
            self.domain = Domain.TRUE
        if 'active_test' in self.context:
            setup_warning(self, "active_test is now ignored in relational fields context, remove it")
        self._read_source = SENTINEL

    def _same_relation(self, other: _RelationalMulti) -> bool:
        """ Return whether ``other`` stores the same relation as ``self``,
        regardless of their domains. """
        raise NotImplementedError

    def _get_read_source(self, model: BaseModel) -> _RelationalMulti | None:
        """ Return a field of the same model that stores the same relation as
        ``self`` without domain (e.g. ``all_abc_ids`` for ``abc_ids``), if any.
        The value of ``self`` can then be derived from that field's value by
        filtering it in memory.
        """
        source = self._read_source
        if source is SENTINEL:
            source = None
            registry = model.pool
            if (
                self.store and not self.compute
                and self.domain != Domain.TRUE and not callable(self.domain)
                and self not in registry.field_depends_context
            ):
                source = next((
                    field
                    for field in model._fields.values()
                    if field is not self
                    and type(field) is type(self)
                    and field.store and not field.compute
                    and field.domain == Domain.TRUE
                    and field.context == self.context
                    and field not in registry.field_depends_context
                    and self._same_relation(field)
                ), None)
            self._read_source = source
        return source

    def _get_read_source_domain(self, records: BaseModel, comodel: BaseModel) -> Domain | None:
        """ Return the comodel domain of ``self`` if it can be evaluated in
        memory with the same result as in SQL, otherwise ``None``. """
        domain = self.get_comodel_domain(records).optimize(comodel)
        for condition in domain.iter_conditions():
            field = comodel._fields.get(condition.field_expr)
            if (
                field is None
                or not field.store or field.translate or field.company_dependent
                or field.type in ('one2many', 'many2many', 'properties', 'json')
                or condition.operator not in ('=', '!=', 'in', 'not in')
            ):
                return None
        return domain

    def _read_from_source(self, records: BaseModel) -> bool:
        """ Read ``self`` by filtering the value of its source field in memory
        (see :meth:`_get_read_source`).  Return whether it succeeded. """
        # TODO remove from m2m, because it adds a query
        source = self._get_read_source(records)
        if source is None:
            return False
        comodel = records.env[self.comodel_name].with_context(**self.context)
        comodel = comodel.sudo().with_context(active_test=False)
        domain = self._get_read_source_domain(records, comodel)
        if domain is None:
            return False

        # make sure the source field is in cache
        if missing_ids := tuple(source._cache_missing_ids(records)):
            source.read(records.browse(missing_ids), extra_fnames=domain.iter_conditions())

        # filter the lines in memory
        source_cache = source._get_cache(records.env)
        source_values = [source_cache[id_] for id_ in records._ids]
        lines = comodel.browse(unique(itertools.chain.from_iterable(source_values)))
        valid_ids = set(lines.filtered_domain(domain)._ids)
        values = [tuple(id_ for id_ in ids if id_ in valid_ids) for ids in source_values]
        self._insert_cache(records, values)
        return True

    def _update_inverse(self, records, value):
        new_id = value.id
        assert not new_id, "Field._update_inverse can only be called with a new id"
        field_cache = self._get_cache(records.env)
        for record_id in records._ids:
            assert not record_id, "Field._update_inverse can only be called with new records"
            cache_value = field_cache.get(record_id, SENTINEL)
            if cache_value is SENTINEL:
                records.env.transaction.field_data_patches[self][record_id].append(new_id)
            else:
                field_cache[record_id] = tuple(unique(cache_value + (new_id,)))

    def _update_cache(self, records, cache_value, dirty=False):
        field_patches = records.env.transaction.field_data_patches.get(self)
        if field_patches and records:
            for record in records:
                ids = field_patches.pop(record.id, ())
                if ids:
                    value = tuple(unique(itertools.chain(cache_value, ids)))
                else:
                    value = cache_value
                super()._update_cache(record, value, dirty)
            return
        super()._update_cache(records, cache_value, dirty)

    def _compute_related(self, records):
        # Related fields for x2m must be computed in sudo to ensure cache
        # consistency with the related field which is fetched in sudo.
        return super()._compute_related(records.sudo())

    def convert_to_cache(self, value, records, validate=True):
        if isinstance(value, tuple):  # (1, 2, 3)
            if records and not any(records._ids):
                return tuple(it and NewId(it) for it in value)
            return value

        elif isinstance(value, BaseModel):  # recordset
            if validate and value._name != self.comodel_name:
                raise ValueError("Wrong value for %s: %s" % (self, value))
            ids = value._ids
            if records and not any(records._ids):
                # x2many field value of new record is new records
                ids = tuple(it and NewId(it) for it in ids)
            return ids

        elif value is False or value is None:
            return ()

        elif isinstance(value, list) and value and not isinstance(value[0], (tuple, list)):  # [1,2,3]
            if records and not any(records._ids):
                return tuple(it and NewId(it) for it in value)
            return tuple(value)

        elif isinstance(value, list):
            if len(records) > 1:
                raise ValueError("Wrong value for %s with %d records: %r" % (self, len(records), value))
            # [(COMMAND.LINK, 100, 0), ...], []
            record = records
            # value is a list/tuple of commands, dicts or record ids
            comodel = record.env[self.comodel_name]
            # if record is new, the field's value is new records
            if record and not record.id:
                browse = lambda it: comodel.browse((it and NewId(it),))
            else:
                browse = comodel.browse
            # determine the value ids: in case of a real record or a new record
            # with origin, take its current value
            ids = OrderedSet(record[self.name]._ids if record._origin else ())
            # modify ids with the commands
            for command in value:
                if isinstance(command, (tuple, list)):
                    if command[0] == Command.CREATE:
                        ids.add(comodel.new(command[2], ref=command[1]).id)
                    elif command[0] == Command.UPDATE:
                        line = browse(command[1])
                        # don't update real records, otherwise some subsequent
                        # write() won't do the actual update
                        if not line.id:
                            line._update_cache(command[2], validate)
                        ids.add(line.id)
                    elif command[0] in (Command.DELETE, Command.UNLINK):
                        ids.discard(browse(command[1]).id)
                    elif command[0] == Command.LINK:
                        ids.add(browse(command[1]).id)
                    elif command[0] == Command.CLEAR:
                        ids.clear()
                    elif command[0] == Command.SET:
                        ids = OrderedSet(browse(it).id for it in command[2])
                elif isinstance(command, dict):
                    ids.add(comodel.new(command).id)
                else:
                    ids.add(browse(command).id)
            # return result as a tuple
            return tuple(ids)

        raise ValueError("Wrong value for %s: %s" % (self, value))

    def convert_to_record(self, value, record):
        # use registry to avoid creating a recordset for the model
        prefetch_ids = Prefetch.relational(self, record, value)
        env = record.env
        Comodel = env.registry[self.comodel_name]
        corecords = Comodel(env, value, prefetch_ids)
        if not env.su and corecords and not self.bypass_search_access:
            # For performance, this slightly modified version of
            # `_filtered_access` does not recheck permissions for records marked
            # as inaccessible. Without this, we would recheck record access on
            # each `convert_to_record` call if one of them in inaccessible.
            read_access = env._access_cache[Comodel._name]
            if all(map(read_access.get, corecords._ids)):
                pass  # all records are accessible
            elif all(map(read_access.__contains__, corecords._origin._ids)):
                # we have a value for all origins in access
                # consider inaccessible records as inaccessible
                if not corecords.browse().has_access('read'):
                    return corecords.browse()
                if corecords._origin:
                    def accessible(rec):
                        origin = rec._origin
                        # no origin: new id without origin
                        return not origin or read_access[origin.id]
                    corecords = corecords.filtered(accessible)
            else:
                # default behaviour
                corecords = corecords._filtered_access('read')
        return corecords

    def convert_to_record_multi(self, values: Iterable[IdType], records: BaseModel) -> BaseModel:
        # return the list of ids as a recordset without duplicates
        # same logic as convert_to_record (but references multiple source records)
        ids = tuple(unique(id_ for ids in values for id_ in ids))
        return self.convert_to_record(ids, records)

    def convert_to_read(self, value, record, use_display_name=True) -> list[IdType]:
        return value.ids

    def convert_to_write(self, value, record) -> list[Command]:
        if isinstance(value, tuple):
            # a tuple of ids, this is the cache format
            value = record.env[self.comodel_name].browse(value)

        if isinstance(value, BaseModel) and value._name == self.comodel_name:
            def get_origin(val):
                return val._origin if isinstance(val, BaseModel) else val

            # make result with new and existing records
            inv_names = {field.name for field in record.pool.field_inverses[self]}
            result = [Command.set([])]
            for record in value:
                origin = record._origin
                if not origin:
                    values = record._convert_to_write({
                        name: record[name]
                        for name in record._cache
                        if name not in inv_names
                    })
                    result.append(Command.create(values))
                else:
                    result[0][2].append(origin.id)
                    if record != origin:
                        values = record._convert_to_write({
                            name: record[name]
                            for name in record._cache
                            if name not in inv_names and get_origin(record[name]) != origin[name]
                        })
                        if values:
                            result.append(Command.update(origin.id, values))
            return result

        if value is False or value is None:
            return [Command.clear()]

        if isinstance(value, list):
            return value

        raise ValueError("Wrong value for %s: %s" % (self, value))

    def convert_to_export(self, value, record):
        return ','.join(value.mapped('display_name')) if value else ''

    def convert_to_display_name(self, value, record):
        raise NotImplementedError()

    def get_depends(self, model):
        depends, depends_context = super().get_depends(model)
        if not self.compute and isinstance(domain := self.domain, (list, Domain)):
            domain = Domain(domain)
            depends = unique(itertools.chain(depends, (
                self.name + '.' + condition.field_expr
                for condition in domain.iter_conditions()
            )))
        return depends, depends_context

    def create(self, record_values: list[tuple[BaseModel, typing.Any]]) -> None:
        """ Write the value of ``self`` on the given records, which have just
        been created.

        :param record_values: a list of pairs ``(record, value)``, where
            ``value`` is in the format of method :meth:`BaseModel.write`
        """
        self.write_batch(record_values, create=True)

    def write(self, records: BaseModel, value):
        # discard recomputation of self on records
        records.env.remove_to_compute(self, records)
        self.write_batch([(records, value)])

    def write_batch(self, records_commands_list: list[tuple[BaseModel, typing.Any]], create: bool = False) -> None:
        raise NotImplementedError

    def _parse_write_commands(self, records_commands_list: list[tuple[BaseModel, typing.Any]]) -> tuple[BaseModel, list[tuple[BaseModel, CommandValue]]]:
        """Mutate the command list to make sure we only have command values."""
        if not records_commands_list:
            return None, records_commands_list  # not typed correctly, but falsy so we skip it
        for idx, (recs, value) in enumerate(records_commands_list):
            if isinstance(value, tuple):
                value = [Command.set(value)]
            elif isinstance(value, BaseModel) and value._name == self.comodel_name:
                value = [Command.set(value._ids)]
            elif value is False or value is None:
                value = [Command.clear()]
            elif isinstance(value, list) and value and not isinstance(value[0], (tuple, list)):
                value = [Command.set(tuple(value))]
            if not isinstance(value, list):
                raise ValueError("Wrong value for %s: %s" % (self, value))
            records_commands_list[idx] = (recs, value)
        if len(records_commands_list) == 1:
            records = records_commands_list[0][0]
        else:
            model = records_commands_list[0][0].browse()
            records = model.browse(unique(rid for recs, _cs in records_commands_list for rid in recs._ids))
        assert all(records._ids) or not any(records._ids), f"{records_commands_list} contains a mix of real and new records. It is not supported."
        return records, records_commands_list

    def _check_sudo_commands(self, comodel):
        # if the model doesn't accept sudo commands
        if not comodel._allow_sudo_commands:
            # Then, disable sudo and reset the transaction origin user
            return comodel.sudo(False).with_user(comodel.env.transaction.default_env.uid)
        return comodel

    def to_sql(self, table):
        # not allowed, since using it changes the cardinality of the query
        raise ValueError(f"Cannot generate SQL for multi-relational field {self}")

    def condition_to_sql(self, table: TableSQL, field_expr: str, operator: str, value) -> SQL:
        assert field_expr == self.name, "Supporting condition only to field"
        model = table._model
        comodel = table._model.env[self.comodel_name].with_context(**self.context)
        if not self.store:
            raise ValueError(f"Cannot convert {self} to SQL because it is not stored")

        assert operator in ('any', 'not any', 'any!', 'not any!'), \
            f"Relational field {self} expects 'any' operator"
        exists = operator in ('any', 'any!')

        field_domain = self.get_comodel_domain(model)
        if isinstance(value, Domain):
            domain = value & field_domain
            bypass_access = self.bypass_search_access or operator in ('any!', 'not any!')
            registry = model.env.registry
            if (
                bypass_access
                and domain.is_condition('id', operator='any!', value=Query)
                and registry[comodel._name]._search is BaseModel._search
            ):
                # ('id', 'any!', Query), and comodel._search() would neither
                # add access rules, nor filter on active, nor be overridden:
                # so we can just use the query
                query = domain.value
            else:
                for inverse_field in registry.field_inverses[self]:
                    # if the inverse is a column, already make sure it's set
                    # this is usually the case for one2many
                    if inverse_field.column_type and inverse_field not in registry.not_null_fields:
                        domain &= Domain(inverse_field.name, '!=', False)
                query = comodel._search(domain, bypass_access=bypass_access, search_from_field=self, active_test=False)
            assert isinstance(query, Query)
        elif isinstance(value, Query):
            domain = field_domain.optimize_full(comodel)
            if not domain.is_true():
                value = copy.copy(value)
                value.add_where(domain._to_sql(value.table._with_model(comodel)))
            query = value
        elif isinstance(value, SQL):
            query = comodel._search(field_domain & Domain('id', 'any!', value), active_test=False, bypass_access=True, search_from_field=self)
        else:
            assert False, f"Unimplemented condition on {self} for {type(value)}"

        if query.is_empty():
            return Domain(not exists)._to_sql(table)
        return self._condition_to_sql_relational(table, exists, query)

    def _condition_to_sql_relational(self, table: TableSQL, exists: bool, coquery: Query) -> SQL:
        raise NotImplementedError


class One2many(_RelationalMulti):
    """One2many field; the value of such a field is the recordset of all the
    records in ``comodel_name`` such that the field ``inverse_name`` is equal to
    the current record.

    :param str comodel_name: name of the target model

    :param str inverse_name: name of the inverse ``Many2one`` or reference field
        in ``comodel_name``

    :param domain: an optional domain that the comodel records must match in
        order to be linked or read through this relation

    :param ui_domain: an optional domain to set on candidate values on the
        client side (domain or a python expression that will be evaluated
        to provide domain)

    :param dict context: an optional context to use on the client side when
        handling that field

    :param bool bypass_search_access: whether access rights are bypassed on the
        comodel (default: ``False``)

    The attributes ``comodel_name`` and ``inverse_name`` are mandatory except in
    the case of related fields or field extensions.
    """
    type = 'one2many'

    inverse_name: str | None = None     # name of the inverse field
    copy: bool = False                  # o2m are not copied by default

    def __init__(self, comodel_name: str | Sentinel = SENTINEL, inverse_name: str | Sentinel = SENTINEL,
                 string: str | Sentinel = SENTINEL, **kwargs):
        super().__init__(
            comodel_name=comodel_name,
            inverse_name=inverse_name,
            string=string,
            **kwargs
        )

    def _setup(self, model):
        super()._setup(model)
        if self.inverse_name and not self.related:
            # link self to its inverse field and vice-versa
            comodel = model.env[self.comodel_name]
            try:
                field = comodel._fields[self.inverse_name]
                field.setup(comodel)
            except KeyError:
                raise RegistrySetupError(f"{self.inverse_name!r} declared in {self!r} does not exist on {comodel._name!r}.")

    def setup_inverses(self, registry, inverses):
        if self.inverse_name:
            # link self to its inverse field and vice-versa
            if self.manual and self.inverse_name not in registry[self.comodel_name]._fields:
                # ignore manual fields (e.g. from Studio) that may reference a
                # non-existent inverse field in the registry to avoid crashing
                setup_warning(self, f"ignoring manual field with invalid inverse name {self.inverse_name!r}")
                return
            invf = registry[self.comodel_name]._fields[self.inverse_name]
            if isinstance(invf, (Many2one, Many2oneReference)):
                # setting one2many fields only invalidates many2one inverses;
                inverses.add(self, invf)
                if not hasattr(invf, 'ondelete'):
                    raise RegistrySetupError(f"Missing ondelete on {invf}")
            else:
                setup_warning(self, f"inverse field {invf} is not a many2one or many2one_reference")
            inverses.add(invf, self)

    _description_relation_field = property(attrgetter('inverse_name'))

    def update_db(self, model, columns):
        if self.comodel_name in model.env:
            comodel = model.env[self.comodel_name]
            if self.inverse_name not in comodel._fields:
                raise UserError(model.env._(
                    'No inverse field "%(inverse_field)s" found for "%(comodel)s"',
                    inverse_field=self.inverse_name,
                    comodel=self.comodel_name
                ))
        assert not self.init_storage, "One2many.init_storage not supported"

    def _additional_domain(self, env) -> Domain:
        if self.comodel_name and self.inverse_name:
            comodel = env.registry[self.comodel_name]
            inverse_field = comodel._fields[self.inverse_name]
            if inverse_field.type == 'many2one_reference':
                return Domain(inverse_field.model_field, '=', self.model_name)
        return Domain.TRUE

    def get_comodel_domain(self, model: BaseModel) -> Domain:
        return super().get_comodel_domain(model) & self._additional_domain(model.env)

    def _internal_description_domain_raw(self, env) -> str | list:
        domain = super()._internal_description_domain_raw(env)
        additional_domain = self._additional_domain(env)
        if additional_domain.is_true():
            return domain
        return f"({domain}) + ({additional_domain})"

    def __get__(self, records, owner=None):
        if records is not None and self.inverse_name is not None:
            # force the computation of the inverse field to ensure that the
            # cache value of self is consistent
            inverse_field = records.pool[self.comodel_name]._fields[self.inverse_name]
            if inverse_field.compute:
                records.env[self.comodel_name]._recompute_model([self.inverse_name])
        return super().__get__(records, owner)

    def _same_relation(self, other):
        return (
            self.comodel_name == other.comodel_name
            and self.inverse_name == other.inverse_name
        )

    def read(self, records, extra_fnames=()):
        if self._read_from_source(records):
            return

        # retrieve the lines in the comodel
        comodel = records.env[self.comodel_name].with_context(**self.context)
        inverse = self.inverse_name
        inverse_field = comodel._fields[inverse]

        # optimization: fetch the inverse and active fields with search()
        domain = self.get_comodel_domain(records) & Domain(inverse, 'in', records.ids)
        field_names = OrderedSet((inverse,))
        if comodel._active_name:
            # add the active field
            field_names.add(comodel._active_name)
        # fields needed to filter lines in memory (see _read_from_source)
        field_names.update(condition.field_expr for condition in extra_fnames)
        if not comodel.env.su:
            # add fields for security rules
            sec_domain = comodel._access_domain('read')
            field_names.update(c.field_expr for c in sec_domain.optimize(comodel.sudo().with_context(active_test=False)).iter_conditions())
        lines = comodel.sudo().with_context(active_test=False).search_fetch(domain, field_names)

        # group lines by inverse field (without prefetching other fields)
        get_id = (lambda rec: rec.id) if inverse_field.type == 'many2one' else int
        group = defaultdict(list)
        for line in lines:
            # line[inverse] may be a record or an integer
            group[get_id(line[inverse])].append(line.id)

        # store result in cache
        values = [tuple(group[id_]) for id_ in records._ids]
        self._insert_cache(records, values)

    def write_batch(self, records_commands_list, create=False):
        records, records_commands_list = self._parse_write_commands(records_commands_list)
        if not records:
            return

        is_real = any(records._ids)
        model = records.browse()
        comodel = model.env[self.comodel_name].with_context(**self.context)
        comodel = self._check_sudo_commands(comodel)

        if is_real:
            browse = comodel.browse
        else:
            def browse(ids):
                return comodel.browse(id_ and NewId(id_) for id_ in ids)

            # make sure self is in cache
            records[self.name]

        if self.store and is_real:
            inverse = self.inverse_name
            to_create = []                      # line vals to create
            to_delete = []                      # line ids to delete
            to_link = defaultdict(OrderedSet)   # {record: line_ids}
            allow_full_delete = not create
            comodel_domain = self.get_comodel_domain(model).optimize_dynamic(comodel)

            def unlink(lines):
                if not lines:
                    return
                inverse_field = comodel._fields[inverse]
                ondelete = inverse_field.ondelete
                if callable(ondelete):  # many2one_reference may be dynamic
                    inverse_values = [line[inverse] for line in lines]
                    assert all(isinstance(inverse_value, int) for inverse_value in inverse_values)
                    ondelete = ondelete(lines, model.browse(inverse_values))
                if ondelete == 'cascade':
                    to_delete.extend(lines._ids)
                else:
                    lines[inverse] = False

            def flush():
                if to_link:
                    before = {record: record[self.name] for record in to_link}
                if to_delete:
                    # unlink() will remove the lines from the cache
                    browse(to_delete).unlink()
                    to_delete.clear()
                if to_create:
                    # create() will add the new lines to the cache of records
                    lines = comodel.create(to_create)
                    if len(lines.filtered_domain(comodel_domain)) < len(lines):
                        raise ValueError(f"Cannot link inaccessible records in {self} ({comodel_domain})")
                    to_create.clear()
                if to_link:
                    for record, line_ids in to_link.items():
                        lines = browse(line_ids) - before[record]
                        # linking missing lines should fail
                        lines.mapped(inverse)
                        if len(lines.filtered_domain(comodel_domain)) < len(lines):
                            raise ValueError(f"Cannot link inaccessible records in {self} ({comodel_domain})")
                        lines[inverse] = record
                    to_link.clear()

            for recs, commands in records_commands_list:
                for command in (commands or ()):
                    if command[0] == Command.CREATE:
                        to_create.extend(dict(command[2], **{inverse: record.id}) for record in recs)
                        allow_full_delete = False
                    elif command[0] == Command.UPDATE:
                        prefetch_ids = recs[self.name]._prefetch_ids
                        browse((command[1],)).with_prefetch(prefetch_ids).update(command[2])
                    elif command[0] == Command.DELETE:
                        to_delete.append(command[1])
                    elif command[0] == Command.UNLINK:
                        unlink(browse((command[1],)))
                    elif command[0] == Command.LINK:
                        to_link[recs[-1]].add(command[1])
                        allow_full_delete = False
                    elif command[0] in (Command.CLEAR, Command.SET):
                        line_ids = command[2] if command[0] == Command.SET else []
                        if not allow_full_delete:
                            # do not try to delete anything in creation mode if nothing has been created before
                            if line_ids:
                                # equivalent to Command.LINK
                                if line_ids.__class__ is int:
                                    line_ids = [line_ids]
                                to_link[recs[-1]].update(line_ids)
                                allow_full_delete = False
                            continue
                        flush()
                        # assign the given lines to the last record only
                        lines = browse(line_ids)
                        domain = self.get_comodel_domain(model) & Domain(inverse, 'in', recs.ids) & Domain('id', 'not in', lines.ids)
                        unlink(comodel.with_context(active_test=False).search(domain))
                        lines[inverse] = recs[-1]

            flush()

        elif self.store:  # stored and new
            inverse = self.inverse_name

            # make sure self's inverse is in cache
            inverse_field = comodel._fields[inverse]
            for record in records:
                inverse_field._update_cache(record[self.name], record.id)

            for recs, commands in records_commands_list:
                for command in commands:
                    if command[0] == Command.CREATE:
                        for record in recs:
                            line = comodel.new(command[2], ref=command[1])
                            line[inverse] = record
                    elif command[0] == Command.UPDATE:
                        browse((command[1],)).update(command[2])
                    elif command[0] in (Command.DELETE, Command.UNLINK):
                        browse((command[1],))[inverse] = False
                    elif command[0] == Command.LINK:
                        browse((command[1],))[inverse] = recs[-1]
                    elif command[0] == Command.CLEAR:
                        self._update_cache(recs, ())
                    elif command[0] == Command.SET:
                        # assign the given lines to the last record only
                        self._update_cache(recs, ())
                        last, lines = recs[-1], browse(command[2])
                        self._update_cache(last, lines._ids)
                        inverse_field._update_cache(lines, last.id)

        else:  # not stored
            def link(record, lines):
                ids = record[self.name]._ids
                self._update_cache(record, tuple(unique(ids + lines._ids)))

            def unlink(lines):
                for record in records:
                    self._update_cache(record, (record[self.name] - lines)._ids)

            for recs, commands in records_commands_list:
                for command in commands:
                    if command[0] == Command.SET:
                        # assign the given lines to the last record only
                        self._update_cache(recs, ())
                        lines = browse(command[2])
                        self._update_cache(recs[-1], lines._ids)
                    elif command[0] == Command.CLEAR:
                        self._update_cache(recs, ())
                    elif command[0] == Command.LINK:
                        link(recs[-1], browse((command[1],)))
                    elif command[0] == Command.CREATE:
                        for record in recs:
                            link(record, comodel.new(command[2], ref=command[1]))
                    elif command[0] == Command.UPDATE:
                        browse(command[1]).update(command[2])
                    elif command[0] in (Command.DELETE, Command.UNLINK):
                        unlink(browse((command[1],)))
                    else:
                        assert False, command

    def join(self, table: TableSQL, kind='LEFT JOIN') -> TableSQL:
        """ Add a LEFT JOIN to ``query`` by following field ``self``,
        and return the joined table's corresponding model and alias.
        """
        model = table._model
        comodel = model.env[self.comodel_name].with_context(**self.context)
        codomain = self.get_comodel_domain(model)
        coquery = comodel._search(codomain, bypass_access=self.bypass_search_access, search_from_field=self, active_test=False)

        coalias = table._make_alias(self.name, comodel)
        condition = SQL(
            "%s = %s",
            table.id,
            coalias[self.inverse_name],
        )
        if coquery.where_clause:
            cotable_sql = coquery.subselect(SQL('%s.*', coquery.table))
        else:
            cotable_sql = None
        table._query.add_join(kind, coalias, cotable_sql, condition)
        return coalias

    def _condition_to_sql_relational(self, table: TableSQL, exists: bool, coquery: Query) -> SQL:
        assert not coquery.is_empty()
        model = table._model
        comodel = model.env[self.comodel_name].sudo()
        inverse_field = comodel._fields[self.inverse_name]
        if not (inverse_field.store or inverse_field.compute_sql):
            # determine ids1 in model related to ids2
            # TODO should we support this in the future?
            recs = comodel.browse(coquery).with_context(prefetch_fields=False)
            if inverse_field.relational:
                inverses = inverse_field.__get__(recs)
            else:
                # int values, map them
                inverses = model.browse(inverse_field.__get__(rec) for rec in recs)
            subselect = inverses._as_query(ordered=False).subselect()
            return SQL(
                "%s%s%s",
                table.id,
                SQL_OPERATORS['in' if exists else 'not in'],
                subselect,
            )

        subselect = coquery.subselect(
            SQL("%s AS __inverse", coquery.table[inverse_field.name]),
        )
        return SQL(
            "%sEXISTS(SELECT FROM %s AS __sub WHERE __inverse = %s)",
            SQL() if exists else SQL("NOT "),
            subselect,
            table.id,
        )


class Many2many(_RelationalMulti):
    """ Many2many field; the value of such a field is the recordset.

    :param str comodel_name: name of the target model (string)
        mandatory except in the case of related or extended fields

    :param str relation: optional name of the table that stores the relation in
        the database

    :param str column1: optional name of the column referring to "these" records
        in the table ``relation``

    :param str column2: optional name of the column referring to "those" records
        in the table ``relation``

    The attributes ``relation``, ``column1`` and ``column2`` are optional.
    If not given, names are automatically generated from model names,
    provided ``model_name`` and ``comodel_name`` are different!

    Note that having several fields with implicit relation parameters on a
    given model with the same comodel is not accepted by the ORM, since
    those field would use the same table. The ORM prevents two many2many
    fields to use the same relation parameters, except if

    - both fields use the same model, comodel, and relation parameters are
      explicit; or

    - at least one field belongs to a model with ``_auto = False``.

    :param domain: an optional domain that the comodel records must match in
        order to be linked or read through this relation

    :param ui_domain: an optional domain to set on candidate values on the
        client side (domain or a python expression that will be evaluated
        to provide domain)

    :param dict context: an optional context to use on the client side when
        handling that field

    :param bool check_company: Mark the field to be verified in
        :meth:`~odoo.models.Model._check_company`. Add a default company
        domain depending on the field attributes.

    :param bool bypass_search_access: whether access rights are bypassed on the
        comodel (default: ``False``)

    :param str ondelete: ``'cascade'`` (default) or ``'restrict'``, the policy
        of the foreign key to the comodel in the relation table

    """
    type = 'many2many'

    _explicit: bool = True              # whether schema is explicitly given
    relation: str | None = None         # name of table
    column1: str | None = None          # column of table referring to model
    column2: str | None = None          # column of table referring to comodel
    ondelete: OnDelete | None = 'cascade'  # optional ondelete for the column2 fkey

    def __init__(self, comodel_name: str | Sentinel = SENTINEL, relation: str | Sentinel = SENTINEL,
                 column1: str | Sentinel = SENTINEL, column2: str | Sentinel = SENTINEL,
                 string: str | Sentinel = SENTINEL, **kwargs):
        super().__init__(
            comodel_name=comodel_name,
            relation=relation,
            column1=column1,
            column2=column2,
            string=string,
            **kwargs
        )

    def _setup(self, model):
        if not self.store and 'ondelete' in self.__dict__:
            setup_warning(self, "unexpected ondelete on non-stored field")
        if not self.store and (self.relation or self.column1 or self.column2):
            setup_warning(self, "relation, column1 and column2 are ignored on non-stored field")
        super()._setup(model)

        # 2 cases:
        # 1) The ondelete attribute is defined and its definition makes sense
        # 2) The ondelete attribute is explicitly defined as 'set null' for a m2m,
        #    this is considered a programming error.
        if self.ondelete not in ('cascade', 'restrict'):
            raise RegistrySetupError(
                "The m2m field %s of model %s declares its ondelete policy "
                "as being %r. Only 'restrict' and 'cascade' make sense."
                % (self.name, model._name, self.ondelete)
            )
        if self.store:
            if not (self.relation and self.column1 and self.column2):
                if not self.relation:
                    self._explicit = False
                # table name is based on the stable alphabetical order of tables
                comodel = model.env[self.comodel_name]
                if not self.relation:
                    tables = sorted([model._table, comodel._table])
                    if tables[0] == tables[1]:
                        raise RegistrySetupError(
                            f"{self}: implicit/canonical naming of many2many relationship "
                            "table is not possible when source and destination models are the same"
                        )
                    self.relation = '%s_%s_rel' % tuple(tables)
                # Safe to update shared fields' attributes
                # because _check_model_extension guarantees model_cls._table is not overridable.
                if not self.column1:
                    self.column1 = '%s_id' % model._table
                if not self.column2:
                    self.column2 = '%s_id' % comodel._table
            # check validity of table name
            check_pg_name(self.relation)
        else:
            self.relation = self.column1 = self.column2 = None

        if self.relation:
            # check whether other fields use the same schema
            fields = model.pool.many2many_relations[self.relation, self.column1, self.column2]
            for mname, fname in fields:
                field = model.pool[mname]._fields[fname]
                if (
                    field is self
                ) or (    # same model: relation parameters must be explicit
                    self.model_name == field.model_name and
                    self.comodel_name == field.comodel_name and
                    self._explicit and field._explicit
                ) or (  # different models: one model must be _auto=False
                    self.model_name != field.model_name and
                    not (model._auto and model.env[field.model_name]._auto)
                ):
                    continue
                msg = "Many2many fields %s and %s use the same table and columns"
                raise RegistrySetupError(msg % (self, field))
            fields.add((self.model_name, self.name))

    def setup_inverses(self, registry, inverses):
        if self.relation:
            # retrieve inverse fields, and link them in field_inverses
            for mname, fname in registry.many2many_relations[self.relation, self.column2, self.column1]:
                field = registry[mname]._fields[fname]
                inverses.add(self, field)
                inverses.add(field, self)

    def update_db(self, model, columns):
        cr = model.env.cr
        # Do not reflect relations for custom fields, as they do not belong to a
        # module. They are automatically removed when dropping the corresponding
        # 'ir.model.field'.
        if not self.manual:
            model.pool.post_init(model.env['ir.model.relation']._reflect_relation,
                                 model, self.relation, self._module)
        comodel = model.env[self.comodel_name]
        if not sql.table_exists(cr, self.relation):
            cr.execute(SQL(
                """ CREATE TABLE %(rel)s (%(id1)s INTEGER NOT NULL,
                                          %(id2)s INTEGER NOT NULL,
                                          PRIMARY KEY(%(id1)s, %(id2)s));
                    COMMENT ON TABLE %(rel)s IS %(comment)s;
                    CREATE INDEX ON %(rel)s (%(id2)s, %(id1)s); """,
                rel=SQL.identifier(self.relation),
                id1=SQL.identifier(self.column1),
                id2=SQL.identifier(self.column2),
                comment=f"RELATION BETWEEN {model._table} AND {comodel._table}",
            ))
            _schema.debug("Create table %r: m2m relation between %r and %r", self.relation, model._table, comodel._table)
            model.pool.post_init(self.update_db_foreign_keys, model)

            # Check if we have a custom init function
            if self.init_storage:
                _logger.debug("Table '%s': call %s for column %s", model._table, self.init_storage, self.name)
                to_compute = determine(self.init_storage, model)
            else:
                to_compute = True
            # Mark computed fields to recompute
            if to_compute and self.compute:
                _logger.info("Prepare computation of %s", self)
                cr.execute(SQL(
                    "SELECT id FROM %(table)s WHERE id NOT IN (SELECT %(id1)s FROM %(rel)s)",
                    table=SQL.identifier(model._table),
                    rel=SQL.identifier(self.relation),
                    id1=SQL.identifier(self.column1),
                ))
                records = model.browse(row[0] for row in cr.fetchall())
                model.env.add_to_compute(self, records)

        model.pool.post_init(self.update_db_foreign_keys, model)

    def update_db_foreign_keys(self, model):
        """ Add the foreign keys corresponding to the field's relation table. """
        comodel = model.env[self.comodel_name]
        if model._is_an_ordinary_table():
            model.pool.add_foreign_key(
                self.relation, self.column1, model._table, 'id', 'cascade',
                model, self._module, force=False,
            )
        if comodel._is_an_ordinary_table():
            model.pool.add_foreign_key(
                self.relation, self.column2, comodel._table, 'id', self.ondelete,
                model, self._module,
            )

    def _same_relation(self, other):
        return (
            self.comodel_name == other.comodel_name
            and self.relation == other.relation
            and self.column1 == other.column1
            and self.column2 == other.column2
        )

    def read(self, records, extra_fnames=()):
        # extra_fnames is ignored: the lines are filtered in memory with an
        # extra query (see _read_from_source)
        if self._read_from_source(records):
            return

        comodel = records.env[self.comodel_name].with_context(**self.context)

        # make the query for the lines
        domain = self.get_comodel_domain(records)
        # bypass_access set because of context management in ir.attachment
        query = comodel.sudo()._search(domain, order=comodel._order, bypass_access=True, active_test=False)

        # join with many2many relation table
        sql_id1 = SQL.identifier(self.relation, self.column1)
        sql_id2 = SQL.identifier(self.relation, self.column2)
        query.add_join('JOIN', self.relation, None, SQL(
            "%s = %s", sql_id2, SQL.identifier(comodel._table, 'id'),
        ))
        query.add_where(SQL("%s IN %s", sql_id1, tuple(records.ids)))

        # retrieve pairs (record, line) and group by record
        group = defaultdict(list)
        corecord_ids = OrderedSet()
        for id1, id2 in records.env.execute_query(query.select(sql_id1, sql_id2)):
            group[id1].append(id2)
            corecord_ids.add(id2)

        # store result in cache
        values = [tuple(group[id_]) for id_ in records._ids]
        self._insert_cache(records, values)

    def write_batch(self, records_commands_list, create=False):
        records, records_commands_list = self._parse_write_commands(records_commands_list)
        if not records:
            return

        is_real = any(records._ids)
        model = records.browse()
        comodel = model.env[self.comodel_name].with_context(**self.context)
        comodel = self._check_sudo_commands(comodel)
        cr = model.env.cr

        if is_real and self.store:
            # Using `record[self.name]` generates 2 SQL queries when the value
            # is not in cache: one that actually checks access rules for
            # records, and the other one fetching the actual data. We use
            # `self.read` instead to shortcut the first query.
            missing_ids = tuple(self._cache_missing_ids(records))
            if missing_ids:
                self.read(records.browse(missing_ids))

        # determine old and new relation {x: ys}
        #
        # sudo() is only needed to see the full DB relation for a *stored*
        # field. For a non-stored, context-dependent field (e.g.
        # depends_context('uid')), it reads/caches a different bucket than
        # the one being written, which can poison it with a stale empty
        # value.
        relation_records = records.sudo() if self.store else records
        old_relation = {record.id: OrderedSet(record[self.name]._ids) for record in relation_records}
        new_relation = {x: OrderedSet(ys) for x, ys in old_relation.items()}
        inaccessible_coids = (
            OrderedSet()
            if not self.store or model.env.su
            else OrderedSet(records.sudo()[self.name]._ids) - OrderedSet(records[self.name]._ids)
        )
        added_ids = OrderedSet()

        # operations on new relation
        def relation_add(xs, y):
            added_ids.add(y)
            for x in xs:
                new_relation[x].add(y)

        def relation_remove(xs, y):
            if y in inaccessible_coids:
                return
            for x in xs:
                new_relation[x].discard(y)

        def relation_set(xs, ys):
            added_ids.update(ys)
            if inaccessible_coids:
                for x in xs:
                    new_relation[x] = OrderedSet(ys) | (new_relation[x] & inaccessible_coids)
            else:
                for x in xs:
                    new_relation[x] = OrderedSet(ys)

        def relation_delete(ys):
            ys = OrderedSet(ys) - inaccessible_coids
            # the pairs (x, y) have been cascade-deleted from relation
            for ys1 in old_relation.values():
                ys1.difference_update(ys)
            for ys1 in new_relation.values():
                ys1.difference_update(ys)

        for recs, commands in records_commands_list:
            to_create = []  # line vals to create
            to_delete = []  # line ids to delete
            for command in commands:
                if command[0] == Command.CREATE:
                    if is_real:
                        to_create.append((recs._ids, command[2]))
                    else:
                        line_id = comodel.new(command[2], ref=command[1]).id
                        relation_add(recs._ids, line_id)
                elif command[0] == Command.UPDATE:
                    line_id = command[1]
                    if not is_real:
                        line_id = line_id and NewId(line_id)
                    prefetch_ids = recs[self.name]._prefetch_ids
                    comodel.browse((line_id,)).with_prefetch(prefetch_ids).update(command[2])
                elif command[0] == Command.DELETE:
                    line_id = command[1]
                    if is_real and line_id:
                        to_delete.append(line_id)
                    else:
                        if line_id:
                            line_id = NewId(line_id)
                        relation_delete((line_id,))
                elif command[0] == Command.UNLINK:
                    line_id = command[1]
                    if not is_real and line_id:
                        line_id = NewId(line_id)
                    relation_remove(recs._ids, line_id)
                elif command[0] == Command.LINK:
                    line_id = command[1]
                    if not is_real and line_id:
                        line_id = NewId(line_id)
                    relation_add(recs._ids, line_id)
                elif command[0] in (Command.CLEAR, Command.SET):
                    # new lines must no longer be linked to records
                    to_create = [(OrderedSet(ids) - OrderedSet(recs._ids), vals) for (ids, vals) in to_create]
                    line_ids = command[2] if command[0] == Command.SET else ()
                    if not is_real:
                        line_ids = OrderedSet(line_id and NewId(line_id) for line_id in line_ids)
                    relation_set(recs._ids, line_ids)

            if to_create:
                # create lines in batch, and link them
                lines = comodel.create([vals for ids, vals in to_create])
                # XXX redundant with the "Cannot link inaccessible records" check below
                if len(lines.filtered_domain(self.get_comodel_domain(model))) < len(lines):
                    raise ValueError(f"Cannot create inaccessible records in {self}")
                for line, (ids, _vals) in zip(lines, to_create):
                    relation_add(ids, line.id)

            if to_delete:
                # delete lines in batch
                comodel.browse(to_delete).unlink()
                relation_delete(to_delete)

        # check comodel access of added records
        # we check the su flag of the environment of records, because su may be
        # disabled on the comodel
        lines = comodel.browse(added_ids)
        if not model.env.su:
            try:
                lines.check_access('read')
            except AccessError as e:
                raise AccessError(model.env._("Failed to write field %s", self) + "\n" + str(e))
        if is_real and len(lines.filtered_domain(comodel_domain := self.get_comodel_domain(model))) < len(lines):
            raise ValueError(f"Cannot link inaccessible records in {self} ({comodel_domain})")

        if new_relation == old_relation:
            return

        # update the cache of self
        for record in records:
            new_ids = tuple(new_relation[record.id])
            self._update_cache(record, new_ids)

        # determine pairs to add and to remove in the relation
        add_pairs = [(x, y) for x, ys in new_relation.items() for y in ys - old_relation[x]]
        remove_pairs = [(x, y) for x, ys in old_relation.items() for y in ys - new_relation[x]]

        if is_real and self.store:
            if add_pairs:
                cr.execute(SQL(
                    "INSERT INTO %s (%s, %s) SELECT * FROM UNNEST(%s, %s) ON CONFLICT DO NOTHING",
                    SQL.identifier(self.relation),
                    SQL.identifier(self.column1),
                    SQL.identifier(self.column2),
                    [x for x, y in add_pairs],
                    [y for x, y in add_pairs],
                ))
            if remove_pairs:
                cr.execute(SQL(
                    "DELETE FROM %s WHERE (%s, %s) IN (SELECT * FROM UNNEST(%s, %s))",
                    SQL.identifier(self.relation),
                    SQL.identifier(self.column1),
                    SQL.identifier(self.column2),
                    [x for x, y in remove_pairs],
                    [y for x, y in remove_pairs],
                ))

        # update the cache of all the other fields that use the same relation
        registry = model.pool

        # collect impacted records {model_name: (ids, field_names)} (see below)
        modified = {}

        if sibling_fields := [
            field
            for model_name, field_name in registry.many2many_relations[self.relation, self.column1, self.column2]
            if (field := registry[model_name]._fields[field_name]) is not self
        ]:
            # group coids to add/remove by id
            more, less = defaultdict(OrderedSet), defaultdict(OrderedSet)
            for x, y in add_pairs:
                more[x].add(y)
            for x, y in remove_pairs:
                less[x].add(y)
            ids = OrderedSet([*more, *less])

            for field in sibling_fields:
                modified.setdefault(field.model_name, (ids, []))[1].append(field.name)
                if field.model_name != self.model_name or field.comodel_name != self.comodel_name:
                    # this may happen when the relation is reused with an SQL view
                    field._invalidate_cache(model.env, ids)
                    continue
                field_cache = field._get_cache(model.env)
                if not field_cache:
                    continue
                domain = field.get_comodel_domain(model).optimize_dynamic(comodel)
                for id_ in ids:
                    if id_ in field_cache:
                        value = OrderedSet(field_cache[id_])
                        if ys := more.get(id_):
                            value.update(comodel.browse(ys).filtered(domain)._ids)
                        if ys := less.get(id_):
                            value.difference_update(ys)
                        field._update_cache(model.browse((id_,)), tuple(value))

        if inverse_fields := registry.field_inverses[self]:
            # group ids to add/remove by coid
            more, less = defaultdict(OrderedSet), defaultdict(OrderedSet)
            for x, y in add_pairs:
                more[y].add(x)
            for x, y in remove_pairs:
                less[y].add(x)
            ids = OrderedSet([*more, *less])

            for field in inverse_fields:
                modified.setdefault(field.model_name, (ids, []))[1].append(field.name)
                if field.model_name != self.comodel_name or field.comodel_name != self.model_name:
                    # this may happen when the relation is reused with an SQL view
                    field._invalidate_cache(comodel.env, ids)
                    continue
                field_cache = field._get_cache(comodel.env)
                if not field_cache:
                    continue
                domain = field.get_comodel_domain(comodel).optimize_dynamic(model)
                valid_ids = set(records.filtered_domain(domain)._ids)
                if not valid_ids:
                    continue
                for coid in ids:
                    if coid in field_cache:
                        value = OrderedSet(field_cache[coid])
                        if xs := more.get(coid):
                            value.update(xs & valid_ids)
                        if xs := less.get(coid):
                            value.difference_update(xs)
                        field._update_cache(comodel.browse((coid,)), tuple(value))

        # trigger the recomputation of fields that depend on the inverse
        # fields of self on the modified corecords and on sibling fields
        for model_name, (ids, field_names) in modified.items():
            model.env[model_name].browse(ids).modified(field_names)

    def join(self, table: TableSQL, kind='LEFT JOIN', *, only_ids: bool = False) -> TableSQL:
        """ Add a LEFT JOIN to ``query`` by following field ``self``,
        and return the joined table's corresponding model and alias.
        """
        if not self.store:
            # traverse_related, skip last one if not stored
            if self.related:
                traverse = table
                if self.compute_sudo:
                    env = table._model.env
                    traverse = traverse._sudo()
                for fname in self.related.split('.')[:-1]:
                    traverse = traverse[fname]
                table = traverse.id._table
                if self.compute_sudo:
                    table = table._with_model(table._model.with_env(env))
                return self.related_field.join(table, kind=kind, only_ids=only_ids)
            raise ValueError(f"Cannot join a non-stored many2many field: {self!r}")

        model = table._model
        comodel = model.env[self.comodel_name].with_context(**self.context)
        rel_table, rel_id1, rel_id2 = self.relation, self.column1, self.column2
        codomain = self.get_comodel_domain(model)
        coquery = comodel._search(codomain, bypass_access=self.bypass_search_access, search_from_field=self, active_test=False)

        rel_alias = table._make_alias(f'{self.name}__rel')
        condition = SQL(
            "%s = %s",
            table.id,
            rel_alias[rel_id1],
        )
        if only_ids:
            result_id = TableSQLId(rel_alias._alias, rel_id2, table._query)
            if coquery.where_clause:
                condition = SQL(
                    "%s AND %s IN %s",
                    condition,
                    result_id.id,
                    coquery.subselect(),
                )
            table._query.add_join(kind, rel_alias, rel_table, condition)
            return result_id

        table._query.add_join(kind, rel_alias, rel_table, condition)
        coalias = table._make_alias(self.name, comodel)
        condition = SQL(
            "%s = %s",
            rel_alias[rel_id2],
            coalias.id,
        )
        if coquery.where_clause:
            # note that the number of rows in the result depends on the
            # rel_table, but usually the resulting query will group by or
            # exclude null values from the comodel
            cotable_sql = coquery.subselect(SQL('%s.*', coquery.table))
        else:
            cotable_sql = None
        table._query.add_join(kind, coalias, cotable_sql, condition)
        return coalias

    def _condition_to_sql_relational(self, table: TableSQL, exists: bool, coquery: Query) -> SQL:
        assert not coquery.is_empty()
        rel_table, rel_id1, rel_id2 = self.relation, self.column1, self.column2
        rel_alias = table._make_alias(self.name)
        if not coquery.where_clause:
            # case: no constraints on table and we have foreign keys
            # so we can inverse the operator and check existence
            exists = not exists
            return SQL(
                "%sEXISTS (SELECT 1 FROM %s AS %s WHERE %s = %s)",
                SQL("NOT ") if exists else SQL(),
                SQL.identifier(rel_table),
                rel_alias,
                rel_alias[rel_id1],
                table.id,
            )
        return SQL(
            "%sEXISTS (SELECT 1 FROM %s AS %s WHERE %s = %s AND %s IN %s)",
            SQL("NOT ") if not exists else SQL(),
            SQL.identifier(rel_table),
            rel_alias,
            rel_alias[rel_id1],
            table.id,
            rel_alias[rel_id2],
            coquery.subselect(),
        )


class TableSQLId(TableSQL):
    def __init__(self, alias, field_name, query):
        super().__init__(alias, None, query)
        self._sql_field = SQL.identifier(alias, field_name)

    def __getitem__(self, name):
        if name == 'id':
            return self._sql_field
        raise KeyError(f"Only 'id' is supported in {self!r}")

    __getattr__ = __getitem__

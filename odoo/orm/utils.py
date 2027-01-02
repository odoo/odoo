from __future__ import annotations

import functools
import re
import typing
import warnings
from collections.abc import Set as AbstractSet

import dateutil.relativedelta

from odoo.exceptions import ValidationError
from odoo.tools import SQL, unique

if typing.TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

regex_alphanumeric = re.compile(r'^[a-z0-9_]+$', re.IGNORECASE)
regex_object_name = re.compile(r'^[a-z0-9_.]+$')
regex_pg_name = re.compile(r'^[a-z_][a-z0-9_$]*$', re.IGNORECASE)
# match private methods, to prevent their remote invocation
regex_private = re.compile(r'^(_.*|init)$')

# types handled as collections
COLLECTION_TYPES = (list, tuple, AbstractSet)
# The hard-coded super-user id (a.k.a. root user, or OdooBot).
SUPERUSER_ID = 1

# _read_group stuff
READ_GROUP_TIME_GRANULARITY = {
    'minute': dateutil.relativedelta.relativedelta(minutes=1),
    'hour': dateutil.relativedelta.relativedelta(hours=1),
    'day': dateutil.relativedelta.relativedelta(days=1),
    'week': dateutil.relativedelta.relativedelta(days=7),
    'month': dateutil.relativedelta.relativedelta(months=1),
    'quarter': dateutil.relativedelta.relativedelta(months=3),
    'year': dateutil.relativedelta.relativedelta(years=1)
}

READ_GROUP_NUMBER_GRANULARITY = {
    'year_number': 'year',
    'quarter_number': 'quarter',
    'month_number': 'month',
    'iso_week_number': 'week',  # ISO week number because anything else than ISO is nonsense
    'day_of_year': 'doy',
    'day_of_month': 'day',
    'day_of_week': 'dow',
    'hour_number': 'hour',
    'minute_number': 'minute',
    'second_number': 'second',
}

READ_GROUP_ALL_TIME_GRANULARITY = READ_GROUP_TIME_GRANULARITY | READ_GROUP_NUMBER_GRANULARITY


# SQL operators with spaces around them
# hardcoded to avoid changing SQL injection linting
SQL_OPERATORS = {
    "=": SQL(" = "),
    "!=": SQL(" != "),
    "in": SQL(" IN "),
    "not in": SQL(" NOT IN "),
    "<": SQL(" < "),
    ">": SQL(" > "),
    "<=": SQL(" <= "),
    ">=": SQL(" >= "),
    "like": SQL(" LIKE "),
    "ilike": SQL(" ILIKE "),
    "=like": SQL(" LIKE "),
    "=ilike": SQL(" ILIKE "),
    "not like": SQL(" NOT LIKE "),
    "not ilike": SQL(" NOT ILIKE "),
    "not =like": SQL(" NOT LIKE "),
    "not =ilike": SQL(" NOT ILIKE "),
}


class RegistrySetupError(Exception):
    """Signal an invalid definition of models or fields, detected while
    setting up the registry."""


def setup_warning(obj, message: str, stacklevel: int = 1):
    warnings.warn(f"{obj}: {message}", stacklevel=stacklevel + 1)


def check_object_name(name):
    """ Check if the given name is a valid model name.

        The _name attribute of models is subject to
        some restrictions. This function returns True or False whether
        the given name is allowed or not.

        TODO: this is an approximation. The goal in this approximation
        is to disallow uppercase characters (in some places, we quote
        table/column names and in other not, which leads to this kind
        of errors:

            psycopg2.ProgrammingError: relation "xxx" does not exist).

        The same restriction should apply to both regular and transient
        models for consistency.

    """
    return regex_object_name.match(name) is not None


def check_pg_name(name):
    """ Check whether the given name is a valid PostgreSQL identifier name. """
    if not regex_pg_name.match(name):
        raise ValidationError("Invalid characters in table name %r" % name)
    if len(name) > 63:
        raise ValidationError("Table name %r is too long" % name)


def parse_field_expr(field_expr: str) -> tuple[str, str | None]:
    if (property_index := field_expr.find(".")) >= 0:
        property_name = field_expr[property_index + 1:]
        field_expr = field_expr[:property_index]
    else:
        property_name = None
    if not field_expr:
        raise ValueError(f"Invalid field expression {field_expr!r}")
    return field_expr, property_name


#
# The value of records._prefetch_ids is either a tuple or a Prefetch object
#

class Prefetch:
    """ Base class for prefetch object. """
    __slots__ = ('_arg',)

    def __init__(self, ids):
        self._arg = tuple(ids)

    @staticmethod
    def iter(prefetch, env) -> Iterator:
        """ Return an iterator on the given prefetch object. """
        return iter(prefetch) if hasattr(prefetch, '__iter__') else prefetch._iter(env)

    def _iter(self, env) -> Iterator:
        return iter(self._arg)

    @staticmethod
    def expand_ids(records, prefetch: Iterable | None = None) -> Iterator:
        """ Return an iterator of unique ids from the concatenation of ``ids``
        and ``prefetch``, and of the same kind (all real or all new).
        """
        ids = records._ids
        seen = set()
        kind = not ids or bool(ids[0])  # True if empty
        for id_ in ids:
            if id_ not in seen and bool(id_) == kind:
                yield id_
                seen.add(id_)

        if prefetch is None:
            prefetch = records._prefetch_ids
        ids = prefetch if hasattr(prefetch, '__iter__') else prefetch._iter(records.env)
        for id_ in ids:
            if id_ not in seen and bool(id_) == kind:
                yield id_
                seen.add(id_)

    @staticmethod
    @functools.lru_cache
    def relational(field, prefetch):
        return PrefetchRelational(field, prefetch)

    @staticmethod
    @functools.lru_cache
    def origin(prefetch):
        return PrefetchOrigin(prefetch)

    @staticmethod
    def union(prefetches: Iterable):
        """ A prefetch object for the concatenation/union of recordsets. """
        if not prefetches:
            return ()
        ps = {
            q: None
            for p in prefetches
            for q in (p._arg if isinstance(p, PrefetchUnion) else (p,))
        }
        if len(ps) == 1:
            return next(iter(ps))
        return PrefetchUnion(ps)


class PrefetchRelational(Prefetch):
    """ A prefetch object for the values of a relational field. """
    __slots__ = ('_fallback', '_field')

    def __init__(self, field, parent):
        self._field = field
        self._arg = parent
        self._fallback = ()  # may be changed by caller

    def _iter(self, env):
        field_cache = self._field._get_cache(env)
        if not field_cache:
            yield from self._fallback
            return
        ids = self._arg if hasattr(self._arg, '__iter__') else self._arg._iter(env)
        if self._field.type == 'many2one':
            for id_ in ids:
                if (coid := field_cache.get(id_)) is not None:
                    yield coid
        else:
            for id_ in unique(ids):
                if (coids := field_cache.get(id_)):
                    yield from coids


class PrefetchOrigin(Prefetch):
    """ A prefetch object returning the origin ids of a collection of ``ids``.
        Actual ids are returned as is, and ids without origin are not returned.
    """
    __slots__ = ()

    def __init__(self, parent):
        self._arg = parent

    def _iter(self, env):
        ids = self._arg if hasattr(self._arg, '__iter__') else self._arg._iter(env)
        return (oid for id_ in ids if (oid := id_ or id_.origin))


class PrefetchUnion(Prefetch):
    """ A prefetch object for the concatenation/union of recordsets. """
    __slots__ = ()

    def __init__(self, prefetches: Iterable):
        self._arg = tuple(prefetches)

    def _iter(self, env):
        for prefetch in self._arg:
            yield from (prefetch if hasattr(prefetch, '__iter__') else prefetch._iter(env))


@functools.total_ordering
class ReversibleComparator:
    __slots__ = ('__item', '__none_first', '__reverse')

    def __init__(self, item, reverse: bool = False, none_first: bool = False):
        self.__item = item
        self.__reverse = reverse
        self.__none_first = none_first

    def __lt__(self, other: ReversibleComparator) -> bool:
        item = self.__item
        item_cmp = other.__item
        if item == item_cmp:
            return False
        if item is None:
            return self.__none_first
        if item_cmp is None:
            return not self.__none_first
        if self.__reverse:
            item, item_cmp = item_cmp, item
        return item < item_cmp

    def __eq__(self, other: ReversibleComparator) -> bool:
        return self.__item == other.__item

    def __hash__(self):
        return hash(self.__item)

    def __repr__(self):
        return f"<ReversibleComparator {self.__item!r}{' reverse' if self.__reverse else ''}>"

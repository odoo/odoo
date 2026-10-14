# Part of Odoo. See LICENSE file for full copyright and licensing details.

""" High-level objects for fields. """
from __future__ import annotations

import functools
import collections
import logging
import operator as pyoperator
import re
import typing
from collections.abc import Set as AbstractSet
from operator import attrgetter

from psycopg2.extras import Json as PsycopgJson

from odoo.exceptions import AccessError, MissingError
from odoo.tools import SQL, reset_cached_properties, sql
from odoo.tools.constants import IN_MAX
from odoo.tools.misc import frozendict, SENTINEL, Sentinel, unique


from .domains import Domain
from .query import Query
from .utils import COLLECTION_TYPES, SQL_OPERATORS, SUPERUSER_ID, RegistrySetupError, expand_ids, parse_field_expr, setup_warning

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Iterator, MutableMapping, Sequence
    from typing import Self

    from .environments import Environment
    from .identifiers import IdType
    from .query import FieldSQL, TableSQL
    from .registry import Registry
    from .types import BaseModel, DomainType, ModelType, ValuesType

IR_MODELS = (
    'ir.model', 'ir.model.data', 'ir.model.fields', 'ir.model.fields.selection',
    'ir.model.relation', 'ir.model.constraint', 'ir.module.module',
)

COMPANY_DEPENDENT_FIELDS = (
    'char', 'float', 'boolean', 'integer', 'text', 'many2one', 'date', 'datetime', 'selection', 'html'
)
PYTHON_INEQUALITY_OPERATOR = {'<': pyoperator.lt, '>': pyoperator.gt, '<=': pyoperator.le, '>=': pyoperator.ge}

_logger = logging.getLogger('odoo.fields')


def _default_false(model: BaseModel) -> typing.Literal[False]:
    """ Empty default of fields whose ``clean`` changes the empty value. """
    return False


def resolve_mro(model: BaseModel, name: str, predicate) -> list[typing.Any]:
    """ Return the list of successively overridden values of attribute ``name``
        in mro order on ``model`` that satisfy ``predicate``.  Model registry
        classes are ignored.
    """
    result = []
    for cls in model._model_classes__:
        value = cls.__dict__.get(name, SENTINEL)
        if value is SENTINEL:
            continue
        if not predicate(value):
            break
        result.append(value)
    return result


def determine(needle, records: BaseModel, *args):
    """ Simple helper for calling a method given as a string or a function.

    :param needle: callable or name of method to call on ``records``
    :param BaseModel records: recordset to call ``needle`` on or with
    :param args: additional arguments to pass to the determinant
    :returns: the determined value if the determinant is a method name or callable
    :raise TypeError: if ``records`` is not a recordset, or ``needle`` is not
                      a callable or valid method name
    """
    if not isinstance(records, _models.BaseModel):
        raise TypeError("Determination requires a subject recordset")
    if isinstance(needle, str):
        needle = getattr(records, needle)
        if needle.__name__.find('__'):
            return needle(*args)
    elif callable(needle):
        if needle.__name__.find('__'):
            return needle(records, *args)

    raise TypeError("Determination requires a callable or method name")


class Field[T, C]:
    """The field descriptor contains the field definition, and manages accesses
    and assignments of the corresponding field on records. The following
    attributes may be provided when instantiating a field:

    :param str string: the label of the field seen by users; if not
        set, the ORM takes the field name in the class (capitalized).

    :param str help: the tooltip of the field seen by users

    :param bool readonly: whether the field is readonly (default: ``False``)

        This only has an impact on the UI. Any field assignation in code will work
        (if the field is a stored field or an inversable one).

    :param bool ui_readonly: whether the field is readonly in the UI

        Defaults to ``readonly``.

    :param bool required: whether the value of the field is required (default: ``False``)

    :param bool ui_required: whether the value of the field is required in the UI

        Defaults to ``required``.

    :param str index: whether the field is indexed in database, and the kind of index.
        Note: this has no effect on non-stored and virtual fields.
        The possible values are:

        * ``"btree"`` or ``True``: standard index, good for many2one
        * ``"btree_not_null"``: BTREE index without NULL values (useful when most
                                values are NULL, or when NULL is never searched for)
        * ``"trigram"``: Generalized Inverted Index (GIN) with trigrams (good for full-text search)
        * ``None`` or ``False``: no index (default)

    :param default: the default value for the field; this is either a static
        value, or a function taking a recordset and returning a value; use
        ``default=None`` to discard default values for the field
    :type default: value or callable

    :param str init_storage: the function that initializes null values in the column in the database;

        The function can initialize the column/relation in the database. It may
        call `model.pool.post_init` to delay the initialization after other
        columns. If the function returns a truthy value, the ORM will recompute
        the field. The ORM cannot be used in this function!

    :param str groups: comma-separated list of group xml ids (string); this
        restricts the field access to the users of the given groups only

    :param bool company_dependent: whether the field value is dependent of the current company;

        The value is stored on the model table as jsonb dict with the company id as the key.

        The field's default values stored in model ir.default are used as fallbacks for
        unspecified values in the jsonb dict.

    :param bool|callable copy: whether the field value should be copied when the
        record is duplicated (default: ``True`` for normal fields, ``False`` for
        ``one2many`` and computed fields, including property fields and
        related fields). Can also be a ``(record) -> value`` callable used by
        :meth:`~odoo.models.Model.copy_data` to produce the copied value
        (e.g. ``copy=mark_as_copy('name')``).
        Not called when the field is provided in ``default``.

    :param bool store: whether the field is stored in database
        (default:``True``, ``False`` for computed fields)

    :param bool default_export_compatible: whether the field must be exported
        by default in an import-compatible export

    :param callable clean: a function ``record_value -> write_value`` that
        returns the canonical form of a value. It is applied to the values
        assigned to the field by create, write, compute, onchange or default.

        The function receives the value in record format, before validation.
        It must not modify its argument, must be idempotent (a value may be
        cleaned more than once), and must support the empty value (``False``,
        or ``0`` on numeric fields).

        The onchange returns the cleaned value of a modified field when the
        function changes it.

        Supported on char, text, html, integer, float, monetary and json
        fields; on other field types, it is ignored with a warning.
        On translated fields, each translation is cleaned separately. See
        :class:`~odoo.fields.Html` for the specifics of html fields.

        .. code-block:: python

            vat = fields.Char(clean=lambda vat: vat and vat.replace(' ', '').upper())

    :param str search: name of a method that implements search on the field.
        The method takes an operator and value. Basic domain optimizations are
        ran before calling this function.
        For instance, all ``'='`` are transformed to ``'in'``, and boolean
        fields conditions are made such that operator is ``'in'``/``'not in'``
        and value is ``[True]``.

        The method should ``return NotImplemented`` if it does not support the
        operator.
        In that case, the ORM can try to call it with other, semantically
        equivalent, operators. For instance, try with the positive operator if
        its corresponding negative operator is not implemented.
        The method must return a :ref:`reference/orm/domains` that replaces
        ``(field, operator, value)`` in its domain.

        Note that a stored field can actually have a search method. The search
        method will be invoked to rewrite the condition. This may be useful for
        sanitizing the values used in the condition, for instance.

        .. code-block:: python

            def _search_partner_ref(self, operator, value):
                if operator not in ('in', 'like'):
                    return NotImplemented
                ...  # add your logic here, example
                return Domain('partner_id.ref', operator, value)

    .. rubric:: Aggregation

    :param str aggregator: default aggregate function used by the webclient
        on this field when using "Group By" feature.

        Supported aggregators are:

        * ``count`` : number of rows
        * ``count_distinct`` : number of distinct rows
        * ``bool_and`` : true if all values are true, otherwise false
        * ``bool_or`` : true if at least one value is true, otherwise false
        * ``max`` : maximum value of all values
        * ``min`` : minimum value of all values
        * ``avg`` : the average (arithmetic mean) of all values
        * ``sum`` : sum of all values

    :param group_expand: function used to expand results when grouping on the
        current field for kanban/list/gantt views. For selection fields,
        ``group_expand=True`` automatically expands groups for all selection keys.

        .. code-block:: python

            @api.model
            def _read_group_selection_field(self, values, domain):
                return ['choice1', 'choice2', ...] # available selection choices.

            @api.model
            def _read_group_many2one_field(self, records, domain):
                return records + self.search([custom_domain])

    .. rubric:: Computed Fields

    :param str compute: name of a method that computes the field

        .. seealso:: :ref:`Advanced Fields/Compute fields <reference/fields/compute>`

    :param bool precompute: whether the field should be computed before record insertion
        in database.  Should be used to specify manually some fields as precompute=True
        when the field can be computed before record insertion.
        (e.g. avoid statistics fields based on search/_read_group), many2one
        linking to the previous record, ... (default: `False`)

        .. warning::

            Precomputation only happens when no explicit value and no default
            value is provided to create().  This means that a default value
            disables the precomputation, even if the field is specified as
            precompute=True.

            Precomputing a field can be counterproductive if the records of the
            given model are not created in batch.  Consider the situation were
            many records are created one by one.  If the field is not
            precomputed, it will normally be computed in batch at the flush(),
            and the prefetching mechanism will help making the computation
            efficient.  On the other hand, if the field is precomputed, the
            computation will be made one by one, and will therefore not be able
            to take advantage of the prefetching mechanism.

            Following the remark above, precomputed fields can be interesting on
            the lines of a one2many, which are usually created in batch by the
            ORM itself, provided that they are created by writing on the record
            that contains them.

    :param bool compute_sudo: whether the field should be recomputed as superuser
        to bypass access rights (by default ``True`` for stored fields, ``False``
        for non stored fields)

    :param bool recursive: whether the field has recursive dependencies (the field
        ``X`` has a dependency like ``parent_id.X``); declaring a field recursive
        must be explicit to guarantee that recomputation is correct

    :param str compute_sql: name of a method ``(self, table: TableSQL) -> SQL``
        returning the SQL expression of the computed field, which makes it
        searchable, groupable and sortable; requires an explicit ``compute_sudo``

        .. seealso:: :ref:`Advanced Fields/Compute fields <reference/fields/compute>`

    :param str inverse: name of a method that inverses the field (optional)

    :param str related: sequence of field names

        .. seealso:: :ref:`Advanced fields/Related fields <reference/fields/related>`
    """

    type: str                           # type of the field (string)
    relational: bool = False            # whether the field is a relational one
    translate: bool = False             # whether the field is translated
    is_text: bool = False               # whether the field is a text type in the database
    falsy_value: T | None = None        # falsy value for comparisons (optional)

    # Used in _fields_update_order__ to order field updates and inverses.
    write_sequence: int = 0
    # Database column type (ident, spec) for non-company-dependent fields.
    # Company-dependent fields are stored as jsonb (see column_type_ident).
    _column_type: tuple[str, str] | None = None
    # Whether the field type supports parameter ``clean``; field types opt in.
    # The values of those field types may be cleaned by convert_to_cleaned_cache()
    # before being inserted in database, so their cache format must be a valid
    # write format.
    _clean_supported: bool = False

    _args__: dict[str, typing.Any] | None = None  # the parameters given to __init__()
    _module: str | None = None          # the field's module name
    _modules: tuple[str, ...] = ()      # modules that define this field
    _setup_done = True                  # whether the field is completely set up
    _base_fields__: tuple[Self, ...] = ()  # the fields defining self, in override order
    _extra_keys__: tuple[str, ...] = ()  # unknown attributes set on the field
    _shareable: bool = True             # whether self can be shared across registries
                                        # developers should never override a non shareable field to shareable

    inherited: bool = False             # whether the field is inherited (_inherits)
    inherited_field: Field | None = None  # the corresponding inherited field

    name: str = ''                      # name of the field
    model_name: str = ''                # name of the model of this field

    store: bool = True                  # whether the field is stored in database
    index: str | None = None            # how the field is indexed in database
    manual: bool = False                # whether the field is a custom field
    copy: bool | Callable[[BaseModel], typing.Any] = True  # copied by BaseModel.copy()
    _depends: Collection[str] | None = None  # collection of field dependencies
    _depends_context: Collection[str] | None = None  # collection of context key dependencies
    recursive: bool = False             # whether self depends on itself
    compute: str | Callable[[BaseModel], None] | None = None   # compute(recs) computes field on recs
    compute_sudo: bool = False          # whether field should be recomputed as superuser
    precompute: bool = False            # whether field has to be computed before creation
    compute_sql: str | Callable[[BaseModel, TableSQL], SQL] | None = None      # compute_sql(model, table) that gets the SQL for the field
    inverse: str | Callable[[BaseModel], None] | None = None  # inverse(recs) inverses field on recs
    search: str | Callable[[BaseModel, str, typing.Any], DomainType] | None = None  # search(recs, operator, value) searches on self
    clean: Callable[[T], T] | None = None  # clean(value) returns the canonical form of value
    related: str | None = None          # sequence of field names, for related fields
    company_dependent: bool = False     # whether ``self`` is company-dependent (property field)
    default: Callable[[BaseModel], T] | T | None = None  # default(recs) returns the default value
    init_storage: str | Callable[[BaseModel], bool | None] | None = None  # initialize field values

    string: str | None = None           # field label
    export_string_translation: bool = True  # whether the field label translations are exported
    help: str | None = None             # field tooltip
    readonly: bool = False              # whether the field is readonly
    ui_readonly: bool | None = None     # whether the field is readonly in the UI
    required: bool = False              # whether the field is required (NOT NULL in database)
    ui_required: bool | None = None     # whether the field is required in the UI
    groups: str | None = None           # csv list of group xml ids
    change_default = False              # whether the field may trigger a "user-onchange"

    related_field: Field | None = None  # corresponding related field
    aggregator: str | None = None       # operator for aggregating values
    group_expand: str | Callable[[BaseModel, ModelType, DomainType], ModelType] | None = None  # name of method to expand groups in formatted_read_group()
    falsy_value_label: str | None = None  # value to display when the field is not set (webclient attr)
    prefetch: bool | str = True         # the prefetch group (False means no group)

    default_export_compatible: bool = False  # whether the field must be exported by default in an import-compatible export
    exportable: bool = True

    # mapping from type name to field type
    _by_type__: dict[str, type[Field]] = {}

    def __init__(self, string: str | Sentinel = SENTINEL, **kwargs):
        kwargs['string'] = string
        self._args__ = frozendict({key: val for key, val in kwargs.items() if val is not SENTINEL})

    def __str__(self):
        if not self.name:
            return "<%s.%s>" % (__name__, type(self).__name__)
        return "%s.%s" % (self.model_name, self.name)

    def __repr__(self):
        return repr(str(self))

    def __init_subclass__(cls):
        super().__init_subclass__()
        if not hasattr(cls, 'type'):
            return

        if cls.type:
            cls._by_type__.setdefault(cls.type, cls)

        # compute class attributes to avoid calling dir() on fields
        cls.related_attrs = []
        cls.description_attrs = []
        for attr in dir(cls):
            if attr.startswith('_related_'):
                cls.related_attrs.append((attr[9:], attr))
            elif attr.startswith('_description_'):
                cls.description_attrs.append((attr[13:], attr))
        cls.related_attrs = tuple(cls.related_attrs)
        cls.description_attrs = tuple(cls.description_attrs)

    ############################################################################
    #
    # Base field setup: things that do not depend on other models/fields
    #
    # The base field setup is done by field.__set_name__(), which determines the
    # field's name, model name, module and its parameters.
    #
    # The dictionary field._args__ gives the parameters passed to the field's
    # constructor.  Most parameters have an attribute of the same name on the
    # field.  The parameters as attributes are assigned by the field setup.
    #
    # When several definition classes of the same model redefine a given field,
    # the field occurrences are "merged" into one new field instantiated at
    # runtime on the registry class of the model.  The occurrences of the field
    # are given to the new field as the parameter '_base_fields__'; it is a list
    # of fields in override order (or reverse MRO).
    #
    # In order to save memory, a field should avoid having field._args__ and/or
    # many attributes when possible.  We call "direct" a field that can be set
    # up directly from its definition class.  Direct fields are non-related
    # fields defined on models, and can be shared across registries.  We call
    # "toplevel" a field that is put on the model's registry class, and is
    # therefore specific to the registry.
    #
    # Toplevel field are set up once, and are no longer set up from scratch
    # after that.  Those fields can save memory by discarding field._args__ and
    # field._base_fields__ once set up, because those are no longer necessary.
    #
    # Non-toplevel non-direct fields are the fields on definition classes that
    # may not be shared.  In other words, those fields are never used directly,
    # and are always recreated as toplevel fields.  On those fields, the base
    # setup is useless, because only field._args__ is used for setting up other
    # fields.  We therefore skip the base setup for those fields.  The only
    # attributes of those fields are: '_args__', 'model_name', 'name'
    # and '_module', which makes their __dict__'s size minimal.

    def __set_name__(self, owner: type[BaseModel], name: str) -> None:
        """ Perform the base setup of a field.

        :param owner: the owner class of the field (the model's definition or registry class)
        :param name: the name of the field
        """
        # during initialization, when importing `_models` at the end of this
        # file, it is not yet available and we already declare fields:
        # id and display_name
        assert '_models' not in globals() or isinstance(owner, _models.MetaModel)
        is_model_definition = getattr(owner, 'pool', None) is None  # models.is_model_definition(owner)

        if self._args__ is None:
            # assert self in FIELD_CACHE.values()
            assert not is_model_definition  # model registry class
            assert self._shareable
            assert self.name in ('id', 'display_name') or self._module is not None
            assert owner._name == self.model_name
            assert name == self.name
            return

        self.model_name = owner._name
        self.name = name

        if is_model_definition:
            assert '_base_fields__' not in self._args__
            self._module = owner._module
            owner._field_definitions.append(self)
            if self._shareable and (self._args__.get('related') or not self._args__.get('_shareable', True)):
                self._shareable = False
            if self._shareable:
                # non shareable field objects in model definition classes won't be in a model registry class,
                # skipping setting attributes for them to save memory
                self._setup_attrs__(owner, name)
        else:  # model registry class
            self._setup_attrs__(owner, name)
            # free memory from stuff that is no longer useful
            self.__dict__.pop('_args__', None)
            if not self.related:
                # keep _base_fields__ on related fields for incremental model setup
                self.__dict__.pop('_base_fields__', None)

    #
    # Setup field parameter attributes
    #

    def _get_attrs(self, model_class: type[BaseModel], name: str) -> dict[str, typing.Any]:
        """ Return the field parameter attributes as a dictionary. """
        # determine all inherited field attributes
        attrs = {}
        modules: list[str] = []
        for field in self._args__.get('_base_fields__', ()):
            if not isinstance(self, type(field)):
                # 'self' overrides 'field' and their types are not compatible;
                # so we ignore all the parameters collected so far
                attrs.clear()
                modules.clear()
                continue
            attrs.update(field._args__)
            if field._module:
                modules.append(field._module)
        attrs.update(self._args__)
        if self._module:
            modules.append(self._module)

        attrs['model_name'] = model_class._name
        attrs['name'] = name
        attrs['_module'] = modules[-1] if modules else None
        # the following is faster than calling unique or using OrderedSet
        attrs['_modules'] = tuple(unique(modules) if len(modules) > 1 else modules)

        # initialize ``self`` with ``attrs``
        if name == 'state':
            # by default, `state` fields should be reset on copy
            attrs['copy'] = attrs.get('copy', False)
        if attrs.get('_shareable'):
            setup_warning(self, "_shareable attribute shouldn't be set to True")
        if attrs.get('compute_sql'):
            if not attrs.get('compute'):
                setup_warning(self, "compute_sql attribute makes sense only for a computed field")
            if 'compute_sudo' not in attrs:
                setup_warning(self, "compute_sql requires an explicit compute_sudo parameter")
        if attrs.get('related'):
            if attrs.pop('compute', None):
                setup_warning(self, "both compute and related are defined, set one of them to None")
            # by default, related fields are not stored, computed in superuser
            # mode, not copied and readonly
            attrs['store'] = store = attrs.get('store', False)
            attrs['compute_sudo'] = attrs.get('compute_sudo', attrs.get('related_sudo', True))
            attrs['copy'] = attrs.get('copy', False)
            attrs['readonly'] = attrs.get('readonly', True)
        elif attrs.get('compute'):
            # by default, computed fields are not stored, computed in superuser
            # mode if stored, not copied (unless stored and explicitly not
            # readonly), and readonly (unless inversible)
            attrs['store'] = store = attrs.get('store', False)
            attrs['compute_sudo'] = attrs.get('compute_sudo', store)
            if not (attrs['store'] and not attrs.get('readonly', True)):
                attrs['copy'] = attrs.get('copy', False)
            attrs['readonly'] = attrs.get('readonly', not attrs.get('inverse'))
        if attrs.get('precompute'):
            if not attrs.get('compute') and not attrs.get('related'):
                setup_warning(self, "precompute attribute doesn't make any sense on non computed field")
                attrs['precompute'] = False
            elif not attrs.get('store'):
                setup_warning(self, "precompute attribute has no impact on non stored field")
                attrs['precompute'] = False
        if not self._clean_supported and attrs.pop('clean', None) is not None:
            setup_warning(self, f"clean is not supported on {self.type} fields, ignoring it")
        if attrs.get('company_dependent'):
            if attrs.get('required'):
                setup_warning(self, "company_dependent field cannot be required")
            if attrs.get('translate'):
                setup_warning(self, "company_dependent field cannot be translated")
            if self.type not in COMPANY_DEPENDENT_FIELDS:
                setup_warning(self, f"company_dependent field is not one of the allowed types {COMPANY_DEPENDENT_FIELDS}")
            attrs['copy'] = attrs.get('copy', False)
            # speed up search and on delete
            attrs['index'] = attrs.get('index', 'btree_not_null')
            attrs['prefetch'] = attrs.get('prefetch', 'company_dependent')
            attrs['_depends_context'] = ('company',)
        # parameters 'depends' and 'depends_context' are stored in attributes
        # '_depends' and '_depends_context', respectively
        if 'depends' in attrs:
            attrs['_depends'] = tuple(attrs.pop('depends'))
        if 'depends_context' in attrs:
            attrs['_depends_context'] = tuple(attrs.pop('depends_context'))

        return attrs

    def _setup_attrs__(self, model_class: type[BaseModel], name: str) -> None:
        """ Initialize the field parameter attributes. """
        attrs = self._get_attrs(model_class, name)

        # determine parameters that must be validated
        extra_keys = tuple(key for key in attrs if not hasattr(self, key))
        if extra_keys:
            attrs['_extra_keys__'] = extra_keys

        self.__dict__.update(attrs)

        # prefetch only stored, column, non-manual fields
        if not self.store or not self.column_type or self.manual:
            self.prefetch = False

        if not self.string and not self.related:
            # related fields get their string from their parent field
            self.string = (
                name[:-4] if name.endswith('_ids') else
                name[:-3] if name.endswith('_id') else name
            ).replace('_', ' ').title()

        # self.default must be either None or a callable
        if self.default is not None and not callable(self.default):
            value = self.default
            self.default = lambda model: value

    ############################################################################
    #
    # Complete field setup: everything else
    #

    def prepare_setup(self) -> None:
        self._setup_done = False

    def setup(self, model: BaseModel) -> None:
        """ Perform the complete setup of a field. """
        if not self._setup_done:
            # validate field params
            for key in self._extra_keys__:
                if not model._valid_field_parameter(self, key):
                    setup_warning(
                        self,
                        f"unknown parameter {key!r}, if this is an actual"
                        " parameter you may want to override the method"
                        " _valid_field_parameter on the relevant model in order to"
                        " allow it"
                    )

            try:
                self._setup(model)
            except Exception as e:
                e.add_note(f"Field setup failed: {self}")
                raise

            if not isinstance(self.required, bool):
                setup_warning(self, f'property required should be a boolean ({self.required})')
            if not (self.ui_required is None or isinstance(self.ui_required, bool)):
                setup_warning(self, f'property ui_required should be a boolean or None ({self.ui_required})')

            if not isinstance(self.readonly, bool):
                setup_warning(self, f'property readonly should be a boolean ({self.readonly})')
            if not (self.ui_readonly is None or isinstance(self.ui_readonly, bool)):
                setup_warning(self, f'property ui_readonly should be a boolean or None ({self.ui_readonly})')

            if self.groups and ' ' in self.groups:
                setup_warning(self, 'groups must not contain spaces')

            if self.index and not (self.store and self.column_type) and not self.manual:
                setup_warning(self, "index is ignored on a field without a database column")

            self._setup_done = True
            # column_type might be changed during Field.setup
            reset_cached_properties(self)

    def get_depends(self, model: BaseModel) -> tuple[Iterable[str], Iterable[str]]:
        """ Return the field's dependencies and cache dependencies. """
        if self._depends is not None:
            # the parameter 'depends' has priority over 'depends' on compute
            return self._depends, self._depends_context or ()

        if self.related:
            if self._depends_context is not None:
                depends_context = self._depends_context
            else:
                depends_context = []
                field_model_name = model._name
                for field_name in self.related.split('.'):
                    field_model = model.env[field_model_name]
                    field = field_model._fields[field_name]
                    depends_context.extend(field.get_depends(field_model)[1])
                    field_model_name = field.comodel_name if field.relational else None
                depends_context = tuple(unique(depends_context))
            return [self.related], depends_context

        if not self.compute:
            return (), self._depends_context or ()

        # determine the functions implementing self.compute
        if isinstance(self.compute, str):
            funcs = resolve_mro(model, self.compute, callable)
        else:
            funcs = [self.compute]

        # collect depends and depends_context
        depends = []
        depends_context = list(self._depends_context or ())
        for func in funcs:
            deps = getattr(func, '_depends', ())
            depends.extend(deps(model) if callable(deps) else deps)
            depends_context.extend(getattr(func, '_depends_context', ()))

        return depends, depends_context

    def _setup(self, model: BaseModel) -> None:
        """Implementation of the setup of the field."""
        # check the field parameters before the setup of related fields
        # modifies them
        if (
            self.copy and (self.compute or self.related) and not self.store
            and self.readonly and not self.inverse and not self.inherited
        ):
            setup_warning(self, "copy attribute has no effect on a readonly non-stored field without inverse")
        if self.default_export_compatible and not self.exportable:
            setup_warning(self, "default_export_compatible attribute makes no sense on a non-exportable field")
        if self.inverse and self.readonly and not self.related:
            setup_warning(self, "inverse of a readonly field is only called from code, use ui_readonly instead")
        if self.company_dependent and (self.compute or self.related):
            setup_warning(self, "computed company-dependent field is not supported")

        if self.clean is not None:
            # A value omitted at creation must be cleaned like an empty value.
            # When cleaning changes the empty value (False, or 0 on numeric
            # fields), give the field an empty default, which is cleaned like
            # any default.  This is not needed on computed and related fields,
            # whose values are always assigned.
            empty = self.convert_to_record(None, model)
            if (
                not (self.compute or self.related)
                and self.clean(empty) != empty
            ):
                if self.company_dependent:
                    # Limitation: no empty default here, because field.default
                    # takes precedence over ir.default at creation, and would
                    # replace the fallback by the cleaned empty value.
                    setup_warning(
                        self,
                        "company-dependent fields do not support a clean "
                        f"function that changes the empty value {empty!r}"
                    )
                elif self.default is None:
                    self.default = _default_false

        if not self.related:
            if 'related_sudo' in self.__dict__:
                setup_warning(self, "related_sudo attribute makes sense only for a related field")
            if not self.compute:
                if 'compute_sudo' in self.__dict__:
                    setup_warning(self, "compute_sudo attribute makes sense only for a computed field")
                if self.recursive:
                    setup_warning(self, "recursive attribute makes sense only for a computed field")

            return  # the rest of checks are only for related fields

        if not isinstance(self.related, str):
            raise RegistrySetupError(f"{self}: related field must be a string, got {self.related!r}")

        # determine the chain of fields, and make sure they are all set up
        field_seq = []
        model_name = self.model_name
        for name in self.related.split('.'):
            if not model_name:
                raise RegistrySetupError(
                    f"Field {name} in related field {self} is not reachable."
                )
            field = model.pool[model_name]._fields.get(name)
            if field is None:
                raise RegistrySetupError(
                    f"Field {name} referenced in related field definition {self} does not exist."
                )
            if not field._setup_done:
                field.setup(model.env[model_name])
            field_seq.append(field)
            model_name = field.comodel_name if field.relational else None

        # check type consistency
        if self.type != field.type:
            raise RegistrySetupError("Type of related field %s is inconsistent with %s" % (self, field))

        self.related_field = field

        # if field's setup is invalidated, then self's setup must be invalidated, too
        model.pool.field_setup_dependents.add(field, self)

        # determine dependencies, compute, inverse, and search
        self.compute = self._compute_related
        if self.inherited or not (self.readonly or field.readonly):
            self.inverse = self._inverse_related
        if (
            not self.store
            and all(
                # representable in SQL
                f.column_type
                # and we know how to represent it
                and (f.store or f.compute_sql)
                # but we don't traverse a model with heavy permission checks (such as ir.attachment)
                and (f is field_seq[-1] or not getattr(model.pool[f.model_name], '_access_domain_heavy', False))
                for f in field_seq
            )
        ):
            self.compute_sql = self._compute_sql_related
        if not self.store and all(f._description_searchable for f in field_seq):
            # allow searching on self only if the related field is searchable
            self.search = self._search_related

        # A readonly related field without an inverse method should not have a
        # default value, as it does not make sense.
        if self.default and self.readonly and not self.inverse:
            setup_warning(self, "redundant default")

        # copy attributes from field to self (string, help, etc.)
        for attr, prop in self.related_attrs:
            # check whether 'attr' is explicitly set on self (from its field
            # definition), and ignore its class-level value (only a default)
            if attr not in self.__dict__ and prop.startswith('_related_'):
                setattr(self, attr, getattr(field, prop))

        for attr in field._extra_keys__:
            if not hasattr(self, attr) and model._valid_field_parameter(self, attr):
                setattr(self, attr, getattr(field, attr))

        # special cases of inherited fields
        if self.inherited:
            self.inherited_field = field
            if field.required:
                self.required = True
            # add modules from delegate and target fields; the first one ensures
            # that inherited fields introduced via an abstract model (_inherits
            # being on the abstract model) are assigned an XML id
            delegate_field = model._fields[self.related.split('.')[0]]
            self._modules = tuple({*self._modules, *delegate_field._modules, *field._modules})

        if (
            not self.init_storage
            and self.related.count('.') == 1
            and self.related_field.store
            and not self.related_field.compute
            and self.related_field.column_type
        ):
            # optimization for computing simple related fields like 'foo_id.bar'
            self.init_storage = self._init_column_related

    def _compute_related(self, records: BaseModel) -> None:
        """ Compute the related field ``self`` on ``records``. """
        #
        # Traverse fields one by one for all records, in order to take advantage
        # of prefetching for each field access. In order to clarify the impact
        # of the algorithm, consider traversing 'foo.bar' for records a1 and a2,
        # where 'foo' is already present in cache for a1, a2. Initially, both a1
        # and a2 are marked for prefetching. As the commented code below shows,
        # traversing all fields one record at a time will fetch 'bar' one record
        # at a time.
        #
        #       b1 = a1.foo         # mark b1 for prefetching
        #       v1 = b1.bar         # fetch/compute bar for b1
        #       b2 = a2.foo         # mark b2 for prefetching
        #       v2 = b2.bar         # fetch/compute bar for b2
        #
        # On the other hand, traversing all records one field at a time ensures
        # maximal prefetching for each field access.
        #
        #       b1 = a1.foo         # mark b1 for prefetching
        #       b2 = a2.foo         # mark b2 for prefetching
        #       v1 = b1.bar         # fetch/compute bar for b1, b2
        #       v2 = b2.bar         # value already in cache
        #
        # This difference has a major impact on performance, in particular in
        # the case where 'bar' is a computed field that takes advantage of batch
        # computation.
        #
        values = list(records)
        for name in self.related.split('.')[:-1]:
            try:
                values = [value[name][:1] for value in values]
            except AccessError as e:
                description = records.env['ir.model']._get(records._name).name
                env = records.env
                raise AccessError(env._(
                    "%(previous_message)s\n\nImplicitly accessed through '%(document_kind)s' (%(document_model)s).",
                    previous_message=e.args[0],
                    document_kind=description,
                    document_model=records._name,
                ))
        # assign final values to records
        for record, value in zip(records, values):
            record[self.name] = self._process_related(value[self.related_field.name], record.env)

    def _compute_sql_related(self, model, table: TableSQL) -> SQL:
        # traverse_related
        assert self.related and not self.store
        assert model is table._model

        env = table._model.env
        if self.compute_sudo and not env.su:
            table = table._sudo()
        else:
            env = None  # env not changed
        sql = table
        for fname in self.related.split('.'):
            sql = sql[fname]
        if env is not None:
            # rebind the table to the original environment
            table = sql._table
            sql._table = table._with_model(table._model.with_env(env))
        return sql

    def _process_related(self, value, env: Environment):
        """No transformation by default, but allows override."""
        return value

    def _inverse_related(self, records: BaseModel) -> None:
        """ Inverse the related field ``self`` on ``records``. """
        # store record values, otherwise they may be lost by cache invalidation!
        record_value = {record: record[self.name] for record in records}
        path = self.related.split('.')[:-1]
        field = self.related_field
        for record in records:
            target = record
            for name in path:
                # take the first record when traversing
                target = target[name][:1]
            # update 'target' only if 'record' and 'target' are both real or
            # both new (see `test_base_objects.py`, `test_basic`); an empty
            # target is considered of the same kind as 'record'
            if not target or bool(target.id) == bool(record.id):
                target[field.name] = record_value[record]
                # unlike other computed fields, a related field should always
                # reflect the value at the end of its path, even if it is stored
                self.write(record, target[field.name])

    def _search_related(self, records: BaseModel, operator: str, value) -> DomainType:
        """ Determine the domain to search on field ``self``. """

        # Compute the new domain for ('x.y.z', op, value)
        # as ('x', 'any', [('y', 'any', [('z', op, value)])])
        # If the followed relation is a nullable many2one or an x2many, we
        # accept null for that path as well, as _compute_related does.

        # determine whether the related field can be null
        falsy_value = self.falsy_value
        if isinstance(value, COLLECTION_TYPES):
            value_is_null = any(val is False or val is None or val == falsy_value for val in value)
        else:
            value_is_null = value is False or value is None or value == falsy_value
        can_be_null = (  # (..., '=', False) or (..., 'not in', [truthy vals])
            (operator not in Domain.NEGATIVE_OPERATORS) == value_is_null
        )
        if operator in Domain.NEGATIVE_OPERATORS and not value_is_null:
            # we have a condition like 'not in' ['a']
            # let's call back with a positive operator
            return NotImplemented

        # parse the path
        field_seq = []
        model_name = self.model_name
        for fname in self.related.split('.'):
            field = records.env[model_name]._fields[fname]
            field_seq.append(field)
            model_name = field.comodel_name if field.relational else None

        # build the domain backwards with the any operator
        domain = Domain(field_seq[-1].name, operator, value)
        for field in reversed(field_seq[:-1]):
            domain = Domain(field.name, 'any!' if self.compute_sudo else 'any', domain)
            if can_be_null and field.relational and not field.required:
                domain |= Domain(field.name, '=', False)
        return domain

    def _init_column_related(self, model: BaseModel) -> bool:
        join_field = model._fields[self.related.split('.')[0]]
        if (
            join_field.type == 'many2one'
            and join_field.store and not join_field.compute
        ):
            model.pool.post_init(self._init_column_related_update, model)
            # discard the "classical" computation
            return False
        return True

    def _init_column_related_update(self, model: BaseModel) -> None:
        """ Compute a stored related field directly in SQL. """
        comodel = model.env[self.related_field.model_name]
        join_field, comodel_field = self.related.split('.')
        model.env.cr.execute(SQL(
            """ UPDATE %(model_table)s AS x
                SET %(model_field)s = y.%(comodel_field)s
                FROM %(comodel_table)s AS y
                WHERE x.%(join_field)s = y.id
                AND x.%(model_field)s IS NULL
            """,
            model_table=SQL.identifier(model._table),
            model_field=SQL.identifier(self.name),
            comodel_table=SQL.identifier(comodel._table),
            comodel_field=SQL.identifier(comodel_field),
            join_field=SQL.identifier(join_field),
        ))

    # properties used by _setup() to copy values from related field
    _related_string = property(attrgetter('string'))
    _related_help = property(attrgetter('help'))
    _related_groups = property(attrgetter('groups'))
    _related_aggregator = property(attrgetter('aggregator'))
    _related_clean = property(attrgetter('clean'))

    @functools.cached_property
    def column_type(self) -> tuple[str, str] | None:
        """ Return the actual column type for this field, if stored as a column. """
        return ('jsonb', 'jsonb') if self.company_dependent or self.translate else self._column_type

    @functools.cached_property
    def stored_sql_column_type(self) -> SQL:
        """ Column type as stored in the database column. """
        _ident, spec = self.column_type
        return SQL(spec)  # pylint: disable=sql-injection

    @functools.cached_property
    def sql_column_type(self) -> SQL:
        """ Column type used for casting into the field's type. """
        ident, _spec = self._column_type
        return SQL.identifier(ident)

    @property
    def base_field(self) -> Self:
        """ Return the base field of an inherited field, or ``self``. """
        return self.inherited_field.base_field if self.inherited_field else self

    #
    # Company-dependent fields
    #

    def get_company_dependent_fallback(self, records):
        assert self.company_dependent
        fallback = records.env['ir.default'] \
            .with_user(SUPERUSER_ID) \
            .with_company(records.env.company) \
            ._get_model_defaults(records._name).get(self.name)
        fallback = self.convert_to_cache(fallback, records, validate=False)
        return self.convert_to_record(fallback, records)

    #
    # Setup of field triggers
    #

    def resolve_depends(self, registry: Registry) -> Iterator[tuple[Field, ...]]:
        """ Return the dependencies of `self` as a collection of field tuples. """
        Model0 = registry[self.model_name]

        for dotnames in registry.field_depends[self]:
            field_seq: list[Field] = []
            model_name = self.model_name
            check_precompute = self.precompute

            for index, fname in enumerate(dotnames.split('.')):
                if not model_name:
                    raise RegistrySetupError(
                        f"Field {fname} in {self}'s dependencies is not reachable."
                    )
                Model = registry[model_name]
                if Model0._transient and not Model._transient:
                    # modifying fields on regular models should not trigger
                    # recomputations of fields on transient models
                    break

                try:
                    field = Model._fields[fname]
                except KeyError:
                    raise RegistrySetupError(
                        f"Wrong @depends on '{self.compute}' (compute method of field {self}). "
                        f"Dependency field '{fname}' not found in model {model_name}."
                    ) from None
                if field is self and index and not self.recursive:
                    self.recursive = True
                    setup_warning(self, "should be declared with recursive=True")

                # precomputed fields can depend on non-precomputed ones, as long
                # as they are reachable through at least one many2one field
                if check_precompute and field.store and field.compute and not field.precompute:
                    setup_warning(self, f"cannot be precomputed as it depends on non-precomputed field {field}")
                    self.precompute = False

                if field_seq and not field_seq[-1]._description_searchable:
                    # the field before this one is not searchable, so there is
                    # no way to know which on records to recompute self
                    setup_warning(
                        self,
                        f"Field {field_seq[-1]!r} in dependency should be searchable. "
                        f"This is necessary to determine which records to recompute when {field} is modified. "
                        f"You should either make the field searchable, or simplify the field dependency.",
                    )

                field_seq.append(field)

                # do not make self trigger itself: for instance, a one2many
                # field line_ids with domain [('foo', ...)] will have
                # 'line_ids.foo' as a dependency
                if not (field is self and not index):
                    yield tuple(field_seq)

                if field.type == 'one2many':
                    for inv_field in Model.pool.field_inverses[field]:
                        yield tuple(field_seq) + (inv_field,)

                if check_precompute and field.type == 'many2one':
                    check_precompute = False

                model_name = field.comodel_name if field.relational else None

    ############################################################################
    #
    # Field description
    #

    def get_description(self, env: Environment, attributes: Collection[str] | None = None) -> ValuesType:
        """ Return a dictionary that describes the field ``self``. """
        desc = {}
        for attr, prop in self.description_attrs:
            if attributes is not None and attr not in attributes:
                continue
            if not prop.startswith('_description_'):
                continue
            value = getattr(self, prop)
            if callable(value):
                value = value(env)
            if value is not None:
                desc[attr] = value

        return desc

    # properties used by get_description()
    _description_name = property(attrgetter('name'))
    _description_type = property(attrgetter('type'))
    _description_store = property(attrgetter('store'))
    _description_manual = property(attrgetter('manual'))
    _description_related = property(attrgetter('related'))
    _description_company_dependent = property(attrgetter('company_dependent'))
    _description_groups = property(attrgetter('groups'))
    _description_change_default = property(attrgetter('change_default'))
    _description_default_export_compatible = property(attrgetter('default_export_compatible'))
    _description_exportable = property(attrgetter('exportable'))

    @property
    def _description_readonly(self):
        return self.readonly if self.ui_readonly is None else self.ui_readonly

    @property
    def _description_required(self):
        return self.required if self.ui_required is None else self.ui_required

    def _description_depends(self, env: Environment):
        return env.registry.field_depends[self]

    @property
    def _description_searchable(self) -> bool:
        return bool(self.store or self.search or self.compute_sql)

    def _description_sortable(self, env: Environment):
        if self.column_type and (self.store or self.compute_sql):  # shortcut
            return True
        if self.inherited_field and self.inherited_field._description_sortable(env):
            # avoid computation for inherited field
            return True

        model = env[self.model_name]
        if self.relational and getattr(env[self.comodel_name], '_access_domain_heavy', False):
            return False
        query = model._as_query(ordered=False)
        try:
            model._order_field_to_sql(query.table, self.name, SQL(), SQL())
            return True
        except (ValueError, AccessError):
            return False

    def _description_groupable(self, env: Environment):
        if self.column_type and (self.store or self.compute_sql):  # shortcut
            return True
        if self.inherited_field and self.inherited_field._description_groupable(env):
            # avoid computation for inherited field
            return True
        from .models import BaseModel  # noqa: PLC0415
        if self.type != 'many2many' and env.registry[self.model_name]._read_group_groupby is BaseModel._read_group_groupby:
            # the default implementation has an edge case for many2many
            return False

        model = env[self.model_name]
        if self.relational and getattr(env[self.comodel_name], '_access_domain_heavy', False):
            return False
        groupby = self.name if self.type not in ('date', 'datetime') else f"{self.name}:month"
        try:
            model._read_group_groupby(Query(model).table, groupby)
            return True
        except (ValueError, AccessError):
            return False

    def _description_aggregator(self, env: Environment):
        if not self.aggregator or (self.column_type and (self.store or self.compute_sql)):  # shortcut
            return self.aggregator
        if self.inherited_field and self.inherited_field._description_aggregator(env):
            # avoid computation for inherited field
            return self.inherited_field.aggregator
        from .models import BaseModel  # noqa: PLC0415
        if env.registry[self.model_name]._read_group_select is BaseModel._read_group_select:
            # the default implementation does not handle additional fields
            return False

        model = env[self.model_name]
        if self.relational and getattr(env[self.comodel_name], '_access_domain_heavy', False):
            return None
        query = model._as_query(ordered=False)
        try:
            model._read_group_select(query.table, f"{self.name}:{self.aggregator}")
            return self.aggregator
        except (ValueError, AccessError):
            return None

    def _description_string(self, env: Environment) -> str:
        if self.string and env.lang:
            model_name = self.base_field.model_name
            field_string = env['ir.model.fields'].get_field_string(model_name)
            return field_string.get(self.name) or self.string
        return self.string

    def _description_help(self, env: Environment):
        if self.help and env.lang:
            model_name = self.base_field.model_name
            field_help = env['ir.model.fields'].get_field_help(model_name)
            return field_help.get(self.name) or self.help
        return self.help

    def _description_falsy_value_label(self, env) -> str | None:
        return env._(self.falsy_value_label) if self.falsy_value_label else None # pylint: disable=gettext-variable

    def _description_group_expand(self, env) -> bool:
        return bool(self.group_expand)

    def is_editable(self) -> bool:
        """ Return whether the field can be editable in a view. """
        return not self._description_readonly

    ############################################################################
    #
    # Conversion of values
    #

    def convert_to_column(self, value: typing.Any, record: BaseModel, values: typing.Any = None, validate: bool = True) -> typing.Any:
        """ Convert ``value`` from the ``write`` format to the SQL parameter
        format for SQL conditions. This is used to compare a field's value when
        the field actually stores multiple values (translated or company-dependent).
        """
        return None if value is False else value

    def convert_to_column_insert(self, value: typing.Any, record: BaseModel, values: typing.Any = None, validate: bool = True) -> typing.Any:
        """ Convert ``value`` from the ``write`` format to the SQL parameter
        format for INSERT queries. This method handles the case of fields that
        store multiple values (translated or company-dependent).
        """
        value = self.convert_to_column(value, record, values, validate)
        if not self.company_dependent:
            return value
        fallback = record.env['ir.default']._get_model_defaults(record._name).get(self.name)
        if value == self.convert_to_column(fallback, record):
            return None
        return PsycopgJson({record.env.company.id: value})

    def get_column_update(self, record: BaseModel) -> typing.Any:
        """ Return the value of record in cache as an SQL parameter formatted
        for UPDATE queries.
        """
        field_cache = record.env.transaction.field_data[self]
        record_id = record.id
        if self.company_dependent:
            values = {}
            for ctx_key, cache in field_cache.items():
                if (value := cache.get(record_id, SENTINEL)) is not SENTINEL:
                    values[ctx_key[0]] = self.convert_to_column(value, record)
            return PsycopgJson(values) if values else None
        if self in record.env._field_depends_context:
            # field that will be written to the database depends on context;
            # find the first value that is set
            # If we have more than one value, it is a logical error in the
            # design of the model. In that case, we pick one at random because
            # a stored field can have only one value.
            for ctx_key, cache in field_cache.items():
                if (value := cache.get(record_id, SENTINEL)) is not SENTINEL:
                    break
            else:
                raise AssertionError(f"Value not in cache for field {self} and id={record_id}")
        else:
            value = field_cache[record_id]
        return self.convert_to_column_insert(value, record, validate=False)

    def convert_to_cache(self, value: typing.Any, records: BaseModel, validate: bool = True) -> C | None:
        """ Convert ``value`` to the cache format; ``value`` may come from an
        assignment, or have the format of methods :meth:`BaseModel.read` or
        :meth:`BaseModel.write`. If the value represents a recordset, it should
        be added for prefetching on ``record``.

        :param bool validate: when True, field-specific validation of ``value``
            will be performed
        """
        raise NotImplementedError()

    def convert_to_record(self, value: C | None, record: BaseModel) -> T:
        """ Convert ``value`` from the cache format to the record format.
        If the value represents a recordset, it should share the prefetching of
        ``record``.
        """
        return False if value is None else value

    def convert_to_cleaned_cache(self, value, records, validate=True):
        """ Convert ``value`` from the ``write`` format to the cache format,
        and clean it.  This is called on the values given to :meth:`write`,
        :meth:`~odoo.models.BaseModel.create`, and on the values put in cache
        (e.g. by onchange).  Cleaning applies parameter ``clean`` in the
        record format, and may be extended by field types, e.g. to sanitize
        html values.  The whole cleaning must be idempotent, as a value may be
        cleaned more than once.

        When ``validate`` is false, the value is not validated, and is only
        cleaned by parameter ``clean``, without the cleaning specific to the
        field type, like html sanitization.
        """
        if self.clean is not None:
            # empty values are cleaned, too: an omitted value must be cleaned
            # like an empty value, see _setup()
            value = self.convert_to_record(self.convert_to_cache(value, records, validate=False), records)
            value = self.clean(value)
        return self.convert_to_cache(value, records, validate)

    def convert_to_read(self, value: T, record: BaseModel, use_display_name: bool = True) -> typing.Any:
        """ Convert ``value`` from the record format to the format returned by
        method :meth:`BaseModel.read`.

        :param bool use_display_name: when True, the value's display name will be
            computed using `display_name`, if relevant for the field
        """
        return value

    def convert_to_write(self, value: typing.Any, record: BaseModel):
        """ Convert ``value`` from any format to the format of method
        :meth:`BaseModel.write`.
        """
        raise NotImplementedError()

    def convert_to_export(self, value: T, record: BaseModel) -> typing.Any:
        """ Convert ``value`` from the record format to the export format. """
        if not value:
            return ''
        return value

    def convert_to_display_name(self, value: T, record: BaseModel) -> str | typing.Literal[False]:
        """ Convert ``value`` from the record format to a suitable display name. """
        return str(value) if value else False

    ############################################################################
    #
    # Update database schema
    #

    @property
    def column_order(self) -> int:
        """ Prescribed column order in table. """
        return 0 if self.column_type is None else sql.SQL_ORDER_BY_TYPE[self.column_type[0]]

    def update_db(self, model: BaseModel, columns: dict[str, dict[str, typing.Any]]) -> None:
        """ Update the database schema to implement this field.

            :param model: an instance of the field's model
            :param columns: a dict mapping column names to their configuration in database
        """
        assert self.column_type, f"override missing of update_db for {self.type}"

        column = columns.get(self.name)

        # initialization of values and null handling
        has_notnull = column and column['is_nullable'] == 'NO'
        initialize_column = (
            (not column or (self.required and not has_notnull))
            and (self.init_storage or self.default or self.compute)
            and model.env.execute_query(SQL('SELECT 1 FROM %s LIMIT 1', SQL.identifier(model._table)))
        )

        init_value = None
        if initialize_column and not column and not self.init_storage and self.default:
            value = self.default(model)
            value = self.convert_to_write(value, model)
            if self._clean_supported:
                value = self.convert_to_cleaned_cache(value, model)
            init_value = self.convert_to_column_insert(value, model)
            initialize_column = init_value is None

        # create/update the column, initialize it and not null constraint.
        # The index will be managed by registry.check_indexes().
        self.update_db_column(model, column, init_value)

        if initialize_column:
            # either we have a new column or it becomes required
            self._init_column_data(model)

        if self.required and not has_notnull:
            # _init_column_data may delay computations in post-init phase
            @model.pool.post_init
            def add_not_null():
                # At the time this function is called, the model's _fields may have been reset, although
                # the model's class is still the same. Retrieve the field to see whether the NOT NULL
                # constraint still applies.
                field = model._fields[self.name]
                if not field.required or not field.store:
                    return
                if field.compute:
                    query = Query(model.sudo())
                    query.add_where(SQL("%s IS NULL", query.table[field.name]))
                    records = model.browse(id_ for id_, in model.env.execute_query(query.select()))
                    model.env.add_to_compute(field, records)
                # Flush values before adding NOT NULL constraint.
                model.flush_model([field.name])
                model.pool.post_constraint(
                    model.env.cr,
                    lambda cr: sql.set_not_null(cr, model._table, field.name),
                    key=f"add_not_null:{model._table}:{field.name}",
                )

        elif not self.required and has_notnull:
            sql.drop_not_null(model.env.cr, model._table, self.name)

    def update_db_column(
        self,
        model: BaseModel,
        column: dict[str, typing.Any] | None,
        init_value: typing.Any = None,
    ) -> None:
        """ Create/update the column corresponding to ``self``.

            :param model: an instance of the field's model
            :param column: the column's configuration (dict) if it exists, or ``None``
            :param init_value: the value used to initialize existing rows when adding the column
        """
        if not column:
            # the column does not exist, create it
            sql.create_column(
                model.env.cr,
                model._table,
                self.name,
                self.stored_sql_column_type,
                init_value,
                self.string,
            )
            return
        if column['udt_name'] == self.column_type[0]:
            return
        self._convert_db_column(model, column)

    def _convert_db_column(self, model: BaseModel, column: dict[str, typing.Any]):
        """ Convert the given database column to the type of the field. """
        sql.convert_column(model.env.cr, model._table, self.name, self.stored_sql_column_type)

    def _init_column_data(self, model: BaseModel) -> None:
        """ Initialize null values in the column. """
        assert self.column_type and model._name == self.model_name
        # Check if we have a custom init function
        if self.init_storage:
            _logger.debug("Table '%s': call %s for column %s", model._table, self.init_storage, self.name)
            to_compute = determine(self.init_storage, model)
        else:
            to_compute = 'default'
        # Get the default value; ideally, we should use default_get(), but it
        # fails due to ir.default not being ready
        if self.default:
            value = self.default(model)
            if value is not None and to_compute == 'default':  # we have a default, do not recompute fields
                to_compute = False
            value = self.convert_to_write(value, model)
            if self._clean_supported:
                value = self.convert_to_cleaned_cache(value, model)
            value = self.convert_to_column_insert(value, model)
        else:
            value = None
        # Write value if non-NULL, except for booleans for which False means
        # the same as NULL - this saves us an expensive query on large tables,
        # if the boolean is required we still write False to allow NOT NULL constraints.
        cr = model.env.cr
        if value is False and self.type == 'boolean' and not self.required:
            value = None
        if value is not None:
            _logger.debug("Table '%s': setting default value of new column %s to %r",
                          model._table, self.name, value)
            cr.execute(SQL(
                "UPDATE %(table)s SET %(field)s = %(value)s WHERE %(field)s IS NULL",
                table=SQL.identifier(model._table),
                field=SQL.identifier(self.name),
                value=value,
            ))
        # Mark computed fields to recompute
        if to_compute and self.compute:
            cr.execute(SQL('SELECT id FROM %s WHERE %s IS NULL', SQL.identifier(model._table), SQL.identifier(self.name)))
            records = model.browse(row[0] for row in cr.fetchall())
            self._init_column_notify_compute(records)
            model.env.add_to_compute(self, records)

    def _init_column_notify_compute(self, records):
        _logger.info("Prepare computation of %s in %s records", self, len(records))
        if len(records) > 100000:
            _logger.warning("%s: %s records will be computed", self, len(records))

    ############################################################################
    #
    # SQL generation methods
    #

    def to_sql(self, table: TableSQL) -> SQL:
        """ Return an :class:`SQL` object that represents the value of the given
        field from the given table alias.

        The query object is necessary for fields that need to add tables to the query.
        """
        model = table._model
        model.check_field_access(self, 'read')
        if self.compute_sql:
            if self.compute_sudo:
                model = model.sudo()
                table = table._with_model(model)
            sql_field = determine(self.compute_sql, model, table)
            assert isinstance(sql_field, SQL), f"{self} invalid return of compute_sql"
            return sql_field
        if not self.store or not self.column_type:
            if self.related and not self.store:
                # traverse_related
                return self._compute_sql_related(model, table)
            raise ValueError(f"Cannot convert {self} to SQL because it is not stored")
        sql_field = SQL.identifier(table._alias, self.name, to_flush=self)
        if self.company_dependent:
            company_id = model.env.context.get('sql_company_id')
            if isinstance(company_id, SQL):
                fallback = model.env['ir.default'].sudo()._search([
                    ('field_id', '=', model.env['ir.model.fields']._get(self.model_name, self.name).id),
                    ('user_id', 'in', (False, SUPERUSER_ID)),
                    Domain.custom(to_sql=lambda table: SQL("(%s IS NULL OR %s = %s)", table.company_id, table.company_id, company_id)),
                    ('condition', '=', False),
                ], order="user_id.id, company_id.id, id", limit=1).subselect(SQL('json_value'))
            else:
                company_id = str(model.env.company.id)
                fallback = self.get_company_dependent_fallback(model)
                fallback = self.convert_to_column(self.convert_to_write(fallback, model), model)
            # in _read_group_orderby the result of field to sql will be mogrified and split to
            # e.g SQL('COALESCE(%s->%s') and SQL('to_jsonb(%s))::boolean') as 2 orderby values
            # and concatenated by SQL(',') in the final result, which works in an unexpected way
            sql_field = SQL(
                'COALESCE(%(column)s->(%(company_id)s::"varchar"),to_jsonb(%(fallback)s::%(column_type)s))',
                column=sql_field,
                company_id=company_id,
                fallback=fallback,
                column_type=self.sql_column_type,
            )
            if self.type in ('boolean', 'integer', 'float', 'monetary'):
                return SQL('(%s)::%s', sql_field, self.sql_column_type)
            # here the specified value for a company might be NULL e.g. '{"1": null}'::jsonb
            # the result of current sql_field might be 'null'::jsonb
            # ('null'::jsonb)::text == 'null'
            # ('null'::jsonb->>0)::text IS NULL
            return SQL('(%s->>0)::%s', sql_field, self.sql_column_type)

        return sql_field

    def property_to_sql(self, field_sql: FieldSQL, property_name: str) -> SQL:
        """ Return an :class:`SQL` object that represents the value of the given
        expression from the given table alias.

        The query object is necessary for fields that need to add tables to the query.
        """
        raise ValueError(f"Invalid field property {property_name!r} on {self}")

    def condition_to_sql(self, table: TableSQL, field_expr: str, operator: str, value) -> SQL:
        """ Return an :class:`SQL` object that represents the domain condition
        given by the triple ``(field_expr, operator, value)`` with the given
        table alias, and in the context of the given query.

        This method should use the model to resolve the SQL and check access
        of the field.
        """
        sql_expr = self._condition_to_sql(table, field_expr, operator, value)
        if self.company_dependent:
            sql_expr = self._condition_to_sql_company(table, sql_expr, field_expr, operator, value)
        return sql_expr

    def _condition_to_sql(self, table: TableSQL, field_expr: str, operator: str, value) -> SQL:
        model = table._model
        fname, property_name = parse_field_expr(field_expr)
        sql_field = table[fname]

        if not property_name:
            def _value_to_column(v):
                return self.convert_to_column(v, model, validate=False)
        else:
            # reading a property, keep value as-is
            def _value_to_column(v):
                return v
            sql_field = sql_field[property_name]

        # support for SQL value
        if operator in SQL_OPERATORS and isinstance(value, SQL):
            condition = (field_expr, operator, value)
            raise TypeError(f"Unexpected SQL in condition {condition}, use Domain.custom() instead")

        # nullability
        can_be_null = self not in model.env.registry.not_null_fields

        # operator: in (equality)
        if operator in ('in', 'not in'):
            assert isinstance(value, COLLECTION_TYPES), \
                f"condition_to_sql() 'in' operator expects a collection, not a {value!r}"
            params = tuple(_value_to_column(v) for v in value if v is not False and v is not None)
            null_in_condition = len(params) < len(value)
            # if we have a value treated as null
            if (null_value := self.falsy_value) is not None:
                null_value = _value_to_column(null_value)
                if null_value in params:
                    null_in_condition = True
                elif null_in_condition:
                    params = (*params, null_value)

            sql = None
            if params:
                sql = SQL("%s%s%s", sql_field, SQL_OPERATORS[operator], params)

            if (operator == 'in') == null_in_condition:
                # field in {val, False} => field IN vals OR field IS NULL
                # field not in {val} => field NOT IN vals OR field IS NULL
                if not can_be_null:
                    return sql or SQL("FALSE")
                sql_null = SQL("%s IS NULL", sql_field)
                return SQL("(%s OR %s)", sql, sql_null) if sql else sql_null

            elif operator == 'not in' and null_in_condition and not sql:
                # if we have a base query, null values are already excluded
                return SQL("%s IS NOT NULL", sql_field) if can_be_null else SQL("TRUE")

            assert sql, f"Missing sql query for {operator} {value!r}"
            return sql

        # operator: like
        if operator.endswith('like'):
            # cast value to text for any like comparison
            sql_left = sql_field if self.is_text else SQL("%s::text", sql_field)

            # add wildcard and unaccent depending on the operator
            need_wildcard = '=' not in operator
            if need_wildcard:
                sql_value = SQL("%s", f"%{value}%")
            else:
                sql_value = SQL("%s", str(value))
            if operator.endswith('ilike'):
                sql_left = model.env.registry.unaccent(sql_left)
                sql_value = model.env.registry.unaccent(sql_value)

            sql = SQL("%s%s%s", sql_left, SQL_OPERATORS[operator], sql_value)
            if operator in Domain.NEGATIVE_OPERATORS and can_be_null:
                sql = SQL("(%s OR %s IS NULL)", sql, sql_field)
            return sql

        # operator: inequality
        if operator in ('>', '<', '>=', '<='):
            accept_null_value = False
            if (null_value := self.falsy_value) is not None:
                value = self.convert_to_cache(value, model) or null_value
                accept_null_value = can_be_null and (
                    null_value < value if operator == '<' else
                    null_value > value if operator == '>' else
                    null_value <= value if operator == '<=' else
                    null_value >= value  # operator == '>='
                )
            sql_value = SQL("%s", _value_to_column(value))

            sql = SQL("%s%s%s", sql_field, SQL_OPERATORS[operator], sql_value)
            if accept_null_value:
                sql = SQL("(%s OR %s IS NULL)", sql, sql_field)
            return sql

        # operator: any
        # Note: relational operators overwrite this function for a more specific
        # behaviour, here we check just the field against the subselect.
        # Example usage: ('id', 'any!', Query | SQL)
        if operator in ('any!', 'not any!'):
            if isinstance(value, Query):
                subselect = value.subselect()
            elif isinstance(value, SQL):
                subselect = SQL("(%s)", value)
            else:
                raise TypeError(f"condition_to_sql() operator 'any!' accepts SQL or Query, got {value}")
            sql_operator = SQL_OPERATORS["in" if operator == "any!" else "not in"]
            return SQL("%s%s%s", sql_field, sql_operator, subselect)

        raise NotImplementedError(f"Invalid operator {operator!r} for SQL in domain term {(field_expr, operator, value)!r}")

    def _condition_to_sql_company(self, table: TableSQL, sql_expr: SQL, field_expr: str, operator: str, value) -> SQL:
        """ Add a not null condition on the field for company-dependent fields to use an existing index for better performance."""
        model = table._model
        if (
            self.company_dependent
            and self.index == 'btree_not_null'
            and not (self.type in ('datetime', 'date') and field_expr != self.name)  # READ_GROUP_NUMBER_GRANULARITY is not supported
            and model.env['ir.default']._evaluate_condition_with_fallback(model._name, field_expr, operator, value) is False
        ):
            return SQL('(%s IS NOT NULL AND %s)', SQL.identifier(table._alias, self.name), sql_expr)
        return sql_expr

    ############################################################################
    #
    # Expressions and filtering of records
    #

    def expression_getter(self, field_expr: str) -> Callable[[BaseModel], typing.Any]:
        """ Given some field expression (what you find in domain conditions),
        return a function that returns the corresponding expression for a record::

            field = record._fields['create_date']
            get_value = field.expression_getter('create_date.month_number')
            month_number = get_value(record)
        """
        if field_expr == self.name:
            return self.__get__
        raise ValueError(f"Expression not supported on {self}: {field_expr!r}")

    def filter_function[M: BaseModel](self, records: M, field_expr: str, operator: str, value) -> Callable[[M], M]:
        assert operator not in Domain.NEGATIVE_OPERATORS, "only positive operators are implemented"
        getter = self.expression_getter(field_expr)
        # assert not isinstance(value, (SQL, Query))

        # -------------------------------------------------
        # operator: in (equality)
        if operator == 'in':
            assert isinstance(value, COLLECTION_TYPES) and value, \
                f"filter_function() 'in' operator expects a collection, not a {type(value)}"
            if not isinstance(value, AbstractSet):
                value = set(value)
            if False in value or self.falsy_value in value:
                if len(value) == 1:
                    return lambda rec: not getter(rec)
                return lambda rec: (val := getter(rec)) in value or not val
            return lambda rec: getter(rec) in value

        # -------------------------------------------------
        # operator: like
        if operator.endswith('like'):
            # we may get a value which is not a string
            if operator.endswith('ilike'):
                # ilike uses unaccent and lower-case comparison
                unaccent_python = records.env.registry.unaccent_python

                def unaccent(x):
                    return unaccent_python(str(x).lower()) if x else ''
            else:
                def unaccent(x):
                    return str(x) if x else ''

            # build a regex that matches the SQL-like expression
            # note that '\' is used for escaping in SQL
            def build_like_regex(value: str, exact: bool):
                yield '^' if exact else '.*'
                escaped = False
                for char in value:
                    if escaped:
                        escaped = False
                        yield re.escape(char)
                    elif char == '\\':
                        escaped = True
                    elif char == '%':
                        yield '.*'
                    elif char == '_':
                        yield '.'
                    else:
                        yield re.escape(char)
                if exact:
                    yield '$'
                # no need to match r'.*' in else because we only use .match()

            like_regex = re.compile("".join(build_like_regex(unaccent(value), "=" in operator)), flags=re.DOTALL)
            return lambda rec: like_regex.match(unaccent(getter(rec)))

        # -------------------------------------------------
        # operator: inequality
        if pyop := PYTHON_INEQUALITY_OPERATOR.get(operator):
            can_be_null = False
            if (null_value := self.falsy_value) is not None:
                value = value or null_value
                can_be_null = (
                    null_value < value if operator == '<' else
                    null_value > value if operator == '>' else
                    null_value <= value if operator == '<=' else
                    null_value >= value  # operator == '>='
                )

            def check_inequality(rec):
                rec_value = getter(rec)
                try:
                    if rec_value is False or rec_value is None:
                        return can_be_null
                    return pyop(rec_value, value)
                except (ValueError, TypeError):
                    # ignoring error, type mismatch
                    return False
            return check_inequality

        # -------------------------------------------------
        raise NotImplementedError(f"Invalid simple operator {operator!r}")

    ############################################################################
    #
    # Alternatively stored fields: if fields don't have a `column_type` (not
    # stored as regular db columns) they go through a read/create/write
    # protocol instead
    #

    def read(self, records: BaseModel) -> None:
        """ Read the value of ``self`` on ``records``, and store it in cache. """
        if not self.column_type:
            raise NotImplementedError("Method read() undefined on %s" % self)

    def create(self, record_values: Sequence[tuple[BaseModel, typing.Any]]) -> None:
        """ Write the value of ``self`` on the given records, which have just
        been created.

        :param record_values: a list of pairs ``(record, value)``, where
            ``value`` is in the format of method :meth:`BaseModel.write`
        """
        for record, value in record_values:
            self.write(record, value)

    def write(self, records: BaseModel, value: typing.Any) -> None:
        """ Write the value of ``self`` on ``records``. This method must update
        the cache and prepare database updates.

        :param records:
        :param value: a value in any format
        """
        # discard recomputation of self on records
        records.env.remove_to_compute(self, records)

        # discard the records that are not modified
        cache_value = self.convert_to_cleaned_cache(value, records)
        records = self._filter_not_equal(records, cache_value)
        if not records:
            return

        # update the cache
        self._update_cache(records, cache_value, dirty=True)

    ############################################################################
    #
    # Cache management methods
    #

    @typing.final
    def _get_cache(self, env: Environment) -> MutableMapping[IdType, C | None]:
        """ Return the field's cache, i.e., a mutable mapping from record id to
        a cache value.  The cache may be environment-specific.  This mapping is
        the way to retrieve a field's value for a given record.

        Calling this function multiple times, always returns the same mapping
        instance for a given environment, unless the transaction was entirely
        invalidated.
        """
        field_cache = env._field_cache_memo.get(self)
        if field_cache is None:
            env._field_cache_memo[self] = field_cache = self._get_cache_impl(env)
        return field_cache

    def _get_cache_impl(self, env: Environment) -> MutableMapping[IdType, C | None]:
        """ Implementation of :meth:`_get_cache`.  This method may provide a
        view to the actual cache, depending on the needs of the field.
        """
        cache = env.transaction.field_data[self]
        if self in env._field_depends_context:
            cache = cache.setdefault(env.cache_key(self), {})
        return cache

    def _invalidate_cache(self, env: Environment, ids: Collection[IdType] | None = None) -> None:
        """ Invalidate the field's cache for the given ids, or all record ids if ``None``. """
        cache = env.transaction.field_data.get(self)
        if not cache:
            return

        caches = cache.values() if self in env._field_depends_context else (cache,)
        for field_cache in caches:
            if ids is None:
                field_cache.clear()
                continue
            for id_ in ids:
                field_cache.pop(id_, None)

    def _get_all_cache_ids(self, env: Environment) -> Collection[IdType]:
        """ Return all the record ids that have a value in cache in any environment. """
        cache = env.transaction.field_data[self]
        if self in env._field_depends_context:
            # trick to cheaply "merge" the keys of the environment-specific dicts
            return collections.ChainMap(*cache.values())
        return cache

    def _cache_missing_ids(self, records: BaseModel) -> Iterator[IdType]:
        """ Generator of ids that have no value in cache. """
        field_cache = self._get_cache(records.env)
        return (id_ for id_ in records._ids if id_ not in field_cache)

    def _filter_not_equal(self, records: ModelType, cache_value: C | None) -> ModelType:
        """ Return the subset of ``records`` for which the value of ``self`` is
        either not in cache, or different from ``cache_value``.
        """
        field_cache = self._get_cache(records.env)
        ids_to_update = tuple(
            record_id
            for record_id in records._ids
            if field_cache.get(record_id, SENTINEL) != cache_value
        )
        return records.__class__(records.env, ids_to_update, records._prefetch_ids)

    def _to_prefetch(self, record: ModelType) -> ModelType:
        """ Return a recordset including ``record`` to prefetch the field. """
        ids = expand_ids(record.id, record._prefetch_ids)
        field_cache = self._get_cache(record.env)
        prefetch_ids = (id_ for id_ in ids if id_ not in field_cache)
        return record.browse(prefetch_ids)

    def _insert_cache(self, records: BaseModel, values: Iterable) -> None:
        """ Update the cache of the given records with the corresponding values,
        ignoring the records that already have a value in cache.  This
        enables to keep the pending updates of records, and flush them later.
        """
        field_cache = self._get_cache(records.env)
        # call setdefault for all ids, values (looping in C)
        # this is ~15% faster than the equivalent:
        # ```
        # for record, value in zip(records._ids, values):
        #   field_cache.setdefault(record, value)
        # ```
        collections.deque(map(field_cache.setdefault, records._ids, values), maxlen=0)

    def _update_cache(self, records: BaseModel, cache_value: C | None, dirty: bool = False) -> None:
        """ Update the value in the cache for the given records, and optionally
        make the field dirty for those records (for stored column fields only).

        One can normally make a clean field dirty but not the other way around.
        Updating a dirty field without ``dirty=True`` is a programming error and
        logs an error.

        :param dirty: whether ``field`` must be made dirty on ``record`` after
            the update
        """
        env = records.env
        field_cache = self._get_cache(env)
        for id_ in records._ids:
            field_cache[id_] = cache_value

        # dirty only makes sense for stored column fields
        if self.column_type and self.store:
            if dirty:
                env._field_dirty[self].update(id_ for id_ in records._ids if id_)
            else:
                dirty_ids = env._field_dirty.get(self)
                if dirty_ids and not dirty_ids.isdisjoint(records._ids):
                    _logger.error(
                        "Field._update_cache() updating the value on %s.%s where dirty flag is already set",
                        records, self.name, stack_info=True,
                    )

    ############################################################################
    #
    # Descriptor methods
    #

    def __get__(self, record: BaseModel, owner=None) -> T:
        """ return the value of field ``self`` on ``record`` """
        if record is None:
            return self         # the field is accessed through the owner class

        # check field access
        env = record.env
        env.su or self in env._field_access_memo or record.check_field_access(self, 'read')

        record_len = len(record._ids)
        if record_len != 1:
            if record_len:
                # let ensure_one() raise the proper exception
                record.ensure_one()
                assert False, "unreachable"
            # null record -> return the null value for this field
            value = self.convert_to_cache(False, record, validate=False)
            return self.convert_to_record(value, record)

        if self.compute and self.store and env.transaction.tocompute.get(self):
            # process pending computations
            self.recompute(record)

        try:
            field_cache = env._field_cache_memo[self]
        except KeyError:
            field_cache = self._get_cache(env)

        record_id = record._ids[0]
        try:
            value = field_cache[record_id]
            # convert to record may also throw a KeyError if the value is not
            # in cache, in that case, the fallbacks should be implemented to
            # read it correctly
            return self.convert_to_record(value, record)
        except KeyError:
            pass
        # behavior in case of cache miss:
        #
        #   on a real record:
        #       stored -> fetch from database (computation done above)
        #       not stored and computed -> compute
        #       not stored and not computed -> default
        #
        #   on a new record w/ origin:
        #       stored and not (computed and readonly) -> fetch from origin
        #       stored and computed and readonly -> compute
        #       not stored and computed -> compute
        #       not stored and not computed -> default
        #
        #   on a new record w/o origin:
        #       stored and computed -> compute
        #       stored and not computed -> new delegate or default
        #       not stored and computed -> compute
        #       not stored and not computed -> default
        #
        if self.store and record_id:
            # real record: fetch from database
            recs = self._to_prefetch(record)
            try:
                recs._fetch_field(self)
                fallback_single = False
            except AccessError:
                if len(recs) == 1:
                    raise
                fallback_single = True
            if fallback_single:
                record._fetch_field(self)
            value = field_cache.get(record_id, SENTINEL)
            if value is SENTINEL:
                raise MissingError("\n".join([
                    env._("Record does not exist or has been deleted."),
                    env._("(Record: %(record)s, User: %(user)s)", record=record, user=env.uid),
                ])) from None

        elif self.store and record._origin and not (self.compute and self.readonly):
            # new record with origin: fetch from origin, and assign the
            # records to prefetch in cache (which is necessary for
            # relational fields to "map" prefetching ids to their value)
            recs = self._to_prefetch(record)
            try:
                for rec in recs:
                    if (rec_origin := rec._origin):
                        value = self.convert_to_cache(rec_origin[self.name], rec, validate=False)
                        self._update_cache(rec, value)
                fallback_single = False
            except (AccessError, KeyError, MissingError):
                if len(recs) == 1:
                    raise
                fallback_single = True
            if fallback_single:
                value = self.convert_to_cache(record._origin[self.name], record, validate=False)
                self._update_cache(record, value)
            # get the final value (see patches in x2many fields)
            value = field_cache[record_id]

        elif self.compute:
            # non-stored field or new record without origin: compute
            if env.is_protected(self, record):
                value = self.convert_to_cache(False, record, validate=False)
                self._update_cache(record, value)
            else:
                recs = record if self.recursive else self._to_prefetch(record)

                # at most three iterations
                recs0 = recs
                while True:
                    try:
                        self.compute_value(recs)
                        break
                    except (AccessError, MissingError):
                        if len(recs) == 1:
                            raise
                        if recs is recs0:  # first iteration only
                            recs = recs.exists()._filtered_access('read')
                            (recs0 - recs).invalidate_recordset()
                            if record not in recs:
                                raise
                            if len(recs0) == len(recs):
                                recs = record
                        else:  # second iteration only
                            recs = record

                missing_recs_ids = tuple(self._cache_missing_ids(recs))
                if missing_recs_ids:
                    missing_recs = record.browse(missing_recs_ids)
                    if self.readonly and not self.store:
                        raise ValueError(f"Compute method failed to assign {missing_recs}.{self.name}")
                    # fallback to null value if compute gives nothing, do it for every unset record
                    false_value = self.convert_to_cache(False, record, validate=False)
                    self._update_cache(missing_recs, false_value)

                # cache could have been entirely invalidated by compute
                # as some compute methods call indirectly env.invalidate_all()
                field_cache = self._get_cache(env)
                value = field_cache[record_id]

        elif self.type == 'many2one' and self.delegate and not record_id:
            # parent record of a new record: new record, with the same
            # values as record for the corresponding inherited fields
            def is_inherited_field(name):
                field = record._fields[name]
                return field.inherited and field.related.split('.')[0] == self.name

            parent = record.env[self.comodel_name].new({
                name: value
                for name, value in record._cache.items()
                if is_inherited_field(name)
            })
            # in case the delegate field has inverse one2many fields, this
            # updates the inverse fields as well
            value = self.convert_to_cache(parent, record, validate=False)
            self._update_cache(record, value)
            # set inverse fields on new records in the comodel
            # TODO move this logic to _update_cache?
            if inv_recs := parent.filtered(lambda r: not r.id):
                for invf in env.registry.field_inverses[self]:
                    invf._update_inverse(inv_recs, record)

        else:
            # non-stored field or stored field on new record: default value
            value = self.convert_to_cache(False, record, validate=False)
            self._update_cache(record, value)
            defaults = record.default_get([self.name])
            if self.name in defaults:
                # The null value above is necessary to convert x2many field
                # values. For instance, converting [(Command.LINK, id)]
                # accesses the field's current value, then adds the given
                # id. Without an initial value, the conversion ends up here
                # to determine the field's value, and generates an infinite
                # recursion.
                value = self.convert_to_cache(defaults[self.name], record)
                self._update_cache(record, value)
            # get the final value (see patches in x2many fields)
            value = field_cache[record_id]

        return self.convert_to_record(value, record)

    @typing.final
    def __set__(self, records: BaseModel, value) -> None:
        """ set the value of field ``self`` on ``records`` """
        records.update({self.name: value})

    ############################################################################
    #
    # Computation of field values
    #

    def recompute(self, records: BaseModel) -> None:
        """ Process the pending computations of ``self`` on ``records``. This
        should be called only if ``self`` is computed and stored.
        """
        to_compute_ids = records.env.transaction.tocompute.get(self)
        if not to_compute_ids:
            return

        def apply_except_missing(func, records):
            """ Apply `func` on `records`, with a fallback ignoring non-existent records. """
            try:
                func(records)
                return
            except MissingError:
                pass

            existing = records.exists()
            if existing:
                func(existing)
            # mark the field as computed on missing records, otherwise they
            # remain to compute forever, which may lead to an infinite loop
            missing = records - existing
            for f in records.pool.field_computed[self]:
                records.env.remove_to_compute(f, missing)

        if self.recursive:
            # recursive computed fields are computed record by record, in order
            # to recursively handle dependencies inside records
            def recursive_compute(records):
                for record in records:
                    if record.id in to_compute_ids:
                        self.compute_value(record)

            apply_except_missing(recursive_compute, records)
            return

        for record in records:
            if record.id in to_compute_ids:
                ids = tuple(expand_ids(record.id, to_compute_ids))
                recs = record.browse(ids[:IN_MAX]).with_prefetch(ids)
                try:
                    apply_except_missing(self.compute_value, recs)
                    continue
                except AccessError:
                    pass
                self.compute_value(record)

    def compute_value(self, records: BaseModel) -> None:
        """ Invoke the compute method on ``records``; the results are in cache. """
        env = records.env
        if self.compute_sudo:
            records = records.sudo()
        fields = records.pool.field_computed[self]

        # Just in case the compute method does not assign a value, we already
        # mark the computation as done. This is also necessary if the compute
        # method accesses the old value of the field: the field will be fetched
        # with _read(), which will flush() it. If the field is still to compute,
        # the latter flush() will recursively compute this field!
        for field in fields:
            if field.store:
                env.remove_to_compute(field, records)

        try:
            with records.env.protecting(fields, records):
                records._compute_field_value(self)
        except Exception:
            for field in fields:
                if field.store:
                    env.add_to_compute(field, records)
            raise

    def determine_inverse(self, records):
        """ Given the value of ``self`` on ``records``, inverse the computation. """
        determine(self.inverse, records)

    def determine_domain(self, records: BaseModel, operator: str, value) -> typing.Any:
        """ Return a domain representing a condition on ``self``. """
        return determine(self.search, records, operator, value)

    def determine_group_expand(self, records, values, domain):
        """ Return the groups to add when grouping by ``self`` (see ``group_expand``). """
        return determine(self.group_expand, records, values, domain)


# forward-reference to models because we have this last cyclic dependency
# it is used in this file only for asserts
from . import models as _models  # noqa: E402

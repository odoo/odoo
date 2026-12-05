from __future__ import annotations

import math
import typing
from operator import attrgetter

from odoo.exceptions import AccessError
from odoo.tools import SQL, float_compare, float_is_zero, float_repr, float_round
from odoo.tools.misc import SENTINEL, Sentinel

from .fields import Field
from .utils import RegistrySetupError, setup_warning

if typing.TYPE_CHECKING:
    from .types import BaseModel, Environment
    from numbers import Number


class Integer(Field[int, int]):
    """ Encapsulates an :class:`int`. """
    type = 'integer'
    _column_type = ('int4', 'int4')
    falsy_value = 0

    aggregator = 'sum'

    def _get_attrs(self, model_class, name):
        res = super()._get_attrs(model_class, name)
        # The default aggregator is None for sequence fields
        if 'aggregator' not in res and name == 'sequence':
            res['aggregator'] = None
        return res

    def convert_to_column(self, value: Number | str | bool | None, record, values=None, validate=True) -> int:
        return int(value or 0)

    def convert_to_cache(self, value, records, validate=True):
        return int(value or 0)

    def convert_to_record(self, value, record):
        return value or 0

    def convert_to_export(self, value, record):
        if value or value == 0:
            return value
        return ''

    def convert_to_write(self, value, record) -> int:
        """Write format: number | numeric string | bool | None"""
        return self.convert_to_cache(value, record)

    def _condition_to_sql(self, table, field_expr, operator, value):
        # a non-integral operand must not be truncated by the int conversion of the operand:
        # no integer equals it, and inequalities round it towards the excluded side
        if operator in ('in', 'not in'):
            # an integer never equals a non-integral float (2.5): drop those, they can't match or exclude anything
            integers = [v for v in value if not (isinstance(v, float) and not v.is_integer())]
            # some values were dropped
            if len(integers) < len(value):
                # nothing left: decide here, the base method would treat the dropped values as null
                if not integers:
                    return SQL("FALSE") if operator == 'in' else SQL("TRUE")
                value = integers
        elif isinstance(value, float):
            if operator in ('<', '>='):
                value = math.ceil(value)
            elif operator in ('>', '<='):
                value = math.floor(value)
        return super()._condition_to_sql(table, field_expr, operator, value)


class Float(Field[float, float]):
    """ Encapsulates a :class:`float`.

    The precision digits are given by the (optional) ``digits`` attribute.

    :param digits: a pair (total, decimal) or a string referencing a
        :class:`~odoo.addons.base.models.decimal_precision.DecimalPrecision` record name.
    :type digits: tuple(int,int) or str

    :param min_display_digits: An int or a string referencing a
        :class:`~odoo.addons.base.models.decimal_precision.DecimalPrecision` record name.
        Represents the minimum number of decimal digits to display in the UI.
        So if it's equal to 3:
        - `3.1` will be shown as `'3.100'`.
        - `3.1234` will be shown as `'3.1234'`.
    :type min_display_digits: int or str

    When a float is a quantity associated with an unit of measure, it is important
    to use the right tool to compare or round values with the correct precision.

    The Float class provides some static methods for this purpose:

    :func:`~odoo.fields.Float.round()` to round a float with the given precision.
    :func:`~odoo.fields.Float.is_zero()` to check if a float equals zero at the given precision.
    :func:`~odoo.fields.Float.compare()` to compare two floats at the given precision.

    .. admonition:: Example

        To round a quantity with the precision of the Product Unit decimal precision::

            digits = self.env['decimal.precision'].precision_get('Product Unit')
            fields.Float.round(self.product_uom_qty, precision_digits=digits)

        To check if the quantity is zero with the precision of the Product Unit::

            digits = self.env['decimal.precision'].precision_get('Product Unit')
            fields.Float.is_zero(self.product_uom_qty, precision_digits=digits)

        To compare two quantities::

            digits = self.env['decimal.precision'].precision_get('Product Unit')
            fields.Float.compare(self.product_uom_qty, self.qty_done, precision_digits=digits)

        The compare helper uses the __cmp__ semantics for historic purposes, therefore
        the proper, idiomatic way to use this helper is like so:

            if result == 0, the first and second floats are equal
            if result < 0, the first float is lower than the second
            if result > 0, the first float is greater than the second
    """

    type = 'float'
    _digits: str | tuple[int, int] | typing.Literal[0, False] | None = None  # digits argument passed to class initializer
    _min_display_digits: str | int | None = None
    falsy_value = 0.0
    aggregator = 'sum'

    def __init__(
        self,
        string: str | Sentinel = SENTINEL,
        digits: str | tuple[int, int] | typing.Literal[0, False] | Sentinel | None = SENTINEL,
        min_display_digits: str | int | Sentinel | None = SENTINEL,
        **kwargs,
    ):
        super().__init__(string=string, _digits=digits, _min_display_digits=min_display_digits, **kwargs)

    def _get_attrs(self, model_class, name):
        attrs = super()._get_attrs(model_class, name)
        # a minimum display precision without digits stores exact values (numeric column, no rounding);
        # decided after merging the base fields, so that an override keeps their digits
        if '_digits' not in attrs and '_min_display_digits' in attrs:
            attrs['_digits'] = False
        return attrs

    @property
    def _column_type(self):
        # Explicit support for "falsy" digits (0, False) to indicate a NUMERIC
        # field with no fixed precision. The values are saved in the database
        # with all significant digits.
        # FLOAT8 type is still the default when there is no precision because it
        # is faster for most operations (sums, etc.)
        return ('numeric', 'numeric') if self._digits is not None else \
               ('float8', 'double precision')

    def get_digits(self, env: Environment) -> tuple[int, int] | typing.Literal[0, False] | None:
        if isinstance(self._digits, str):
            precision = env['decimal.precision'].precision_get(self._digits)
            return 16, precision
        else:
            return self._digits

    def get_min_display_digits(self, env):
        if isinstance(self._min_display_digits, str):
            return env['decimal.precision'].precision_get(self._min_display_digits)
        return self._min_display_digits

    _related__digits = property(attrgetter('_digits'))
    _related__min_display_digits = property(attrgetter('_min_display_digits'))

    def _description_digits(self, env: Environment) -> tuple[int, int] | typing.Literal[0, False] | None:
        return self.get_digits(env)

    def _description_min_display_digits(self, env):
        return self.get_min_display_digits(env)

    def convert_to_column(self, value: Number | typing.Literal[False] | None, record, values=None, validate=True) -> float | str:
        value_float = value = float(value or 0.0)
        if digits := self.get_digits(record.env):
            scale = digits[1]
            value_float = float_round(value, precision_digits=scale)
            value = float_repr(value_float, precision_digits=scale)
        if self.company_dependent:
            return value_float
        return value

    def convert_to_cache(self, value, records, validate=True):
        # apply rounding here, otherwise value in cache may be wrong!
        value = float(value or 0.0)
        digits = self.get_digits(records.env)
        return float_round(value, precision_digits=digits[1]) if digits else value

    def convert_to_record(self, value, record):
        return value or 0.0

    def convert_to_export(self, value, record):
        if value or value == 0.0:
            return value
        return ''

    def convert_to_write(self, value, record) -> float:
        return self.convert_to_cache(value, record, validate=False)

    round = staticmethod(float_round)
    is_zero = staticmethod(float_is_zero)
    compare = staticmethod(float_compare)


class Monetary(Field[float, float]):
    """ Encapsulates a :class:`float` expressed in a given
    :class:`res_currency<odoo.addons.base.models.res_currency.ResCurrency>`.

    The decimal precision and currency symbol are taken from the ``currency_field`` attribute.

    :param str currency_field: name of the :class:`Many2one` field
        holding the :class:`res_currency <odoo.addons.base.models.res_currency.ResCurrency>`
        this monetary field is expressed in (default: `\'currency_id\'`)
    """
    type = 'monetary'
    # Monetary fields need their corresponding currency field in cache for rounding values.
    write_sequence = 10
    _column_type = ('numeric', 'numeric')
    falsy_value = 0.0

    currency_field: Field | None = None
    aggregator = 'sum'

    def __init__(self, string: str | Sentinel = SENTINEL, currency_field: str | Sentinel = SENTINEL, **kwargs):
        super().__init__(string=string, currency_field=currency_field, **kwargs)

    def _description_currency_field(self, env: Environment) -> str | None:
        return self.get_currency_field(env[self.model_name])

    def _description_aggregator(self, env: Environment):
        model = env[self.model_name]
        currency_field_name = self.get_currency_field(model)
        currency_field = model._fields[currency_field_name]
        # The currency field needs to be aggregable too
        if not currency_field.column_type or not currency_field.store:
            query = model._as_query(ordered=False)
            try:
                model._read_group_select(query.table, f"{currency_field_name}:array_agg_distinct")
            except (ValueError, AccessError):
                return None

        return super()._description_aggregator(env)

    def get_currency_field(self, model: BaseModel) -> str | None:
        """ Return the name of the currency field. """
        return self.currency_field or (
            'currency_id' if 'currency_id' in model._fields else
            'x_currency_id' if 'x_currency_id' in model._fields else
            None
        )

    def _setup(self, model):
        super()._setup(model)
        if self.related and self.inherited:
            self.currency_field = self.related_field.get_currency_field(model.env[self.related_field.model_name])

        cur_field = self.get_currency_field(model)
        currency_field = model._fields.get(cur_field)
        if currency_field is None:
            raise RegistrySetupError(f"{self}: unknown currency_field {cur_field!r}")
        currency_field.setup(model)
        if currency_field.type != 'many2one' or currency_field.comodel_name != 'res.currency':
            setup_warning(self, f"currency_field {cur_field!r} should be a many2one to res.currency")

    def convert_to_column_insert(self, value, record, values=None, validate=True) -> float | str:
        # retrieve currency from values or record
        currency_field_name = self.get_currency_field(record)
        currency_field = record._fields[currency_field_name]
        if values and currency_field_name in values:
            dummy = record.new({currency_field_name: values[currency_field_name]})
            currency = dummy[currency_field_name]
        elif values and currency_field.related and currency_field.related.split('.')[0] in values:
            related_field_name = currency_field.related.split('.')[0]
            dummy = record.new({related_field_name: values[related_field_name]})
            currency = dummy[currency_field_name]
        else:
            # Note: this is wrong if 'record' is several records with different
            # currencies, which is functional nonsense and should not happen.
            # sudo and only fetch the currency record in case the user doesn't
            # have the read permission of the currency field.
            currency = record[:1].sudo().with_context(prefetch_fields=False)[currency_field_name]
            currency = currency.with_env(record.env)

        value = float(value or 0.0)
        if currency:
            return float_repr(currency.round(value), currency.decimal_places)
        return value

    def convert_to_cache(self, value, records, validate=True):
        # cache format: float
        value = float(value or 0.0)
        if value and validate:
            # FIXME @rco-odoo: currency may not be already initialized if it is
            # a function or related field!
            currency_field = self.get_currency_field(records)
            # sudo and only fetch the currency record in case the user doesn't
            # have the read permission of the currency field.
            currency = records.sudo().with_context(prefetch_fields=False)[currency_field]
            currency = currency.with_env(records.env)
            if len(currency) > 1:
                raise ValueError("Got multiple currencies while assigning values of monetary field %s" % str(self))
            elif currency:
                value = currency.round(value)
                # convert the rounded value to ``str`` and then to ``float`` to mimic the data flow of flushing and
                # fetching, which promises ``value_written_to_cache == value_fetched_from_database`` even if the
                # ``round`` method is not perfect.
                value = float(float_repr(value, currency.decimal_places))
        return value

    def convert_to_record(self, value, record):
        return value or 0.0

    def convert_to_write(self, value, record):
        return value

    def convert_to_export(self, value, record):
        if value or value == 0.0:
            return value
        return ''

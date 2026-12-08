from __future__ import annotations

import enum
import typing
import warnings
from decimal import Decimal
from functools import cached_property
from operator import attrgetter

from odoo.exceptions import AccessError
from odoo.tools import convert_to_decimal, float_compare, float_is_zero, float_round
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
        return self.convert_to_cache(value, record, validate=False)


class DecimalPlaces(enum.Enum):
    """ Special values of Float ``decimal_places``. """
    EXACT = 'exact'


EXACT = DecimalPlaces.EXACT  # stored without rounding; reading it through a record still gives a float


class Float(Field[float, float | Decimal]):
    """ Encapsulates a :class:`float`.

    :param decimal_places: the number of decimal places values are rounded to, a string
        referencing a :class:`~odoo.addons.base.models.decimal_precision.DecimalPrecision`
        record name, or :data:`EXACT` to store values without rounding.
        Without it, values are stored as double precision floats, without rounding.
    :type decimal_places: int or str or EXACT

    :param digits: deprecated, use ``decimal_places``: a pair (unused, decimal places),
        0 or False for :data:`EXACT`, or a decimal precision name.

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
    _decimal_places: str | int | typing.Literal[DecimalPlaces.EXACT] | None = None  # decimal_places argument passed to class initializer
    _min_display_digits: str | int | None = None
    falsy_value = 0.0
    aggregator = 'sum'

    def __init__(
        self,
        string: str | Sentinel = SENTINEL,
        decimal_places: str | int | typing.Literal[DecimalPlaces.EXACT] | Sentinel | None = SENTINEL,
        min_display_digits: str | int | Sentinel | None = SENTINEL,
        **kwargs,
    ):
        # deprecated digits, popped so that it doesn't become a field attribute
        if (digits := kwargs.pop('digits', SENTINEL)) is not SENTINEL:
            warnings.warn("Float(digits=...) is deprecated since 20.2, use Float(decimal_places=...)", DeprecationWarning, stacklevel=2)
            if decimal_places is SENTINEL:
                decimal_places = int(digits[1]) if isinstance(digits, tuple) else EXACT if digits in (0, False) else digits
        if decimal_places is SENTINEL and min_display_digits is not SENTINEL:
            decimal_places = EXACT
        super().__init__(string=string, _decimal_places=decimal_places, _min_display_digits=min_display_digits, **kwargs)

    @cached_property
    def is_decimal(self) -> bool:
        # Company-dependent values are stored in jsonb, which can't hold a Decimal.
        return self._decimal_places is not None and not self.company_dependent

    @property
    def _column_type(self):
        # FLOAT8 is the default without decimal places because it is faster
        # for most operations (sums, etc.)
        return ('numeric', 'numeric') if self.is_decimal else ('float8', 'double precision')

    def get_decimal_places(self, env: Environment) -> int | None:
        # None: values are not rounded (EXACT or no decimal places)
        if isinstance(self._decimal_places, str):
            return env['decimal.precision'].precision_get(self._decimal_places)
        return None if self._decimal_places is EXACT else self._decimal_places

    def get_digits(self, env: Environment) -> tuple[int, int] | typing.Literal[False] | None:
        # web client format: only the decimal places are read, 16 fills the legacy pair
        if self._decimal_places is EXACT:
            return False
        decimal_places = self.get_decimal_places(env)
        return None if decimal_places is None else (16, decimal_places)

    def get_min_display_digits(self, env):
        if isinstance(self._min_display_digits, str):
            return env['decimal.precision'].precision_get(self._min_display_digits)
        return self._min_display_digits

    _related__decimal_places = property(attrgetter('_decimal_places'))
    _related__min_display_digits = property(attrgetter('_min_display_digits'))

    def _description_digits(self, env: Environment) -> tuple[int, int] | typing.Literal[False] | None:
        return self.get_digits(env)

    def _description_min_display_digits(self, env):
        return self.get_min_display_digits(env)

    def convert_to_column(self, value: Number | typing.Literal[False] | None, record, values=None, validate=True) -> float | Decimal:
        return self.convert_to_cache(value, record, validate)

    def convert_to_column_insert(self, value, record, values=None, validate=True):
        # Flush passes the cache value, already rounded: write it as is.
        if not validate and isinstance(value, Decimal):
            return value
        return super().convert_to_column_insert(value, record, values, validate)

    def convert_to_cache(self, value, records, validate=True):
        decimal_places = self.get_decimal_places(records.env)

        # Decimal
        if self.is_decimal:
            return convert_to_decimal(value or 0, decimal_places)

        # Float
        value = float(value or 0.0)

        if decimal_places is not None:
            # apply rounding here, otherwise value in cache may be wrong!
            return float_round(value, precision_digits=decimal_places)

        return value

    def convert_to_record(self, value, record):
        return float(value or 0.0)

    def convert_to_export(self, value, record):
        return value

    def convert_to_write(self, value, record):
        # write() callers compare and compute as floats.
        return float(self.convert_to_cache(value, record, validate=False))

    round = staticmethod(float_round)
    is_zero = staticmethod(float_is_zero)
    compare = staticmethod(float_compare)


class Monetary(Field[float, Decimal]):
    """ Encapsulates a :class:`float` expressed in a given
    :class:`res_currency<odoo.addons.base.models.res_currency.ResCurrency>`.

    The decimal precision and currency symbol are taken from the ``currency_field`` attribute.

    :param str currency_field: name of the :class:`Many2one` field
        holding the :class:`res_currency <odoo.addons.base.models.res_currency.ResCurrency>`
        this monetary field is expressed in (default: `\'currency_id\'`)
    """
    is_decimal = True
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
        query = model._as_query(ordered=False)
        currency_field_name = self.get_currency_field(model)
        currency_field = model._fields[currency_field_name]
        # The currency field needs to be aggregable too
        if not currency_field.column_type or not currency_field.store:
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

    def convert_to_column(self, value, record, values=None, validate=True) -> Decimal:
        return convert_to_decimal(value)

    def convert_to_column_insert(self, value, record, values=None, validate=True) -> Decimal:
        # Flush passes the cache value, already rounded: write it as is.
        if not validate and isinstance(value, Decimal):
            return value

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

        if currency:
            return currency.round(convert_to_decimal(value, digits=currency.decimal_places))
        return convert_to_decimal(value)

    def convert_to_cache(self, value, records, validate=True):
        # cache format: Decimal | None
        if value is False or value is None:
            return None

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

            if currency:
                return currency.round(convert_to_decimal(value, digits=currency.decimal_places))
        return convert_to_decimal(value)

    def convert_to_record(self, value, record):
        return float(value or 0.0)

    def convert_to_write(self, value, record):
        return value

    def convert_to_export(self, value, record):
        return value

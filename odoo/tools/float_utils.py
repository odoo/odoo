# Part of Odoo. See LICENSE file for full copyright and licensing details.

from numbers import Number
from typing import Literal, overload

import builtins
import math
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

SIGNIFICANT_DIGITS = 15  # float precision; digits beyond are binary noise

RoundingMethod = Literal['UP', 'DOWN', 'HALF-UP', 'HALF-DOWN', 'HALF-EVEN']

__all__ = [
    "convert_to_decimal",
    "float_compare",
    "float_div",
    "float_is_zero",
    "float_repr",
    "float_round",
    "float_split",
    "float_split_str",
]


def round(f: float) -> float:
    # Round half away from zero, which float_round relies on. Unlike the builtin round, it:
    # * rounds half away from zero rather than to even
    # * keeps the sign of zero (the builtin returns 0 rather than -0.)
    # * returns a float rather than an int
    roundf = builtins.round(f)
    if builtins.round(f + 1) - roundf != 1:
        return f + math.copysign(0.5, f)
    # copysign ensures round(-0.) -> -0 *and* result is a float
    return math.copysign(roundf, f)


def _float_check_precision(
    precision_digits: int | None = None,
    precision_rounding: float | None = None,
) -> float:
    if precision_rounding is not None and precision_digits is None:
        assert precision_rounding > 0,\
            f"precision_rounding must be positive, got {precision_rounding}"
    elif precision_digits is not None and precision_rounding is None:
        assert precision_digits.is_integer() and precision_digits >= 0,\
            f"precision_digits must be a non-negative integer, got {precision_digits}"
        precision_rounding = 10 ** -precision_digits
    else:
        msg = "exactly one of precision_digits and precision_rounding must be specified"
        raise AssertionError(msg)
    return precision_rounding


@overload
def float_round(
    value: float,
    precision_digits: int,
    rounding_method: RoundingMethod = ...,
) -> float: ...


@overload
def float_round(
    value: float,
    precision_rounding: float,
    rounding_method: RoundingMethod = ...,
) -> float: ...


def float_round(
    value: float,
    precision_digits: int | None = None,
    precision_rounding: float | None = None,
    rounding_method: RoundingMethod = 'HALF-UP',
) -> float:
    """Return ``value`` rounded to ``precision_digits`` decimal digits,
       minimizing IEEE-754 floating point representation errors, and applying
       the tie-breaking rule selected with ``rounding_method``, by default
       HALF-UP (away from zero).
       Precision must be given by ``precision_digits`` or ``precision_rounding``,
       not both!

       :param value: the value to round
       :param precision_digits: number of fractional digits to round to.
       :param precision_rounding: decimal number representing the minimum
           non-zero value at the desired precision (for example, 0.01 for a
           2-digit precision).
       :param rounding_method: the rounding method used:
           - 'HALF-UP' will round to the closest number with ties going away from zero.
           - 'HALF-DOWN' will round to the closest number with ties going towards zero.
           - 'HALF-EVEN' will round to the closest number with ties going to the closest
              even number.
           - 'UP' will always round away from 0.
           - 'DOWN' will always round towards 0.
       :return: rounded float
    """
    rounding_factor = _float_check_precision(precision_digits=precision_digits,
                                             precision_rounding=precision_rounding)
    if rounding_factor == 0 or value == 0:
        return 0.0

    # NORMALIZE - ROUND - DENORMALIZE
    # In order to easily support rounding to arbitrary 'steps' (e.g. coin values),
    # we normalize the value before rounding it as an integer, and de-normalize
    # after rounding: e.g. float_round(1.3, precision_rounding=.5) == 1.5
    # small rounding factors are inverted and multiplied, which reduces rounding errors
    inverted_factor = float_invert(rounding_factor) if rounding_factor < 1 else None
    if inverted_factor:
        normalized_value = value * inverted_factor
    else:
        normalized_value = value / rounding_factor

    # Due to IEEE-754 float/double representation limits, the approximation of the
    # real value may be slightly below the tie limit, resulting in an error of
    # 1 unit in the last place (ulp) after rounding.
    # For example 2.675 == 2.6749999999999998.
    # To correct this, we add a very small epsilon value, scaled to
    # the order of magnitude of the value, to tip the tie-break in the right
    # direction.
    # Credit: discussion with OpenERP community members on bug 882036
    # |value| * 2**-52 would be the minimal size, 2**-50 is more tolerant of
    # inaccuracies accumulated after multiple floating point operations
    signed_epsilon = normalized_value * 2**-50
    epsilon = abs(signed_epsilon)

    match rounding_method:
        case 'HALF-UP':  # 0.5 rounds away from 0
            result = round(normalized_value + signed_epsilon)
        case 'HALF-EVEN':  # 0.5 rounds towards closest even number
            integral = math.floor(normalized_value)
            remainder = abs(normalized_value - integral)
            is_half = abs(0.5 - remainder) < epsilon
            # if is_half & integral is odd, add odd bit to make it even
            result = integral + (integral & 1) if is_half else round(normalized_value)
        case 'HALF-DOWN':  # 0.5 rounds towards 0
            result = round(normalized_value - signed_epsilon)
        case 'UP':  # round to number furthest from zero
            result = math.trunc(normalized_value + math.copysign(1 - epsilon, normalized_value))
        case 'DOWN':  # round to number closest to zero
            result = math.trunc(normalized_value + signed_epsilon)
        case _:
            msg = f"unknown rounding method: {rounding_method}"
            raise ValueError(msg)

    return result / inverted_factor if inverted_factor else result * rounding_factor


def convert_to_decimal(value: Number | str | None, digits: int | None = None) -> Decimal:
    """Return ``value`` as a :class:`~decimal.Decimal`, rounded half-up to
    ``digits`` decimal places if given.

    :param value: the value to convert; falsy values give ``Decimal(0)``
    :param digits: number of decimal places to round to, or ``None`` to keep
        all significant digits
    :return: the converted value
    """
    if isinstance(value, str) and value:
        # same error type as float() so callers handle ValueError
        try:
            value = Decimal(value)
        except InvalidOperation:
            # from None: the chained InvalidOperation adds no information
            raise ValueError(f"Invalid number: {value!r}") from None
    if digits is None:
        if isinstance(value, float):
            return Decimal(repr(value))
        return value if isinstance(value, Decimal) else Decimal(value or 0)
    if not value:
        return Decimal(0).scaleb(-digits)
    if isinstance(value, float):
        value = Decimal(value)
        noise_exp = min(value.adjusted() - SIGNIFICANT_DIGITS + 1, -digits)
        value = value.quantize(Decimal(1).scaleb(noise_exp), ROUND_HALF_UP)
    return Decimal(value).quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP)


@overload
def float_is_zero(
    value: float,
    precision_digits: int,
) -> bool: ...


@overload
def float_is_zero(
    value: float,
    precision_rounding: float,
) -> bool: ...


def float_is_zero(
    value: float,
    precision_digits: int | None = None,
    precision_rounding: float | None = None,
) -> bool:
    """Returns true if ``value`` is small enough to be treated as
       zero at the given precision (smaller than the corresponding *epsilon*).
       The precision (``10**-precision_digits`` or ``precision_rounding``)
       is used as the zero *epsilon*: values less than that are considered
       to be zero.
       Precision must be given by ``precision_digits`` or ``precision_rounding``,
       not both!

       Warning: ``float_is_zero(value1-value2)`` is not equivalent to
       ``float_compare(value1,value2) == 0``, as the former will round after
       computing the difference, while the latter will round before, giving
       different results for e.g. 0.006 and 0.002 at 2 digits precision.

       :param precision_digits: number of fractional digits to round to.
       :param precision_rounding: decimal number representing the minimum
           non-zero value at the desired precision (for example, 0.01 for a
           2-digit precision).
       :param value: value to compare with the precision's zero
       :return: True if ``value`` is considered zero
    """
    epsilon = _float_check_precision(precision_digits=precision_digits,
                                     precision_rounding=precision_rounding)
    return value == 0.0 or abs(float_round(value, precision_rounding=epsilon)) < epsilon


@overload
def float_compare(
    value1: float,
    value2: float,
    precision_digits: int,
) -> Literal[-1, 0, 1]: ...


@overload
def float_compare(
    value1: float,
    value2: float,
    precision_rounding: float,
) -> Literal[-1, 0, 1]: ...


def float_compare(
    value1: float,
    value2: float,
    precision_digits: int | None = None,
    precision_rounding: float | None = None,
) -> Literal[-1, 0, 1]:
    """Compare ``value1`` and ``value2`` after rounding them according to the
       given precision. A value is considered lower/greater than another value
       if their rounded value is different. This is not the same as having a
       non-zero difference!
       Precision must be given by ``precision_digits`` or ``precision_rounding``,
       not both!

       Example: 1.432 and 1.431 are equal at 2 digits precision,
       so this method would return 0
       However 0.006 and 0.002 are considered different (this method returns 1)
       because they respectively round to 0.01 and 0.0, even though
       0.006-0.002 = 0.004 which would be considered zero at 2 digits precision.

       Warning: ``float_is_zero(value1-value2)`` is not equivalent to
       ``float_compare(value1,value2) == 0``, as the former will round after
       computing the difference, while the latter will round before, giving
       different results for e.g. 0.006 and 0.002 at 2 digits precision.

       :param value1: first value to compare
       :param value2: second value to compare
       :param precision_digits: number of fractional digits to round to.
       :param precision_rounding: decimal number representing the minimum
           non-zero value at the desired precision (for example, 0.01 for a
           2-digit precision).
       :return: (resp.) -1, 0 or 1, if ``value1`` is (resp.) lower than,
           equal to, or greater than ``value2``, at the given precision.
    """
    rounding_factor = _float_check_precision(precision_digits=precision_digits,
                                             precision_rounding=precision_rounding)
    # equal numbers round equally, so we can skip that step
    # doing this after _float_check_precision to validate parameters first
    if value1 == value2:
        return 0
    value1 = float_round(value1, precision_rounding=rounding_factor)
    value2 = float_round(value2, precision_rounding=rounding_factor)
    delta = value1 - value2
    if float_is_zero(delta, precision_rounding=rounding_factor):
        return 0
    return -1 if delta < 0.0 else 1


@overload
def float_div(
    value1: float,
    value2: float,
    precision_digits: int,
) -> tuple[int, float]: ...


@overload
def float_div(
    value1: float,
    value2: float,
    precision_rounding: float,
) -> tuple[int, float]: ...


def float_div(
    value1: float,
    value2: float,
    precision_digits: int | None = None,
    precision_rounding: float | None = None,
) -> tuple[int, float]:
    """Return the floored division of ``value1`` by ``value2`` as the tuple
       ``(quotient, remainder)``, computed at the given precision so that the
       result is free of the IEEE-754 representation errors that affect the
       native ``int(value1 / value2)`` and ``value1 % value2`` operations.
       Both operands are rounded onto the precision grid and scaled to integers
       before dividing, so that ``value1`` rounds to ``quotient * value2 +
       remainder`` at the given precision, with ``quotient`` an integer.
       The quotient is floored, so the remainder takes the sign of ``value2``.
       Precision must be given by ``precision_digits`` or ``precision_rounding``,
       not both!

       :param value1: the dividend
       :param value2: the divisor
       :param precision_digits: number of fractional digits to round to.
       :param precision_rounding: decimal number representing the minimum
           non-zero value at the desired precision (for example, 0.01 for a
           2-digit precision).
       :return: the tuple ``(quotient, remainder)``
    """
    rounding = _float_check_precision(precision_digits=precision_digits,
                                      precision_rounding=precision_rounding)
    # snap both operands onto the precision grid and scale them to exact
    # integers, so the division carries no representation error
    scaled_value1 = builtins.round(float_round(value1, precision_rounding=rounding) / rounding)
    scaled_value2 = builtins.round(float_round(value2, precision_rounding=rounding) / rounding)
    quotient, remainder = divmod(scaled_value1, scaled_value2)
    return quotient, float_round(remainder * rounding, precision_rounding=rounding)


def float_repr(value: float, precision_digits: int) -> str:
    """Returns a string representation of a float with the
       given number of fractional digits. This should not be
       used to perform a rounding operation (this is done via
       :func:`~.float_round`), but only to produce a suitable
       string representation for a float.

       :param value: the value to represent
       :param precision_digits: number of fractional digits to include in the output
       :return: the string representation of the value
    """
    # str() can't produce a fixed number of decimals (str(0.1) == '0.1', not '0.10')
    # and switches to exponent notation for large or small values
    if float_is_zero(value, precision_digits=precision_digits):
        value = 0.0
    return "%.*f" % (precision_digits, value)


def float_split_str(value: float, precision_digits: int) -> tuple[str, str]:
    """Splits the given float 'value' in its unitary and decimal parts,
       returning each of them as a string, rounding the value using
       the provided ``precision_digits`` argument.

       The length of the string returned for decimal places will always
       be equal to ``precision_digits``, adding zeros at the end if needed.

       In case ``precision_digits`` is zero, an empty string is returned for
       the decimal places.

       Examples:
           1.432 with precision 2 => ('1', '43')
           1.49  with precision 1 => ('1', '5')
           1.1   with precision 3 => ('1', '100')
           1.12  with precision 0 => ('1', '')

       :param value: value to split.
       :param precision_digits: number of fractional digits to round to.
       :return: returns the tuple(<unitary part>, <decimal part>) of the given value
    """
    value = float_round(value, precision_digits=precision_digits)
    value_repr = float_repr(value, precision_digits)
    return tuple(value_repr.split('.')) if precision_digits else (value_repr, '')


def float_split(value: float, precision_digits: int) -> tuple[int, int]:
    """ same as float_split_str() except that it returns the unitary and decimal
        parts as integers instead of strings. In case ``precision_digits`` is zero,
        0 is always returned as decimal part.
    """
    units, cents = float_split_str(value, precision_digits)
    if not cents:
        return int(units), 0
    return int(units), int(cents)


def json_float_round(
    value: float,
    precision_digits: int,
    rounding_method: RoundingMethod = 'HALF-UP',
) -> float:
    """Not suitable for float calculations! Similar to float_repr except that it
    returns a float suitable for json dump

    This may be necessary to produce "exact" representations of rounded float
    values during serialization, such as what is done by `json.dumps()`.
    Unfortunately `json.dumps` does not allow any form of custom float representation,
    nor any custom types, everything is serialized from the basic JSON types.

    :param precision_digits: number of fractional digits to round to.
    :param rounding_method: the rounding method used, as in :func:`float_round`:
           'HALF-UP', 'HALF-DOWN', 'HALF-EVEN', 'UP' or 'DOWN'.
    :return: a rounded float value that must not be used for calculations, but
             is ready to be serialized in JSON with minimal chances of
             representation errors.
    """
    rounded_value = float_round(value, precision_digits=precision_digits, rounding_method=rounding_method)
    rounded_repr = float_repr(rounded_value, precision_digits=precision_digits)
    # As of Python 3.1, rounded_repr should be the shortest representation for our
    # rounded float, so we create a new float whose repr is expected
    # to be the same value, or a value that is semantically identical
    # and will be used in the json serialization.
    # e.g. if rounded_repr is '3.1750', the new float repr could be 3.175
    # but not 3.174999999999322452.
    # Cfr. bpo-1580: https://bugs.python.org/issue1580
    return float(rounded_repr)


_INVERTDICT = {
    1e-1: 1e+1, 1e-2: 1e+2, 1e-3: 1e+3, 1e-4: 1e+4, 1e-5: 1e+5,
    1e-6: 1e+6, 1e-7: 1e+7, 1e-8: 1e+8, 1e-9: 1e+9, 1e-10: 1e+10,
    2e-1: 5e+0, 2e-2: 5e+1, 2e-3: 5e+2, 2e-4: 5e+3, 2e-5: 5e+4,
    2e-6: 5e+5, 2e-7: 5e+6, 2e-8: 5e+7, 2e-9: 5e+8, 2e-10: 5e+9,
    5e-1: 2e+0, 5e-2: 2e+1, 5e-3: 2e+2, 5e-4: 2e+3, 5e-5: 2e+4,
    5e-6: 2e+5, 5e-7: 2e+6, 5e-8: 2e+7, 5e-9: 2e+8, 5e-10: 2e+9,
}


def float_invert(value: float) -> float:
    """Inverts a floating point number with increased accuracy.

    :param value: value to invert.
    :return: inverted float.
    """
    result = _INVERTDICT.get(value)
    if result is None:
        coefficient, exponent = f'{value:.15e}'.split('e')
        # invert exponent by changing sign, and coefficient by dividing by its square
        result = float(f'{coefficient}e{-int(exponent)}') / float(coefficient)**2
    return result

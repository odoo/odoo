from decimal import Decimal
from math import copysign

from odoo.tests.common import BaseCase, tagged
from odoo.tools import (
    convert_to_decimal,
    float_compare,
    float_div,
    float_is_zero,
    float_repr,
    float_round,
    float_split,
    float_split_str,
)
from odoo.tools.float_utils import json_float_round
from odoo.tools.float_utils import round as float_utils_round


@tagged('at_install', '-post_install')
class TestFloatPrecision(BaseCase):
    def assertRound(self, amount, expected, digits=2, method='HALF-UP', rounding=None):
        """ Assert that ``amount`` rounds to ``expected``, written with ``digits`` decimals.
        The precision is ``rounding`` when given, ``digits`` otherwise. """
        precision = {'precision_rounding': rounding} if rounding else {'precision_digits': digits}
        result = float_repr(float_round(amount, rounding_method=method, **precision), digits)
        self.assertEqual(result, expected, f"float_round({amount}, {precision}, {method!r})")

    def assertIsZero(self, amount, expected, **precision):
        self.assertEqual(float_is_zero(amount, **precision), expected, f"float_is_zero({amount}, {precision})")

    def assertCompare(self, amount1, amount2, expected, **precision):
        self.assertEqual(float_compare(amount1, amount2, **precision), expected, f"float_compare({amount1}, {amount2}, {precision})")

    def assertSplit(self, value, expected, split_fun, digits=2):
        self.assertEqual(split_fun(value, precision_digits=digits), expected, f"{split_fun.__name__}({value}, {digits})")

    def assertDiv(self, value1, value2, expected, digits=2, rounding=None):
        precision = {'precision_rounding': rounding} if rounding else {'precision_digits': digits}
        self.assertEqual(float_div(value1, value2, **precision), expected, f"float_div({value1}, {value2}, {precision})")

    def test_round_half_up(self):
        """ Ties round away from zero. """
        self.assertRound(2.674, '2.67')
        self.assertRound(2.675, '2.68')  # stored as 2.67499999999999982: the epsilon must still see a tie
        self.assertRound(-2.675, '-2.68')
        self.assertRound(-0.001, '0.00')  # rounds to zero without a negative sign
        self.assertRound(0.0049, '0.00')   # 0.0049 is closer to 0 than to 0.01, so should round down
        self.assertRound(0.005, '0.01')
        self.assertRound(-0.005, '-0.01')
        self.assertRound(0.125, '0.13')  # exact binary tie
        self.assertRound(123456789.125, '123456789.13')  # exact binary tie at a large magnitude
        self.assertRound(1.005, '1.01')  # stored as 1.00499999999999989...
        self.assertRound(1.015, '1.02')  # stored as 1.01499999999999990...
        self.assertRound(0.1 + 0.2, '0.30')  # accumulated error: 0.30000000000000004
        self.assertRound(6.6 * 0.175, '1.16')  # 6.6 * 0.175 == 1.1549999999999998
        self.assertRound(-6.6 * 0.175, '-1.16')

        # ties at 3 digits stored slightly above (2.6735) or below (357.4555) the tie
        self.assertRound(2.6735, '2.674', 3)
        self.assertRound(-2.6735, '-2.674', 3)
        self.assertRound(2.6745, '2.675', 3)
        self.assertRound(-2.6745, '-2.675', 3)
        self.assertRound(2.6744, '2.674', 3)  # not a tie
        self.assertRound(-2.6744, '-2.674', 3)
        self.assertRound(0.0004, '0.000', 3)
        self.assertRound(-0.0004, '0.000', 3)  # rounds to zero without a negative sign
        self.assertRound(357.4555, '357.456', 3)
        self.assertRound(-357.4555, '-357.456', 3)
        self.assertRound(1.0625, '1.063', 3)  # exact binary tie

        # ties at 0 digits: around zero, then from an odd (1.5) and an even (2.5) integer,
        # the cases where the tie-breaking methods disagree
        self.assertRound(0.5, '1', 0)
        self.assertRound(-0.5, '-1', 0)
        self.assertRound(1.5, '2', 0)
        self.assertRound(2.5, '3', 0)

    def test_round_half_even(self):
        """ Ties round to the closest even number. """
        self.assertRound(5.015, '5.02', method='HALF-EVEN')  # up to the even 2
        self.assertRound(5.025, '5.02', method='HALF-EVEN')  # down to the even 2
        self.assertRound(-5.015, '-5.02', method='HALF-EVEN')
        self.assertRound(-5.025, '-5.02', method='HALF-EVEN')
        self.assertRound(0.125, '0.12', method='HALF-EVEN')  # exact binary tie, down to even
        self.assertRound(0.375, '0.38', method='HALF-EVEN')  # exact binary tie, up to even

        self.assertRound(2.6735, '2.674', 3, method='HALF-EVEN')  # up to even
        self.assertRound(-2.6735, '-2.674', 3, method='HALF-EVEN')
        self.assertRound(2.6745, '2.674', 3, method='HALF-EVEN')  # down to even
        self.assertRound(-2.6745, '-2.674', 3, method='HALF-EVEN')
        self.assertRound(2.6744, '2.674', 3, method='HALF-EVEN')  # not a tie
        self.assertRound(-2.6744, '-2.674', 3, method='HALF-EVEN')
        self.assertRound(0.0004, '0.000', 3, method='HALF-EVEN')
        self.assertRound(-0.0004, '0.000', 3, method='HALF-EVEN')
        self.assertRound(357.4555, '357.456', 3, method='HALF-EVEN')
        self.assertRound(-357.4555, '-357.456', 3, method='HALF-EVEN')
        self.assertRound(1.0625, '1.062', 3, method='HALF-EVEN')  # exact binary tie, down to even

        # ties at 0 digits: 0.5 and -0.5 go to 0, 1.5 and 2.5 both go to the even 2
        self.assertRound(0.5, '0', 0, method='HALF-EVEN')
        self.assertRound(-0.5, '0', 0, method='HALF-EVEN')
        self.assertRound(1.5, '2', 0, method='HALF-EVEN')
        self.assertRound(2.5, '2', 0, method='HALF-EVEN')

    def test_round_half_down(self):
        """ Ties round towards zero. """
        # same values as HALF-UP: ties now go towards zero
        self.assertRound(2.6735, '2.673', 3, method='HALF-DOWN')
        self.assertRound(-2.6735, '-2.673', 3, method='HALF-DOWN')
        self.assertRound(2.6745, '2.674', 3, method='HALF-DOWN')
        self.assertRound(-2.6745, '-2.674', 3, method='HALF-DOWN')
        self.assertRound(2.6744, '2.674', 3, method='HALF-DOWN')
        self.assertRound(-2.6744, '-2.674', 3, method='HALF-DOWN')
        self.assertRound(0.0004, '0.000', 3, method='HALF-DOWN')
        self.assertRound(-0.0004, '0.000', 3, method='HALF-DOWN')
        self.assertRound(357.4555, '357.455', 3, method='HALF-DOWN')
        self.assertRound(-357.4555, '-357.455', 3, method='HALF-DOWN')
        self.assertRound(1.0625, '1.062', 3, method='HALF-DOWN')  # exact binary tie

        # ties at 0 digits go towards zero whatever the parity: 1.5 -> 1, 2.5 -> 2
        self.assertRound(0.5, '0', 0, method='HALF-DOWN')
        self.assertRound(-0.5, '0', 0, method='HALF-DOWN')
        self.assertRound(1.5, '1', 0, method='HALF-DOWN')
        self.assertRound(2.5, '2', 0, method='HALF-DOWN')

    def test_round_up(self):
        """ Values round away from zero. """
        # 8.175 normalizes to 8175.000000000001 at 3 digits: the noise must not round it up to 8.176
        self.assertRound(8.175, '8.175', 3, method='UP')
        self.assertRound(8.1751, '8.176', 3, method='UP')
        self.assertRound(-8.175, '-8.175', 3, method='UP')
        self.assertRound(-8.1751, '-8.176', 3, method='UP')
        self.assertRound(-6.000, '-6.000', 3, method='UP')  # a value on the grid stays unchanged
        self.assertRound(0.0001, '0.001', 3, method='UP')  # any non-zero value moves away from zero
        self.assertRound(1.8, '2', 0, method='UP')
        self.assertRound(-1.8, '-2', 0, method='UP')
        self.assertRound(0.07 * 100, '7.00', method='UP')  # 7.000000000000001: noise must not round up

    def test_round_down(self):
        """ Values round towards zero. """
        # 2.425 is stored as 2.42499999999999982: the noise must not truncate it to 2.424
        self.assertRound(2.425, '2.425', 3, method='DOWN')
        self.assertRound(2.4249, '2.424', 3, method='DOWN')
        self.assertRound(-2.425, '-2.425', 3, method='DOWN')
        self.assertRound(-2.4249, '-2.424', 3, method='DOWN')
        self.assertRound(-2.500, '-2.500', 3, method='DOWN')  # a value on the grid stays unchanged
        self.assertRound(-0.0009, '0.000', 3, method='DOWN')  # truncates to zero without a sign
        self.assertRound(1.8, '1', 0, method='DOWN')
        self.assertRound(-1.8, '-1', 0, method='DOWN')
        self.assertRound(0.57 * 100, '57.00', method='DOWN')  # 56.99999999999999: noise must not round down

    def test_round_precision_rounding(self):
        """ Rounding to unusual rounding units (e.g. coin values). """
        self.assertRound(-457.4554, '-457.45', rounding=0.05)
        self.assertRound(457.444, '457.50', rounding=0.5)
        self.assertRound(457.3, '455.00', rounding=5)  # grid steps above 1 divide instead of multiplying
        self.assertRound(457.5, '460.00', rounding=5)  # tie on a 5 grid
        self.assertRound(457.1, '456.00', rounding=3)  # a grid that is not a power of ten
        self.assertRound(2.5, '2.50', rounding=0.05, method='DOWN')  # a value on the grid stays unchanged
        self.assertRound(-2.5, '-2.50', rounding=0.05, method='DOWN')
        self.assertRound(1.13, '1.25', rounding=0.25)  # 0.25 is not in float_invert's table of exact inverses
        self.assertRound(1500, '2000.00', rounding=1000)  # cash rounding to thousands
        self.assertRound(1499.99, '1000.00', rounding=1000)

        # tie on a 0.05 grid (48.5 steps) for each tie-breaking method
        self.assertRound(2.425, '2.45', rounding=0.05)
        self.assertRound(2.425, '2.40', rounding=0.05, method='HALF-DOWN')
        self.assertRound(2.425, '2.40', rounding=0.05, method='HALF-EVEN')
        self.assertRound(2.425, '2.45', rounding=0.05, method='UP')
        self.assertRound(-2.425, '-2.45', rounding=0.05)
        self.assertRound(-2.425, '-2.40', rounding=0.05, method='HALF-DOWN')
        self.assertRound(-2.425, '-2.40', rounding=0.05, method='HALF-EVEN')
        self.assertRound(-2.425, '-2.45', rounding=0.05, method='UP')
        self.assertRound(-2.425, '-2.40', rounding=0.05, method='DOWN')

    def test_round_extended_range(self):
        """ Ties and near-ties round correctly at every magnitude (bug #882036). """
        fractions = [.015, .01499, .675, .67499, .4555, .4555, .45555]
        expecteds = ['.02', '.01', '.68', '.67', '.46', '.456', '.4556']
        precisions = [2, 2, 2, 2, 2, 3, 4]
        # integer parts whose stored value lands closest to flipping the rounding (furthest below a tie,
        # or a near-tie closest to it, relative to the epsilon) for at least one fraction, sign and magnitude;
        # the other integer parts below 10000 add no case closer to failing
        integer_parts = (
            97, 194, 291, 388, 485, 582, 873, 1067, 1164, 1358,
            1649, 2134, 3298, 3395, 5335, 5432, 8245, 8439, 8633, 9991,
        )
        for magnitude in range(7):
            for frac, exp, prec in zip(fractions, expecteds, precisions):
                for x in integer_parts:
                    n = x * 10 ** magnitude
                    self.assertRound(n + frac, f'{n}{exp}', prec)
                    self.assertRound(-(n + frac), f'-{n}{exp}', prec)

    def test_repr(self):
        self.assertEqual(float_repr(-0.0, 2), '0.00')  # no negative zero

    def test_is_zero(self):
        self.assertIsZero(0.01, False, precision_rounding=0.01)  # the smallest non-zero value
        self.assertIsZero(-0.01, False, precision_rounding=0.01)
        self.assertIsZero(0.0046, True, precision_rounding=0.01)
        self.assertIsZero(-0.0046, True, precision_rounding=0.01)
        self.assertIsZero(0.0049999, True, precision_rounding=0.01)  # just below the tie
        self.assertIsZero(0.005, False, precision_rounding=0.01)  # the tie rounds away from zero
        self.assertIsZero(-0.005, False, precision_rounding=0.01)
        self.assertIsZero(2.68 - 2.675, False, precision_rounding=0.01)  # 0.005 -> rounds to 0.01
        self.assertIsZero(2.68 - 2.676, True, precision_rounding=0.01)  # 0.004 -> rounds to 0.0
        self.assertIsZero(2.676 - 2.68, True, precision_rounding=0.01)  # -0.004 -> rounds to -0.0
        self.assertIsZero(2.675 - 2.68, False, precision_rounding=0.01)  # -0.005 -> rounds to -0.01

        # below and at the tie with precision_digits instead of precision_rounding
        self.assertIsZero(0.0002, True, precision_digits=3)
        self.assertIsZero(-0.0002, True, precision_digits=3)
        self.assertIsZero(0.0005, False, precision_digits=3)
        self.assertIsZero(-0.0005, False, precision_digits=3)
        self.assertIsZero(0.4, True, precision_digits=0)
        self.assertIsZero(0.5, False, precision_digits=0)  # the tie rounds to 1

    def test_compare(self):
        self.assertCompare(0.001, 0.001, 0, precision_rounding=0.01)  # equal values skip the rounding
        self.assertCompare(0.001, 0.002, 0, precision_rounding=0.01)  # both round to 0
        self.assertCompare(-0.001, -0.002, 0, precision_rounding=0.01)
        self.assertCompare(2.675, 2.68, 0, precision_rounding=0.01)  # different values, equal once rounded
        self.assertCompare(2.676, 2.68, 0, precision_rounding=0.01)
        self.assertCompare(-2.676, -2.68, 0, precision_rounding=0.01)
        self.assertCompare(2.674, 2.68, -1, precision_rounding=0.01)  # 2.67 < 2.68
        self.assertCompare(-2.674, -2.68, 1, precision_rounding=0.01)
        self.assertCompare(3, 2.68, 1, precision_rounding=0.01)  # int operand
        self.assertCompare(-3, -2.68, -1, precision_rounding=0.01)
        self.assertCompare(0.01, 0, 1, precision_rounding=0.01)
        self.assertCompare(-0.01, 0, -1, precision_rounding=0.01)
        self.assertCompare(0.005, 0, 1, precision_rounding=0.01)  # the tie rounds to 0.01
        self.assertCompare(0.0049, 0, 0, precision_rounding=0.01)
        self.assertCompare(1.005, 1.01, 0, precision_rounding=0.01)  # 1.005 is stored below the tie
        self.assertCompare(2.675, 2.674999999, 1, precision_rounding=0.01)  # the two sides of a tie

        # same cases with precision_digits: around zero, and ties at a larger magnitude
        self.assertCompare(0.0003, 0.0004, 0, precision_digits=3)
        self.assertCompare(-0.0003, -0.0004, 0, precision_digits=3)
        self.assertCompare(0.0002, 0.0005, -1, precision_digits=3)
        self.assertCompare(-0.0002, -0.0005, 1, precision_digits=3)
        self.assertCompare(0.0009, 0.0004, 1, precision_digits=3)
        self.assertCompare(-0.0009, -0.0004, -1, precision_digits=3)
        self.assertCompare(557.4555, 557.4556, 0, precision_digits=3)
        self.assertCompare(-557.4555, -557.4556, 0, precision_digits=3)
        self.assertCompare(657.4444, 657.445, -1, precision_digits=3)
        self.assertCompare(-657.4444, -657.445, 1, precision_digits=3)

    def test_split(self):
        self.assertSplit(2.674, ('2', '67'), float_split_str)
        self.assertSplit(2.675, ('2', '68'), float_split_str)
        self.assertSplit(-2.675, ('-2', '68'), float_split_str)
        self.assertSplit(0.001, ('0', '00'), float_split_str)
        self.assertSplit(-0.001, ('0', '00'), float_split_str)
        self.assertSplit(42, ('42', '00'), float_split_str)  # int input, decimals padded
        self.assertSplit(0.1, ('0', '10'), float_split_str)
        self.assertSplit(-0.4, ('-0', '40'), float_split_str)  # the sign stays on the units
        self.assertSplit(13.0, ('13', ''), float_split_str, digits=0)  # no decimal part at 0 digits

        # float_split only converts float_split_str's parts to int
        self.assertSplit(2.675, (2, 68), float_split)
        self.assertSplit(-2.675, (-2, 68), float_split)
        self.assertSplit(-0.001, (0, 0), float_split)
        self.assertSplit(13.0, (13, 0), float_split, digits=0)

    def test_div(self):
        """ Test floored division at a given precision. """
        # exact multiples where the naive operators give a wrong result:
        # ``value1 % value2`` leaves a spurious remainder while
        # ``int(value1 / value2)`` truncates the quotient too low
        self.assertDiv(50.4, 16.8, (3, 0.0))  # 50.4 % 16.8 == 16.799999999999997
        self.assertDiv(0.3, 0.1, (3, 0.0))  # int(0.3 / 0.1) == 2
        self.assertDiv(7.35, 1.05, (7, 0.0))  # int(7.35 / 1.05) == 6
        self.assertDiv(0.1 + 0.2, 0.1, (3, 0.0))  # 0.1 + 0.2 == 0.30000000000000004

        # genuine, non-zero remainders are reported at the given precision
        self.assertDiv(50.5, 16.8, (3, 0.1))
        self.assertDiv(0.25, 0.1, (2, 0.05))
        self.assertDiv(0.07, 0.1, (0, 0.07))  # divisor greater than the dividend

        # negative dividends floor towards minus infinity
        self.assertDiv(-0.3, 0.1, (-3, 0.0))
        self.assertDiv(-50.5, 16.8, (-4, 16.7))

        # negative divisors floor too, so the remainder takes the divisor's sign
        self.assertDiv(7, -2, (-4, -1.0))
        with self.assertRaises(ZeroDivisionError):
            float_div(1, 0.001, precision_digits=2)  # the divisor rounds to 0

        # precision given as a rounding step instead of a number of digits
        self.assertDiv(1.0, 0.05, (20, 0.0), rounding=0.05)
        self.assertDiv(4.35, 0.05, (87, 0.0), rounding=0.05)

        # operands are snapped onto the precision grid before dividing: at a 0.1
        # step 0.95 and 2.55 round up to 1.0 and 2.6, holding 10 and 26 tenths.
        # int(0.95 / 0.1) == 9 and int(2.55 / 0.1) == 25, and rounding the native
        # remainder (0.95 % 0.1 == 0.0499...) would also wrongly report 9 and 25
        self.assertDiv(0.95, 0.1, (10, 0.0), rounding=0.1)
        self.assertDiv(2.55, 0.1, (26, 0.0), rounding=0.1)

    def test_json_float_round(self):
        """ Test rounding to a float whose repr is the rounded value. """
        self.assertEqual(repr(json_float_round(2.675, 2)), '2.68')
        self.assertEqual(repr(json_float_round(2.679, 2, rounding_method='DOWN')), '2.67')
        self.assertEqual(repr(json_float_round(0.125, 2, rounding_method='HALF-EVEN')), '0.12')

    def test_round_helper(self):
        """ Test the half-away-from-zero round helper. """
        self.assertEqual(float_utils_round(2.5), 3.0)
        self.assertEqual(float_utils_round(-2.5), -3.0)
        self.assertIsInstance(float_utils_round(2.4), float)
        # the sign of zero is kept
        self.assertEqual(copysign(1, float_utils_round(-0.4)), -1)

    def test_convert_to_decimal(self):
        # Compare str() as Decimal equality ignores the exponent: Decimal('1.00') == Decimal('1').
        cases = [
            # (value, digits, expected)
            # no digits: converted as is, falsy values give 0
            (None, None, '0'),
            (False, None, '0'),
            ('', None, '0'),
            (3, None, '3'),
            (0.1, None, '0.1'),  # shortest repr, not the binary expansion
            ('1.25', None, '1.25'),
            (Decimal('1.230'), None, '1.230'),
            # digits: rounded half-up, padded to `digits` decimals
            (None, 2, '0.00'),
            (1, 2, '1.00'),
            (2.674, 2, '2.67'),
            (2.675, 2, '2.68'),
            (-2.675, 2, '-2.68'),
            (1.5, 0, '2'),
            (1.5, False, '2'),  # digits=(16, False) means 0 decimals
            # same number: float noise is absorbed, str and Decimal are rounded as given
            (0.015 * 11, 2, '0.17'),  # 0.16499999999999998
            (0.16499999999999998, 2, '0.17'),
            ('0.16499999999999998', 2, '0.16'),
            (Decimal('0.16499999999999998'), 2, '0.16'),
            # float with digits beyond its precision: noise kept
            (0.015 * 11, 17, '0.16499999999999998'),
            (0.1, 20, '0.10000000000000000555'),
            # large float: rounded without float arithmetic
            (123456789012345.675, 2, '123456789012345.67'),
            (1e20, 2, '100000000000000000000.00'),
        ]
        for value, digits, expected in cases:
            with self.subTest(value=value, digits=digits):
                result = convert_to_decimal(value, digits)
                self.assertIsInstance(result, Decimal)
                self.assertEqual(str(result), expected)

    def test_invalid_precision(self):
        """ verify that invalid parameters are forbidden """
        # every kind of invalid precision is checked on float_round; float_is_zero and
        # float_compare only need to prove that they validate it too
        with self.assertRaises(AssertionError):
            float_is_zero(0.01, precision_digits=3, precision_rounding=0.01)

        with self.assertRaises(AssertionError):
            # equal values: the precision must be validated before the equal-values shortcut
            float_compare(1.0, 1.0, precision_rounding=0.0)

        with self.assertRaises(AssertionError):
            float_round(0.01, precision_digits=3, precision_rounding=0.01)

        with self.assertRaises(AssertionError):
            float_round(-1.0, precision_digits=0, precision_rounding=0.1)

        with self.assertRaises(AssertionError):
            float_round(1.25, precision_rounding=0.0)

        with self.assertRaises(AssertionError):
            float_round(1.25, precision_rounding=-0.1)

        with self.assertRaises(AssertionError):
            float_round(1.25, precision_digits=-1)

        with self.assertRaises(AssertionError):
            float_round(1.25, precision_digits=0.5)

        # an integral float is a valid number of digits, unlike 0.5 above
        self.assertEqual(float_round(1.234, precision_digits=2.0), 1.23)

        with self.assertRaises(ValueError):
            float_round(1.25, precision_digits=2, rounding_method='HALF')

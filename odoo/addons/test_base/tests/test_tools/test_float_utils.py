# Part of Odoo. See LICENSE file for full copyright and licensing details.

from math import copysign, log10

from odoo.tests.common import TransactionCase, tagged
from odoo.tools import (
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
class TestFloatPrecision(TransactionCase):
    """ Tests on float precision. """

    def test_rounding_02(self):
        """ Test rounding methods with 2 digits. """
        def try_round(amount, expected, digits=2, method='HALF-UP'):
            value = float_round(amount, precision_digits=digits, rounding_method=method)
            result = float_repr(value, precision_digits=digits)
            self.assertEqual(result, expected, 'Rounding error: got %s, expected %s' % (result, expected))

        try_round(2.674, '2.67')
        try_round(2.675, '2.68')   # in Python 2.7.2, round(2.675,2) gives 2.67
        try_round(-2.675, '-2.68')  # in Python 2.7.2, round(2.675,2) gives 2.67
        try_round(-0.001, '0.00')
        try_round(0.0049, '0.00')   # 0.0049 is closer to 0 than to 0.01, so should round down
        try_round(0.005, '0.01')   # the rule is to round half away from zero
        try_round(-0.005, '-0.01')  # the rule is to round half away from zero
        try_round(0.125, '0.13')  # exact binary tie
        try_round(123456789.125, '123456789.13')  # exact binary tie at a large magnitude
        try_round(1.005, '1.01')  # stored as 1.00499999999999989...
        try_round(1.015, '1.02')  # stored as 1.01499999999999990...
        try_round(0.1 + 0.2, '0.30')  # accumulated error: 0.30000000000000004
        try_round(0.07 * 100, '7.00', method='UP')  # 7.000000000000001: noise must not round up
        try_round(0.57 * 100, '57.00', method='DOWN')  # 56.99999999999999: noise must not round down
        try_round(6.6 * 0.175, '1.16')  # 6.6 * 0.175 is rounded to 1.15 with epsilon = 53
        try_round(-6.6 * 0.175, '-1.16')
        try_round(5.015, '5.02', method='HALF-EVEN')
        try_round(5.025, '5.02', method='HALF-EVEN')
        try_round(-5.015, '-5.02', method='HALF-EVEN')
        try_round(-5.025, '-5.02', method='HALF-EVEN')
        try_round(0.125, '0.12', method='HALF-EVEN')  # exact binary tie, down to even
        try_round(0.375, '0.38', method='HALF-EVEN')  # exact binary tie, up to even

        def try_zero(amount, expected):
            self.assertEqual(float_is_zero(amount, precision_rounding=0.01), expected,
                             "Rounding error: %s should be zero!" % amount)

        try_zero(0.01, False)
        try_zero(-0.01, False)
        try_zero(0.0046, True)
        try_zero(-0.0046, True)
        try_zero(0.0049999, True)  # just below the tie
        try_zero(0.005, False)  # the tie rounds away from zero
        try_zero(-0.005, False)
        try_zero(2.68 - 2.675, False)  # 2.68 - 2.675 = 0.005 -> rounds to 0.01
        try_zero(2.68 - 2.676, True)  # 2.68 - 2.675 = 0.004 -> rounds to 0.0
        try_zero(2.676 - 2.68, True)  # 2.675 - 2.68 = -0.004 -> rounds to -0.0
        try_zero(2.675 - 2.68, False)  # 2.675 - 2.68 = -0.005 -> rounds to -0.01

        def try_compare(amount1, amount2, expected):
            self.assertEqual(float_compare(amount1, amount2, precision_rounding=0.01), expected,
                             "Rounding error, compare_amounts(%s,%s) should be %s" % (amount1, amount2, expected))

        try_compare(0.001, 0.001, 0)
        try_compare(0.001, 0.002, 0)
        try_compare(-0.001, -0.002, 0)
        try_compare(2.675, 2.68, 0)
        try_compare(2.676, 2.68, 0)
        try_compare(-2.676, -2.68, 0)
        try_compare(2.674, 2.68, -1)
        try_compare(-2.674, -2.68, 1)
        try_compare(3, 2.68, 1)
        try_compare(-3, -2.68, -1)
        try_compare(0.01, 0, 1)
        try_compare(-0.01, 0, -1)
        try_compare(0.005, 0, 1)  # the tie rounds to 0.01
        try_compare(0.0049, 0, 0)
        try_compare(1.005, 1.01, 0)  # 1.005 is stored below the tie
        try_compare(2.675, 2.674999999, 1)  # the two sides of a tie

        self.assertEqual(float_repr(-0.0, 2), '0.00')  # no negative zero

    def test_rounding_03(self):
        """ Test rounding methods with 3 digits. """

        def try_round(amount, expected, digits=3, method='HALF-UP'):
            value = float_round(amount, precision_digits=digits, rounding_method=method)
            result = float_repr(value, precision_digits=digits)
            self.assertEqual(result, expected, 'Rounding error: got %s, expected %s' % (result, expected))

        try_round(2.6735, '2.674')  # Tie rounds away from 0
        try_round(-2.6735, '-2.674')  # Tie rounds away from 0
        try_round(2.6745, '2.675')  # Tie rounds away from 0
        try_round(-2.6745, '-2.675')  # Tie rounds away from 0
        try_round(2.6744, '2.674')
        try_round(-2.6744, '-2.674')
        try_round(0.0004, '0.000')
        try_round(-0.0004, '0.000')
        try_round(357.4555, '357.456')
        try_round(-357.4555, '-357.456')
        try_round(1.0625, '1.063')  # exact binary tie

        # Try some rounding value with rounding method HALF-DOWN instead of HALF-UP
        try_round(2.6735, '2.673', method='HALF-DOWN')  # Tie rounds towards 0
        try_round(-2.6735, '-2.673', method='HALF-DOWN')  # Tie rounds towards 0
        try_round(2.6745, '2.674', method='HALF-DOWN')  # Tie rounds towards 0
        try_round(-2.6745, '-2.674', method='HALF-DOWN')  # Tie rounds towards 0
        try_round(2.6744, '2.674', method='HALF-DOWN')
        try_round(-2.6744, '-2.674', method='HALF-DOWN')
        try_round(0.0004, '0.000', method='HALF-DOWN')
        try_round(-0.0004, '0.000', method='HALF-DOWN')
        try_round(357.4555, '357.455', method='HALF-DOWN')
        try_round(-357.4555, '-357.455', method='HALF-DOWN')
        try_round(1.0625, '1.062', method='HALF-DOWN')  # exact binary tie

        # Try some rounding value with rounding method HALF-EVEN instead of HALF-UP
        try_round(2.6735, '2.674', method='HALF-EVEN')  # Tie rounds to the closest even number (i.e. up here)
        try_round(-2.6735, '-2.674', method='HALF-EVEN')  # Tie rounds to the closest even number (i.e. up here)
        try_round(2.6745, '2.674', method='HALF-EVEN')  # Tie rounds to the closest even number (i.e. down here)
        try_round(-2.6745, '-2.674', method='HALF-EVEN')  # Tie rounds to the closest even number (i.e. down here)
        try_round(2.6744, '2.674', method='HALF-EVEN')
        try_round(-2.6744, '-2.674', method='HALF-EVEN')
        try_round(0.0004, '0.000', method='HALF-EVEN')
        try_round(-0.0004, '0.000', method='HALF-EVEN')
        try_round(357.4555, '357.456', method='HALF-EVEN')
        try_round(-357.4555, '-357.456', method='HALF-EVEN')
        try_round(1.0625, '1.062', method='HALF-EVEN')  # exact binary tie, down to even

        # Try some rounding value with rounding method UP instead of HALF-UP
        # We use 8.175 because when normalizing 8.175 with precision_digits=3 it gives
        # us 8175,0000000001234 as value, and if not handle correctly the rounding UP
        # value will be incorrect (should be 8,175 and not 8,176)
        try_round(8.175, '8.175', method='UP')
        try_round(8.1751, '8.176', method='UP')
        try_round(-8.175, '-8.175', method='UP')
        try_round(-8.1751, '-8.176', method='UP')
        try_round(-6.000, '-6.000', method='UP')
        try_round(1.8, '2', 0, method='UP')
        try_round(-1.8, '-2', 0, method='UP')
        try_round(0.0001, '0.001', method='UP')  # any non-zero value moves away from zero

        # Try some rounding value with rounding method DOWN instead of HALF-UP
        # We use 2.425 because when normalizing 2.425 with precision_digits=3 it gives
        # us 2424.9999999999995 as value, and if not handle correctly the rounding DOWN
        # value will be incorrect (should be 2.425 and not 2.424)
        try_round(2.425, '2.425', method='DOWN')
        try_round(2.4249, '2.424', method='DOWN')
        try_round(-2.425, '-2.425', method='DOWN')
        try_round(-2.4249, '-2.424', method='DOWN')
        try_round(-2.500, '-2.500', method='DOWN')
        try_round(1.8, '1', 0, method='DOWN')
        try_round(-1.8, '-1', 0, method='DOWN')
        try_round(-0.0009, '0.000', method='DOWN')  # truncates to zero without a sign

        # ties at 0 digits for each tie-breaking method
        for method, expected in (
            ('HALF-UP', ['1', '-1', '2', '3']),
            ('HALF-EVEN', ['0', '0', '2', '2']),
            ('HALF-DOWN', ['0', '0', '1', '2']),
        ):
            for amount, exp in zip([0.5, -0.5, 1.5, 2.5], expected):
                try_round(amount, exp, 0, method=method)

        # Extended float range test, inspired by Cloves Almeida's test on bug #882036.
        fractions = [.0, .015, .01499, .675, .67499, .4555, .4555, .45555]
        expecteds = ['.00', '.02', '.01', '.68', '.67', '.46', '.456', '.4556']
        precisions = [2, 2, 2, 2, 2, 2, 3, 4]
        # Note: max precision for double floats is 53 bits of precision or
        # 17 significant decimal digits
        for magnitude in range(7):
            for frac, exp, prec in zip(fractions, expecteds, precisions):
                for sign in [-1, 1]:
                    for x in range(0, 10000, 97):
                        n = x * 10 ** magnitude
                        f = sign * (n + frac)
                        f_exp = ('-' if f != 0 and sign == -1 else '') + str(n) + exp
                        try_round(f, f_exp, digits=prec)

        def try_zero(amount, expected):
            self.assertEqual(float_is_zero(amount, precision_digits=3), expected,
                             "Rounding error: %s should be zero!" % amount)

        try_zero(0.0002, True)
        try_zero(-0.0002, True)
        try_zero(0.0005, False)
        try_zero(-0.0005, False)
        self.assertTrue(float_is_zero(0.4, precision_digits=0))
        self.assertFalse(float_is_zero(0.5, precision_digits=0))  # the tie rounds to 1

        def try_compare(amount1, amount2, expected):
            self.assertEqual(float_compare(amount1, amount2, precision_digits=3), expected,
                             "Rounding error, compare_amounts(%s,%s) should be %s" % (amount1, amount2, expected))

        try_compare(0.0003, 0.0004, 0)
        try_compare(-0.0003, -0.0004, 0)
        try_compare(0.0002, 0.0005, -1)
        try_compare(-0.0002, -0.0005, 1)
        try_compare(0.0009, 0.0004, 1)
        try_compare(-0.0009, -0.0004, -1)
        try_compare(557.4555, 557.4556, 0)
        try_compare(-557.4555, -557.4556, 0)
        try_compare(657.4444, 657.445, -1)
        try_compare(-657.4444, -657.445, 1)

        # Rounding to unusual rounding units (e.g. coin values)
        def try_round(amount, expected, precision_rounding=None, method='HALF-UP'):  # pylint: disable=function-redefined
            value = float_round(amount, precision_rounding=precision_rounding, rounding_method=method)
            result = float_repr(value, precision_digits=2)
            self.assertEqual(result, expected, 'Rounding error: got %s, expected %s' % (result, expected))

        try_round(-457.4554, '-457.45', precision_rounding=0.05)
        try_round(457.444, '457.50', precision_rounding=0.5)
        try_round(457.3, '455.00', precision_rounding=5)
        try_round(457.5, '460.00', precision_rounding=5)
        try_round(457.1, '456.00', precision_rounding=3)
        try_round(2.5, '2.50', precision_rounding=0.05, method='DOWN')
        try_round(-2.5, '-2.50', precision_rounding=0.05, method='DOWN')
        # 0.25 is not in float_invert's table of exact inverses
        try_round(1.13, '1.25', precision_rounding=0.25)
        # tie on a 0.05 grid (48.5 steps) for each tie-breaking method
        try_round(2.425, '2.45', precision_rounding=0.05)
        try_round(2.425, '2.40', precision_rounding=0.05, method='HALF-DOWN')
        try_round(2.425, '2.40', precision_rounding=0.05, method='HALF-EVEN')
        try_round(2.425, '2.45', precision_rounding=0.05, method='UP')
        try_round(-2.425, '-2.45', precision_rounding=0.05)
        try_round(-2.425, '-2.40', precision_rounding=0.05, method='HALF-DOWN')
        try_round(-2.425, '-2.40', precision_rounding=0.05, method='HALF-EVEN')
        try_round(-2.425, '-2.45', precision_rounding=0.05, method='UP')
        try_round(-2.425, '-2.40', precision_rounding=0.05, method='DOWN')
        try_round(1500, '2000.00', precision_rounding=1000)
        try_round(1499.99, '1000.00', precision_rounding=1000)

    def test_float_split_05(self):
        """ Test split method with 2 digits. """
        def try_split(value, expected, split_fun, rounding=None):
            digits = max(0, -int(log10(0.01))) if rounding is None else rounding
            result = split_fun(value, precision_digits=digits)
            self.assertEqual(result, expected, 'Split error: got %s, expected %s' % (result, expected))

        try_split(2.674, ('2', '67'), float_split_str)
        try_split(2.675, ('2', '68'), float_split_str)   # in Python 2.7.2, round(2.675,2) gives 2.67
        try_split(-2.675, ('-2', '68'), float_split_str)  # in Python 2.7.2, round(2.675,2) gives 2.67
        try_split(0.001, ('0', '00'), float_split_str)
        try_split(-0.001, ('0', '00'), float_split_str)
        try_split(42, ('42', '00'), float_split_str)
        try_split(0.1, ('0', '10'), float_split_str)
        try_split(-0.4, ('-0', '40'), float_split_str)  # the sign stays on the units
        try_split(13.0, ('13', ''), float_split_str, rounding=0)

        try_split(2.675, (2, 68), float_split)   # in Python 2.7.2, round(2.675,2) gives 2.67
        try_split(-2.675, (-2, 68), float_split)  # in Python 2.7.2, round(2.675,2) gives 2.67
        try_split(-0.001, (0, 0), float_split)
        try_split(13.0, (13, 0), float_split, rounding=0)

    def test_float_div_06(self):
        """ Test euclidean division at a given precision. """
        def try_div(value1, value2, expected, digits=2, rounding=None):
            kwargs = {'precision_rounding': rounding} if rounding else {'precision_digits': digits}
            result = float_div(value1, value2, **kwargs)
            self.assertEqual(result, expected, 'Div error: got %s, expected %s' % (result, expected))

        # exact multiples where the naive operators give a wrong result:
        # ``value1 % value2`` leaves a spurious remainder while
        # ``int(value1 / value2)`` truncates the quotient too low
        try_div(50.4, 16.8, (3, 0.0))  # 50.4 % 16.8 == 16.799999999999997
        try_div(0.3, 0.1, (3, 0.0))  # int(0.3 / 0.1) == 2
        try_div(7.35, 1.05, (7, 0.0))  # int(7.35 / 1.05) == 6
        try_div(0.1 + 0.2, 0.1, (3, 0.0))  # 0.1 + 0.2 == 0.30000000000000004

        # genuine, non-zero remainders are reported at the given precision
        try_div(50.5, 16.8, (3, 0.1))
        try_div(0.25, 0.1, (2, 0.05))
        try_div(0.07, 0.1, (0, 0.07))  # divisor greater than the dividend

        # negative dividends floor towards minus infinity
        try_div(-0.3, 0.1, (-3, 0.0))
        try_div(-50.5, 16.8, (-4, 16.7))

        # negative divisors floor too, so the remainder takes the divisor's sign
        try_div(7, -2, (-4, -1.0))
        with self.assertRaises(ZeroDivisionError):
            float_div(1, 0.001, precision_digits=2)  # the divisor rounds to 0

        # precision given as a rounding step instead of a number of digits
        try_div(1.0, 0.05, (20, 0.0), rounding=0.05)
        try_div(4.35, 0.05, (87, 0.0), rounding=0.05)

        # operands are snapped onto the precision grid before dividing: at a 0.1
        # step 0.95 and 2.55 round up to 1.0 and 2.6, holding 10 and 26 tenths.
        # int(0.95 / 0.1) == 9 and int(2.55 / 0.1) == 25, and rounding the native
        # remainder (0.95 % 0.1 == 0.0499...) would also wrongly report 9 and 25
        try_div(0.95, 0.1, (10, 0.0), rounding=0.1)
        try_div(2.55, 0.1, (26, 0.0), rounding=0.1)

    def test_json_float_round_07(self):
        """ Test rounding to a float whose repr is the rounded value. """
        self.assertEqual(repr(json_float_round(2.675, 2)), '2.68')
        self.assertEqual(repr(json_float_round(2.679, 2, rounding_method='DOWN')), '2.67')
        self.assertEqual(repr(json_float_round(0.125, 2, rounding_method='HALF-EVEN')), '0.12')

    def test_round_08(self):
        """ Test the half-away-from-zero round helper. """
        self.assertEqual(float_utils_round(2.5), 3.0)
        self.assertEqual(float_utils_round(-2.5), -3.0)
        self.assertIsInstance(float_utils_round(2.4), float)
        # the sign of zero is kept
        self.assertEqual(copysign(1, float_utils_round(-0.4)), -1)

    def test_rounding_invalid(self):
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

        with self.assertRaises(ValueError):
            float_round(1.25, precision_digits=2, rounding_method='HALF')

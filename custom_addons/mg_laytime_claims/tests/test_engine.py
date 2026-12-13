"""Independent contract examples; also runnable without an Odoo database.

Use Odoo19's actual lightweight case adapter inside the native runner;
standalone execution uses Python unittest. ORM workflows use TransactionCase.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import importlib.util
from pathlib import Path
import sys
import unittest

try:
    from odoo.tests.case import TestCase as EngineCase
    from odoo.addons.mg_laytime_claims.models.engine import Calendar, ExceptionPeriod, Operation, calculate, CalculationError
except ModuleNotFoundError:
    EngineCase = unittest.TestCase
    spec = importlib.util.spec_from_file_location('mg_sp08_counting_engine', Path(__file__).parents[1] / 'models/engine.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    Calendar, ExceptionPeriod, Operation, calculate, CalculationError = (
        getattr(module, name) for name in ('Calendar', 'ExceptionPeriod', 'Operation', 'calculate', 'CalculationError'))


def utc(day=1, hour=0, month=11):
    return datetime(2026, month, day, hour, tzinfo=timezone.utc)


class TestLaytimeEngine(EngineCase):
    test_tags = {'standard', 'post_install'}
    test_module = 'mg_laytime_claims'

    def count(self, operations, allowances, **extra):
        values = {'demurrage_rate': '2400', 'despatch_rate': '1200',
            'demurrage_calendar': False, 'exception_mode': 'override', 'despatch_basis': 'working'}
        values.update(extra)
        return calculate(operations, allowances, **values)

    def test_continuous_allowance_and_demurrage_are_not_accounting_profit(self):
        result = self.count([Operation(utc(), utc(hour=12), 'A', 'Reviewed SOF 1')], {'A': 10 * 3600})
        self.assertEqual(result['demurrage_amount'], Decimal('200'))
        self.assertEqual(result['despatch_amount'], 0)
        self.assertEqual(result['pools']['A']['demurrage_seconds'], 2 * 3600)
        self.assertEqual([row['phase'] for row in result['atoms']], ['laytime', 'demurrage'])

    def test_weather_exclusion_counts_only_under_its_contract_clause(self):
        weather = ExceptionPeriod(utc(hour=4), utc(hour=6), 0, 'CP clause12 weather', applies='laytime')
        result = self.count([Operation(utc(), utc(hour=12), 'A', 'Reviewed SOF 2', exceptions=(weather,))], {'A': 10 * 3600})
        self.assertEqual(result['demurrage_amount'], 0)
        self.assertEqual(result['pools']['A']['laytime_seconds'], 10 * 3600)
        self.assertTrue(any(row['factor_bp'] == 0 and row['rules'] == ['CP clause12 weather'] for row in result['atoms']))

    def test_laytime_weather_does_not_implicitly_stop_demurrage(self):
        weather = ExceptionPeriod(utc(hour=6), utc(hour=10), 0, 'Laytime-only weather', applies='laytime')
        result = self.count([Operation(utc(), utc(hour=12), 'A', 'Reviewed SOF 3', exceptions=(weather,))], {'A': 4 * 3600})
        self.assertEqual(result['demurrage_amount'], Decimal('800'))

    def test_explicit_demurrage_exception_stops_its_exact_period(self):
        excluded = ExceptionPeriod(utc(hour=6), utc(hour=8), 0, 'Agreed off-count period', applies='both')
        result = self.count([Operation(utc(), utc(hour=12), 'A', 'Reviewed SOF 4', exceptions=(excluded,))], {'A': 4 * 3600})
        self.assertEqual(result['demurrage_amount'], Decimal('600'))

    def test_partial_counting_splits_the_actual_expiry_boundary(self):
        half = ExceptionPeriod(utc(), utc(hour=6), 5000, 'Half-time contractual handling', applies='laytime')
        result = self.count([Operation(utc(), utc(hour=6), 'A', 'Reviewed SOF 5', exceptions=(half,))], {'A': 2 * 3600})
        self.assertEqual(result['demurrage_amount'], Decimal('200'))
        self.assertEqual(result['pools']['A']['laytime_seconds'], 2 * 3600)
        self.assertEqual(result['atoms'][0]['end'], utc(hour=4).isoformat())

    def test_reversible_pool_differs_from_independent_port_allowances(self):
        reversible = [Operation(utc(), utc(hour=4), 'R', 'Port A'), Operation(utc(day=2), utc(day=2, hour=8), 'R', 'Port B')]
        result = self.count(reversible, {'R': 12 * 3600})
        self.assertEqual(result['demurrage_amount'], 0)
        independent = [Operation(utc(), utc(hour=4), 'A', 'Port A'), Operation(utc(day=2), utc(day=2, hour=8), 'B', 'Port B')]
        result = self.count(independent, {'A': 6 * 3600, 'B': 6 * 3600})
        self.assertEqual(result['demurrage_amount'], Decimal('200'))
        self.assertEqual(result['despatch_amount'], Decimal('100'))

    def test_all_time_saved_includes_weekend_only_with_complete_horizon(self):
        calendar = Calendar('UTC', tuple((day, 8 * 60, 17 * 60) for day in range(5)))
        # Friday17:00 to Monday10:00 =65 elapsed hours, versus2 working hours.
        operation = Operation(utc(day=6, hour=16), utc(day=6, hour=17), 'A', 'Friday completion', calendar=calendar)
        working = self.count([operation], {'A': 3 * 3600})
        self.assertEqual(working['despatch_amount'], Decimal('100'))
        all_time = self.count([operation], {'A': 3 * 3600}, despatch_basis='all', expiry_horizons={'A': utc(day=9, hour=12)})
        self.assertEqual(all_time['despatch_amount'], Decimal('3250'))
        self.assertEqual(all_time['pools']['A']['notional_expiry_at'], utc(day=9, hour=10).isoformat())
        self.assertEqual(sum(row['counted_seconds'] for row in all_time['notional_atoms']), 2 * 3600)
        self.assertEqual(sum(row['raw_seconds'] for row in all_time['notional_atoms']), 65 * 3600)
        with self.assertRaises(CalculationError):
            self.count([operation], {'A': 3 * 3600}, despatch_basis='all')

    def test_calendar_uses_real_elapsed_utc_through_dst(self):
        calendar = Calendar('America/New_York', ((6, 60, 240),))
        start = datetime(2026, 3, 8, 6, tzinfo=timezone.utc)
        end = datetime(2026, 3, 8, 8, tzinfo=timezone.utc)
        result = self.count([Operation(start, end, 'A', 'Spring DST SOF', calendar=calendar)], {'A': 3 * 3600})
        self.assertEqual(result['pools']['A']['laytime_seconds'], 2 * 3600)

    def test_fractional_expiry_conserves_actual_elapsed_time(self):
        from fractions import Fraction
        start, end = utc(), utc() + timedelta(seconds=4)
        rule = ExceptionPeriod(start, end, 3333, 'Explicit one-third-like contractual counting', applies='laytime')
        result = self.count([Operation(start, end, 'A', 'Fractional SOF', exceptions=(rule,))], {'A': 1})
        self.assertEqual(result['pools']['A']['laytime_seconds'], 1)
        self.assertEqual(result['pools']['A']['demurrage_seconds'], Fraction(3332, 3333))
        self.assertEqual(sum(atom['raw_seconds'] for atom in result['atoms']), 4)
        self.assertEqual(result['atoms'][1]['exact_start_offset_seconds'], Fraction(10000, 3333))

    def test_dst_fold_choice_changes_only_explicit_local_boundary(self):
        start, end = utc(hour=4), utc(hour=9)
        results = []
        for choice in ('earlier', 'later'):
            calendar = Calendar('America/New_York', ((6, 90, 180),), choice)
            result = self.count([Operation(start, end, 'A', 'Fall SOF', calendar=calendar)], {'A': 8 * 3600})
            results.append(result['pools']['A']['laytime_seconds'])
        self.assertEqual(results, [9000, 5400])

    def test_ambiguous_local_calendar_boundary_fails_without_choice(self):
        calendar = Calendar('America/New_York', ((6, 90, 180),))
        with self.assertRaises(CalculationError):
            self.count([Operation(utc(hour=4), utc(hour=9), 'A', 'Fall DST SOF', calendar=calendar)], {'A': 3600})

    def test_overlapping_same_pool_and_ambiguous_exception_priority_fail(self):
        with self.assertRaises(CalculationError):
            self.count([Operation(utc(), utc(hour=5), 'A', 'A'), Operation(utc(hour=4), utc(hour=8), 'A', 'B')], {'A': 3600})
        rules = (ExceptionPeriod(utc(), utc(hour=2), 0, 'Weather', priority=1),
            ExceptionPeriod(utc(), utc(hour=2), 5000, 'Holiday', priority=1))
        with self.assertRaises(CalculationError):
            self.count([Operation(utc(), utc(hour=4), 'A', 'SOF', exceptions=rules)], {'A': 3600})

    def test_financial_and_time_inputs_are_finite_explicit_and_aware(self):
        operation = Operation(utc(), utc(hour=1), 'A', 'SOF')
        for value in ('NaN', 'Infinity', '-1', True):
            with self.assertRaises(CalculationError):
                self.count([operation], {'A': 3600}, demurrage_rate=value)
        with self.assertRaises(CalculationError):
            self.count([Operation(datetime(2026, 11, 1), utc(hour=1), 'A', 'Naive input')], {'A': 3600})


if __name__ == '__main__':
    unittest.main()

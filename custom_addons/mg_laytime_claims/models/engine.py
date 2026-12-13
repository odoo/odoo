"""Deterministic, reviewable contractual laytime counting; no accounting writes.

Inputs are explicit contract facts, UTC-aware event clocks, local calendars and
referenced exceptions. Fraction arithmetic retains exact counting and split
offsets. Rates are agreed currency amounts per24 hours; native Accounting owns
recognition, tax and settlement. No regulatory calendar or authority is seeded.
"""
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc
DAY_SECONDS = 24 * 60 * 60


class CalculationError(ValueError):
    pass


@dataclass(frozen=True)
class Calendar:
    timezone: str
    weekly: tuple  # weekday0..6, local start minute, local end minute
    ambiguous: str = 'reject'  # explicit earlier/later may resolve DST folds


@dataclass(frozen=True)
class ExceptionPeriod:
    start: datetime
    end: datetime
    factor_bp: int
    reference: str
    applies: str = 'both'
    priority: int = 0


@dataclass(frozen=True)
class Operation:
    start: datetime
    end: datetime
    pool: str
    reference: str
    calendar: Calendar | None = None
    exceptions: tuple = ()


def _instant(value):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise CalculationError('Event clocks must be timezone-aware datetimes.')
    return value.astimezone(UTC)


def _number(value, label):
    if isinstance(value, bool):
        raise CalculationError(label + ' must be an explicit finite nonnegative number.')
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise CalculationError(label + ' must be an explicit finite nonnegative number.') from None
    if not number.is_finite() or number < 0:
        raise CalculationError(label + ' must be an explicit finite nonnegative number.')
    return Fraction(number)


def _seconds(delta):
    micros = (delta.days * DAY_SECONDS + delta.seconds) * 1000000 + delta.microseconds
    return Fraction(micros, 1000000)


def _decimal(number):
    with localcontext() as context:
        context.prec = 50
        return Decimal(number.numerator) / Decimal(number.denominator)


def _at(origin, seconds):
    # This is a display clock only; every atom retains its exact rational
    # offset. Counted time and monetary results never use this rounding.
    return origin + timedelta(microseconds=round(seconds * 1000000))


def _local_boundary(naive, zone, ambiguity):
    candidates = set()
    for fold in (0, 1):
        candidate = naive.replace(tzinfo=zone, fold=fold).astimezone(UTC)
        if candidate.astimezone(zone).replace(tzinfo=None) == naive:
            candidates.add(candidate)
    if not candidates:
        raise CalculationError('A local calendar boundary does not exist across a DST transition.')
    if len(candidates) > 1:
        if ambiguity == 'reject':
            raise CalculationError('An ambiguous local calendar boundary needs an explicit earlier/later choice.')
        return min(candidates) if ambiguity == 'earlier' else max(candidates)
    return candidates.pop()


def _calendar_windows(calendar, start, end):
    if calendar is None:
        return [(start, end)]
    if calendar.ambiguous not in ('reject', 'earlier', 'later'):
        raise CalculationError('Unknown local-clock ambiguity policy.')
    try:
        zone = ZoneInfo(calendar.timezone)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise CalculationError('Use an existing IANA calendar timezone.') from None
    weekly = {}
    for row in calendar.weekly:
        if len(row) != 3 or any(type(value) is not int for value in row):
            raise CalculationError('Weekly windows require integer weekdays and local minutes.')
        day, first, last = row
        if not 0 <= day <= 6 or not 0 <= first < last <= 1440:
            raise CalculationError('Weekly windows must be ordered within a local day.')
        weekly.setdefault(day, []).append((first, last))
    for rows in weekly.values():
        rows.sort()
        if any(first[1] > second[0] for first, second in zip(rows, rows[1:])):
            raise CalculationError('Weekly windows cannot overlap.')
    windows = []
    day = start.astimezone(zone).date()
    final = end.astimezone(zone).date()
    while day <= final:
        for first, last in weekly.get(day.weekday(), ()):
            midnight = datetime.combine(day, time())
            a = _local_boundary(midnight + timedelta(minutes=first), zone, calendar.ambiguous)
            b = _local_boundary(midnight + timedelta(minutes=last), zone, calendar.ambiguous)
            a, b = max(start, a), min(end, b)
            if a < b:
                windows.append((a, b))
        day += timedelta(days=1)
    return sorted(windows)


def _normalise(operation):
    start, end = _instant(operation.start), _instant(operation.end)
    if start >= end or not isinstance(operation.pool, str) or not operation.pool.strip() or not operation.reference.strip():
        raise CalculationError('Operations need an ordered interval, pool and source reference.')
    rules = []
    for rule in operation.exceptions:
        a, b = _instant(rule.start), _instant(rule.end)
        if (a >= b or type(rule.factor_bp) is not int or not 0 <= rule.factor_bp <= 10000
                or type(rule.priority) is not int or not rule.reference.strip()
                or rule.applies not in ('laytime', 'demurrage', 'both')):
            raise CalculationError('Exceptions need ordered clocks, a clause reference, integer priority and factor0..10000.')
        rules.append(replace(rule, start=a, end=b))
    return replace(operation, start=start, end=end, exceptions=tuple(rules))


def _boundaries(operation):
    windows = _calendar_windows(operation.calendar, operation.start, operation.end)
    bounds = {operation.start, operation.end}
    for start, end in windows:
        bounds.update((start, end))
    for rule in operation.exceptions:
        if rule.start < operation.end and rule.end > operation.start:
            bounds.update((max(operation.start, rule.start), min(operation.end, rule.end)))
    return sorted(bounds), windows


def _factor(operation, first, last, phase, windows, demurrage_calendar, exception_mode):
    calendar_counting = phase == 'laytime' or demurrage_calendar
    working = any(start <= first and last <= end for start, end in windows)
    factor = Fraction(1 if working or not calendar_counting else 0)
    active = [rule for rule in operation.exceptions if rule.start <= first and last <= rule.end
        and rule.applies in (phase, 'both')]
    if not active:
        return factor, [], [], working
    priority = max(rule.priority for rule in active)
    selected = [rule for rule in active if rule.priority == priority]
    factors = {rule.factor_bp for rule in selected}
    if len(factors) != 1:
        raise CalculationError('Equal-priority overlapping exceptions disagree on the counting factor.')
    explicit = Fraction(factors.pop(), 10000)
    factor = explicit if exception_mode == 'override' else factor * explicit
    return factor, sorted(rule.reference for rule in selected), sorted(
        rule.reference for rule in active if rule.priority < priority), working


def calculate(operations, allowance_seconds, *, demurrage_rate, despatch_rate,
        demurrage_calendar, exception_mode, despatch_basis, expiry_horizons=None):
    """Count explicit operations, optionally pooled/reversible by their pool key.

    ``working`` despatch uses saved counted allowance. ``all`` despatch consumes
    that allowance in a supplied future calendar horizon to find notional
    expiry; an absent/incomplete horizon fails closed. It never assumes saved
    working hours equal elapsed time through weekends or exclusions.
    """
    if type(demurrage_calendar) is not bool or exception_mode not in ('override', 'multiply') or despatch_basis not in ('working', 'all'):
        raise CalculationError('Select explicit demurrage-calendar, exception and despatch policies.')
    dem_rate, des_rate = _number(demurrage_rate, 'Demurrage rate'), _number(despatch_rate, 'Despatch rate')
    operations = sorted((_normalise(item) for item in operations), key=lambda item: (item.pool, item.start, item.end, item.reference))
    if not operations or {item.pool for item in operations} != set(allowance_seconds):
        raise CalculationError('Each operation pool needs exactly one explicit allowance.')
    pools = {key: {'allowance_seconds': _number(value, 'Allowed time'),
        'laytime_seconds': Fraction(0), 'demurrage_seconds': Fraction(0), 'despatch_seconds': Fraction(0)}
        for key, value in allowance_seconds.items()}
    remaining = {key: row['allowance_seconds'] for key, row in pools.items()}
    last_operation = {}
    atoms = []
    notional_atoms = []

    def append(operation, base, offset, duration, phase, factor, rules, ignored, working):
        if duration <= 0:
            return
        counted = duration * factor
        pools[operation.pool][phase + '_seconds'] += counted
        start_offset = _seconds(base - operation.start) + offset
        atoms.append({'pool': operation.pool, 'source': operation.reference, 'phase': phase,
            'start': _at(operation.start, start_offset).isoformat(),
            'end': _at(operation.start, start_offset + duration).isoformat(),
            'exact_start_offset_seconds': start_offset, 'raw_seconds': duration,
            'counted_seconds': counted, 'factor_bp': factor * 10000,
            'rules': rules, 'superseded_rules': ignored, 'calendar_working': working})

    for operation in operations:
        previous = last_operation.get(operation.pool)
        if previous and previous.end > operation.start:
            raise CalculationError('Operations in one reversible/counting pool cannot overlap.')
        bounds, windows = _boundaries(operation)
        for first, last in zip(bounds, bounds[1:]):
            duration = _seconds(last - first)
            available = remaining[operation.pool]
            if available:
                factor, rules, ignored, working = _factor(operation, first, last, 'laytime', windows, demurrage_calendar, exception_mode)
                if not factor or duration * factor <= available:
                    append(operation, first, Fraction(0), duration, 'laytime', factor, rules, ignored, working)
                    remaining[operation.pool] -= duration * factor
                    continue
                used_raw = available / factor
                append(operation, first, Fraction(0), used_raw, 'laytime', factor, rules, ignored, working)
                remaining[operation.pool] = Fraction(0)
            else:
                used_raw = Fraction(0)
            factor, rules, ignored, working = _factor(operation, first, last, 'demurrage', windows, demurrage_calendar, exception_mode)
            append(operation, first, used_raw, duration - used_raw, 'demurrage', factor, rules, ignored, working)
        last_operation[operation.pool] = operation

    for key, balance in remaining.items():
        if not balance:
            continue
        if despatch_basis == 'working':
            pools[key]['despatch_seconds'] = balance
            continue
        operation = last_operation[key]
        horizon = (expiry_horizons or {}).get(key)
        if horizon is None or _instant(horizon) <= operation.end:
            raise CalculationError('All-time-saved despatch requires a complete explicit notional-expiry horizon.')
        extension = replace(operation, start=operation.end, end=_instant(horizon))
        bounds, windows = _boundaries(extension)
        elapsed = Fraction(0)
        for first, last in zip(bounds, bounds[1:]):
            factor, rules, ignored, working = _factor(extension, first, last, 'laytime', windows, demurrage_calendar, exception_mode)
            duration = _seconds(last - first)
            consumed = min(duration, balance / factor) if factor else duration
            notional_atoms.append({'pool': key, 'source': operation.reference,
                'start': first.isoformat(), 'end': _at(first, consumed).isoformat(),
                'raw_seconds': consumed, 'counted_seconds': consumed * factor,
                'factor_bp': factor * 10000, 'rules': rules, 'superseded_rules': ignored,
                'calendar_working': working})
            balance -= consumed * factor
            if not balance:
                elapsed += consumed
                pools[key]['notional_expiry_at'] = _at(first, consumed).isoformat()
                break
            elapsed += duration
        if balance:
            raise CalculationError('The notional-expiry horizon does not consume the saved counted allowance.')
        pools[key]['despatch_seconds'] = elapsed
    demurrage = sum((row['demurrage_seconds'] for row in pools.values()), Fraction(0))
    despatch = sum((row['despatch_seconds'] for row in pools.values()), Fraction(0))
    return {'pools': pools, 'atoms': atoms, 'notional_atoms': notional_atoms,
        'demurrage_amount': _decimal(demurrage * dem_rate / DAY_SECONDS),
        'despatch_amount': _decimal(despatch * des_rate / DAY_SECONDS),
        'money_basis': 'Unrounded agreed currency amounts per24 hours; no ledger or bank execution',
        'boundary_display': 'UTC microsecond display only; exact rational offsets/counts retained'}


def serialise(value):
    """Lossless audit JSON for native immutable calculation snapshots."""
    if isinstance(value, Fraction):
        return {'numerator': value.numerator, 'denominator': value.denominator}
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: serialise(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [serialise(item) for item in value]
    return value

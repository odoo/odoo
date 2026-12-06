"""Bus metrics of the current process, in the Prometheus text format.

Each metric adds itself to the registry when it is created. The modules that
own a state create their gauge themselves, so this module imports nothing from
the bus and makes no import cycle.
"""
from collections import defaultdict

from odoo import sql_db

_metric_by_name = {}


class Metric:
    TYPE = None

    def __init__(self, name, help):
        assert name not in _metric_by_name, f"metric {name} already exists"
        self._name = name
        self._help = help
        _metric_by_name[name] = self

    def samples(self):
        """Return the ``(suffix, value)`` pairs to expose."""
        raise NotImplementedError

    def lines(self):
        return [
            f"# HELP {self._name} {self._help}",
            f"# TYPE {self._name} {self.TYPE}",
            *(f"{self._name}{suffix} {value}" for suffix, value in self.samples()),
        ]


class Counter(Metric):
    TYPE = "counter"

    def __init__(self, name, help, label_name=None):
        super().__init__(name, help)
        self._label_name = label_name
        self._value_by_label = defaultdict(int)
        if label_name is None:
            self._value_by_label[None] = 0

    def inc(self, amount=1, *, label=None):
        # No lock: greenlets do not switch here, and with the GIL no thread runs
        # between the read and the write. Add a lock if Odoo runs free-threaded.
        assert amount >= 0, f"cannot decrease (amount={amount})"
        assert (label is None) == (self._label_name is None), "label given if and only if the counter has one"
        self._value_by_label[label] += amount

    def value(self, label=None):
        return self._value_by_label.get(label, 0)

    def samples(self):
        if self._label_name is None:
            return [("", self._value_by_label[None])]
        # Copy: in threaded mode, `inc` may add a label while this loops.
        return [
            (f'{{{self._label_name}="{label}"}}', value)
            for label, value in list(self._value_by_label.items())
        ]


class Gauge(Metric):
    TYPE = "gauge"

    def __init__(self, name, help, fn):
        super().__init__(name, help)
        self._fn = fn

    def value(self):
        return self._fn()

    def samples(self):
        return [("", self.value())]


def render():
    """Return all the metrics in the Prometheus text format, version 0.0.4."""
    lines = []
    for metric in list(_metric_by_name.values()):
        lines.extend(metric.lines())
    return "\n".join(lines) + "\n"


websockets_closed = Counter(
    "odoo_bus_websockets_closed_total",
    "Number of websockets that closed, by close code.",
    label_name="code",
)
frames_sent = Counter(
    "odoo_bus_frames_sent_total",
    "Number of frames that the websockets accepted, one per payload and websocket.",
)
dispatch_lag_sum = Counter(
    "odoo_bus_dispatch_lag_seconds_sum",
    "Total time in seconds from the NOTIFY to the send, for each dispatched channel.",
)
dispatch_lag_count = Counter(
    "odoo_bus_dispatch_lag_seconds_count",
    "Number of dispatched channels in the lag sum.",
)
Gauge(
    "odoo_bus_db_connections_used",
    "Number of database connections that the process uses now.",
    lambda: len(sql_db._Pool._used_connections) if sql_db._Pool else 0,
)

"""Websocket server metrics, exposed in the Prometheus format."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from odoo.tools import config

if TYPE_CHECKING:
    from collections.abc import Callable

_metric_by_name: dict[str, Metric] = {}
ENABLED = bool(config["websocket_metrics_token"])


class Metric:
    TYPE: ClassVar[str]

    def __init__(self, name: str, help: str):
        assert name not in _metric_by_name, f"metric {name} already exists"
        self._name = name
        self._help = help
        _metric_by_name[name] = self

    def samples(self) -> list[tuple[str, float]]:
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

    def __init__(self, name: str, help: str):
        super().__init__(name, help)
        self._value: float = 0

    def inc(self, amount: float = 1):
        # No lock: greenlets do not switch here.
        assert amount >= 0, f"cannot decrease (amount={amount})"
        self._value += amount

    def value(self):
        return self._value

    def samples(self):
        return [("", self._value)]


class Gauge(Metric):
    TYPE = "gauge"

    def __init__(self, name: str, help: str, fn: Callable[[], float]):
        super().__init__(name, help)
        self._fn = fn

    def value(self):
        return self._fn()

    def samples(self):
        return [("", self.value())]


def render():
    """Return all the metrics in the Prometheus text format, version 0.0.4."""
    lines: list[str] = []
    for metric in list(_metric_by_name.values()):
        lines.extend(metric.lines())
    return "\n".join(lines) + "\n"


websockets_opened = Counter(
    "odoo_bus_websockets_opened_total",
    "Number of websocket handshakes accepted.",
)
notifications_sent = Counter(
    "odoo_bus_notifications_sent_total",
    "Number of notifications sent, counted once per receiving websocket.",
)
dispatch_busy_seconds = Counter(
    "odoo_bus_dispatch_busy_seconds_total",
    "Time that the dispatch workers spent on batches, in seconds. Its rate is the "
    "average number of busy workers: divide it by odoo_bus_dispatch_workers for the "
    "share of busy workers.",
)

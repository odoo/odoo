# Part of Odoo. See LICENSE file for full copyright and licensing details.

from threading import Event
from unittest.mock import patch

from odoo.tools.misc import config

from odoo.addons.bus.bus_dispatcher import ChannelTopic, dispatch
from odoo.addons.bus.tests.common import WebsocketCase
from odoo.addons.bus.tools import metrics
from odoo.addons.bus.websocket_protocol import CloseCode


@patch.object(metrics, "ENABLED", True)
@patch.dict(config.options, {"websocket_metrics_token": "secret"})
class TestWebsocketMetrics(WebsocketCase):
    def _get_metrics(self, token="secret"):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return self.opener.get(f"{self.base_url()}/websocket/metrics", headers=headers)

    def _scrape(self):
        """Return the value of each series of the metrics route."""
        response = self._get_metrics()
        self.assertEqual(response.status_code, 200)
        return {
            series: float(value)
            for line in response.text.splitlines()
            if not line.startswith("#")
            for series, value in [line.rsplit(" ", 1)]
        }

    def _send_and_wait_forwarded(self, channel, websocket_count):
        """Send a notification on ``channel`` and wait until the dispatcher forwarded it
        to ``websocket_count`` websockets and ended the batch, counters included."""
        done = Event()
        forwarded_count = 0
        original_forward = ChannelTopic._forward_notifications
        original_release = dispatch._release_claims

        def forward_notifications(notifications, websockets):
            nonlocal forwarded_count
            original_forward(notifications, websockets)
            forwarded_count += len(websockets)

        def release_claims(*args, **kwargs):
            original_release(*args, **kwargs)
            if forwarded_count >= websocket_count:
                done.set()

        with (
            patch.object(
                ChannelTopic, "_forward_notifications", staticmethod(forward_notifications)
            ),
            patch.object(dispatch, "_release_claims", release_claims),
        ):
            self.env["bus.bus"]._sendone(channel, "notif_type", "message")
            self.trigger_notification_dispatching()
            self.assertTrue(self.wait_for_event(done))

    def test_route_access_and_format(self):
        with patch.object(metrics, "ENABLED", False):
            self.assertEqual(self._get_metrics().status_code, 404)
        for token in (None, "not_the_secret", "é"):
            with self.subTest(token=token):
                response = self._get_metrics(token)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        response = self._get_metrics()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "text/plain; charset=utf-8")
        self.assertIn("# TYPE odoo_bus_websockets_open gauge", response.text.splitlines())

    def test_counters(self):
        before = self._scrape()
        websockets = [self.websocket_connect()]
        cookie = f"session_id={self.session.sid}"
        websockets += [self.websocket_connect(cookie=cookie) for _ in range(3)]
        for websocket in websockets:
            self.subscribe(websocket, ["my_channel"], self.env["bus.bus"]._bus_last_id())
        self._send_and_wait_forwarded("my_channel", websocket_count=4)
        after = self._scrape()
        self.assertEqual(after["odoo_bus_websockets_open"], before["odoo_bus_websockets_open"] + 4)
        self.assertEqual(
            after["odoo_bus_websockets_opened_total"],
            before["odoo_bus_websockets_opened_total"] + 4,
        )
        self.assertEqual(
            after["odoo_bus_notifications_sent_total"],
            before["odoo_bus_notifications_sent_total"] + 4,
        )
        self.assertGreater(
            after["odoo_bus_dispatch_busy_seconds_total"],
            before["odoo_bus_dispatch_busy_seconds_total"],
        )
        self.assertEqual(after["odoo_bus_dispatch_workers"], dispatch._pool_size)
        self.assertGreater(after["odoo_bus_dispatch_workers"], 0)
        for websocket in websockets:
            websocket.close(CloseCode.CLEAN)
        self.wait_remaining_websocket_connections()
        self.assertEqual(self._scrape()["odoo_bus_websockets_open"], before["odoo_bus_websockets_open"])

    def test_counters_unchanged_when_disabled(self):
        opened_before = metrics.websockets_opened.value()
        notifications_before = metrics.notifications_sent.value()
        busy_before = metrics.dispatch_busy_seconds.value()
        with patch.object(metrics, "ENABLED", False):
            websocket = self.websocket_connect()
            self.subscribe(websocket, ["my_channel"], self.env["bus.bus"]._bus_last_id())
            self._send_and_wait_forwarded("my_channel", websocket_count=1)
            websocket.close(CloseCode.CLEAN)
            self.wait_remaining_websocket_connections()
        self.assertEqual(metrics.websockets_opened.value(), opened_before)
        self.assertEqual(metrics.notifications_sent.value(), notifications_before)
        self.assertEqual(metrics.dispatch_busy_seconds.value(), busy_before)

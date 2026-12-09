import socket
from unittest import skipIf
from unittest.mock import patch

from odoo.tests import BaseCase

from odoo.addons.bus import websocket_waiter

try:
    import gevent
    import gevent.event
    import gevent.socket
except ImportError:
    gevent = None


@skipIf(gevent is None, "gevent is not installed")
class TestGeventImplementation(BaseCase):
    def test_wait(self):
        self.addCleanup(gevent.get_hub().destroy, True)
        sock, peer = socket.socketpair()
        self.addCleanup(sock.close)
        self.addCleanup(peer.close)
        signal = gevent.event.Event()
        with patch.object(websocket_waiter, "gevent", gevent, create=True):
            waiter = websocket_waiter.EventedWaiter(sock, signal, timeout=0.1)
            self.addCleanup(waiter.close)
            self.assertEqual(waiter.wait(), (False, False))
            signal.set()
            self.assertEqual(waiter.wait(), (False, True))
            signal.clear()
            peer.send(b"a")
            self.assertEqual(waiter.wait(), (True, False))
            sock.recv(1)
            self.assertEqual(waiter.wait(), (False, False))
            peer.send(b"b")
            self.assertEqual(waiter.wait(), (True, False))

    def test_wait_after_partial_read(self):
        self.addCleanup(gevent.get_hub().destroy, True)
        sock, peer = gevent.socket.socketpair()
        self.addCleanup(sock.close)
        self.addCleanup(peer.close)
        with patch.object(websocket_waiter, "gevent", gevent, create=True):
            waiter = websocket_waiter.EventedWaiter(sock, gevent.event.Event(), timeout=0.05)
            self.addCleanup(waiter.close)
            self.assertEqual(waiter.wait(), (False, False))
            peer.send(b"a")
            gevent.idle()
            self.assertEqual(waiter.wait(), (True, False))
            sock.recv(1)
            gevent.spawn_later(0.01, peer.send, b"b")
            sock.recv(1)
            self.assertEqual(waiter.wait(), (False, False))

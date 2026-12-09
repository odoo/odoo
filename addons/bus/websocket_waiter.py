import contextlib
import selectors
import socket
from typing import TYPE_CHECKING, NamedTuple

import odoo

if odoo.evented or TYPE_CHECKING:
    import gevent
    import gevent.event


class WaitResult(NamedTuple):
    socket_ready: bool
    queue_ready: bool


class PipeSignal:
    """A flag that a selector can watch: its fd is readable while the flag is set.

    Not thread-safe: callers must serialize set/clear/close under their own lock.
    """

    def __init__(self):
        self._putsocket, self._getsocket = socket.socketpair()
        self._putsocket.setblocking(False)
        self._getsocket.setblocking(False)
        self._closed = False

    def set(self):
        if not self._closed:
            with contextlib.suppress(BlockingIOError):  # Full: already set.
                self._putsocket.send(b"x")

    def clear(self):
        if not self._closed:
            with contextlib.suppress(BlockingIOError):
                while len(self._getsocket.recv(4096)) == 4096:
                    pass

    def fileno(self):
        return self._getsocket.fileno()

    def close(self):
        self._closed = True
        self._putsocket.close()
        self._getsocket.close()


class ThreadedWaiter:
    """Wait until the socket of a websocket is readable or its command queue is not
    empty, in threaded mode."""

    def __init__(
        self,
        sock: socket.socket,
        signal: PipeSignal,
        timeout: float | None = None,
    ):
        self.__socket = sock
        self.__signal = signal
        self.__timeout = timeout
        self.__selector = selectors.DefaultSelector()
        self.__selector.register(sock, selectors.EVENT_READ)
        self.__selector.register(signal, selectors.EVENT_READ)

    def wait(self) -> WaitResult:
        """Wait at most ``timeout`` seconds for the socket or the queue to be readable."""
        readable = [key.fileobj for key, _ in self.__selector.select(self.__timeout)]
        return WaitResult(self.__socket in readable, self.__signal in readable)

    def close(self):
        """Release the selector."""
        self.__selector.close()


class EventedWaiter:
    """Wait until the socket of a websocket is readable or its command queue is not
    empty, in evented mode."""

    def __init__(
        self,
        sock: socket.socket,
        signal: "gevent.event.Event",
        timeout: float | None = None,
    ):
        self.__signal = signal
        self.__timeout = timeout
        self.__socket_event = gevent.event.Event()
        self.__socket_watcher = gevent.get_hub().loop.io(sock.fileno(), 1)  # 1: read
        self.__watching = False

    def wait(self) -> WaitResult:
        """Wait at most ``timeout`` seconds (``None``: no limit) for the socket or the
        queue."""
        # Like gevent's ``GeventSelector``, left running until it fires: an idle socket
        # costs no ``epoll_ctl``. It is stopped as soon as it fires (it would keep the hub
        # looping otherwise).
        if not self.__watching and not self.__socket_event.is_set():
            self.__watching = True
            self.__socket_watcher.start(self.__on_socket_readable)
        gevent.wait([self.__socket_event, self.__signal], count=1, timeout=self.__timeout)
        socket_ready = self.__socket_event.is_set()
        self.__socket_event.clear()
        return WaitResult(socket_ready, self.__signal.is_set())

    def close(self):
        """Release the socket watcher."""
        self.__socket_watcher.stop()
        self.__socket_watcher.close()

    def __on_socket_readable(self):
        self.__socket_watcher.stop()
        self.__watching = False
        self.__socket_event.set()

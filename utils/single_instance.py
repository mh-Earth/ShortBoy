"""
utils/single_instance.py

Ensures only one copy of the application runs at a time.

How it works
------------
Primary instance
    Creates a QLocalServer and listens on a named socket.
    Emits ``show_requested`` whenever a secondary instance pings it.

Secondary instance
    Connects to the socket, writes "show\\n", disconnects, then returns
    False from try_acquire() so the caller can exit cleanly.

Usage (main.py)
---------------
    guard = SingleInstanceGuard(app)        # parent keeps it alive
    if not guard.try_acquire():
        sys.exit(0)                         # another instance handled it
    guard.show_requested.connect(window._on_tray_show)
"""
from __future__ import annotations

import logging

from PySide6.QtCore    import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

log = logging.getLogger(__name__)

# Versioned name avoids collisions with older / stale sockets
_SOCKET_NAME = "ShortBoyApp_Instance_v1"
# How long the secondary instance waits for the server to accept the connection
_CONNECT_TIMEOUT_MS = 1_000


class SingleInstanceGuard(QObject):
    """
    Call ``try_acquire()`` once at startup.

    Returns True  → this process IS the primary; continue normally.
    Returns False → another instance is already running; exit.

    ``show_requested`` is emitted on the primary when a secondary instance
    starts — use it to bring the main window to the foreground.
    """

    show_requested: Signal = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server: QLocalServer | None = None

    # ── Public ────────────────────────────────────────────────────────────────

    def try_acquire(self) -> bool:
        """
        True  → primary instance (server started, proceed with launch).
        False → secondary instance (show signal forwarded, caller should exit).
        """
        if self._ping_existing():
            log.info("SingleInstance: another instance found — show request sent")
            return False

        return self._start_server()

    def release(self) -> None:
        """Shut down the server (called automatically when parent is destroyed)."""
        if self._server:
            self._server.close()
            QLocalServer.removeServer(_SOCKET_NAME)
            self._server = None
            log.debug("SingleInstance: server released")

    # ── Private ───────────────────────────────────────────────────────────────

    def _ping_existing(self) -> bool:
        """
        Try to connect to a running instance.
        Returns True if a primary instance is alive and accepted the ping.
        """
        sock = QLocalSocket()
        sock.connectToServer(_SOCKET_NAME)

        if not sock.waitForConnected(_CONNECT_TIMEOUT_MS):
            return False                    # no server → we are the primary

        # Send "show" command and disconnect
        sock.write(b"show\n")
        sock.flush()
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        return True

    def _start_server(self) -> bool:
        """
        Become the primary instance by opening a QLocalServer.
        Returns True on success; False if the server cannot be started
        (treated as primary to avoid blocking launch entirely).
        """
        # Remove any stale socket file left by a previous crash
        QLocalServer.removeServer(_SOCKET_NAME)

        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._handle_connection)

        if not self._server.listen(_SOCKET_NAME):
            log.warning(
                "SingleInstance: could not start server (%s) — "
                "running without single-instance protection",
                self._server.errorString(),
            )
            self._server = None
            return True                     # still let the app launch

        log.debug("SingleInstance: server listening on '%s'", _SOCKET_NAME)
        return True

    def _handle_connection(self) -> None:
        """Read an incoming 'show' command from a secondary instance."""
        conn = self._server.nextPendingConnection()
        if conn is None:
            return

        conn.waitForReadyRead(300)
        data = bytes(conn.readAll()).strip()
        conn.disconnectFromServer()

        if data == b"show":
            log.info("SingleInstance: show request received from secondary instance")
            self.show_requested.emit()
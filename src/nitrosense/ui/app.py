"""Entry point for ``nitrosense-ui`` with single-instance IPC (supports Nitro key --toggle)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from nitrosense.client.ipc import DaemonClient
from nitrosense.config import DEFAULT_SOCKET_PATH, UiConfig
from nitrosense.ui.main_window import MainWindow, load_app_icon
from nitrosense.ui.theme import APP_STYLESHEET

SINGLE_INSTANCE_KEY = "nitrosense-linux-ui"


def _send_to_existing(command: str) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(SINGLE_INSTANCE_KEY)
    if not sock.waitForConnected(250):
        return False
    sock.write(command.encode("utf-8"))
    sock.waitForBytesWritten(250)
    sock.disconnectFromServer()
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="NitroSense for Linux GUI")
    parser.add_argument("--socket", type=Path, default=DEFAULT_SOCKET_PATH)
    parser.add_argument("--toggle", action="store_true", help="Toggle existing window visibility (for Nitro key)")
    parser.add_argument("--minimized", action="store_true", help="Start hidden in the system tray")
    parser.add_argument("--demo", action="store_true", help="Run with simulated telemetry data")
    args = parser.parse_args()

    app = QApplication(sys.argv)
    app.setApplicationName("NitroSense")
    app.setDesktopFileName("nitrosense")
    app.setWindowIcon(load_app_icon())
    app.setStyleSheet(APP_STYLESHEET)
    app.setQuitOnLastWindowClosed(False)

    command = "toggle" if args.toggle else "show"
    if _send_to_existing(command):
        return 0

    # Clean up stale socket file if previous process crashed
    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    server = QLocalServer()
    server.listen(SINGLE_INSTANCE_KEY)

    client = DaemonClient(socket_path=args.socket, demo=args.demo)
    ui_config = UiConfig.load()
    window = MainWindow(client=client, ui_config=ui_config, enable_tray=True)

    def _on_new_connection() -> None:
        conn = server.nextPendingConnection()
        if conn is None:
            return
        conn.waitForReadyRead(200)
        msg = bytes(conn.readAll()).decode("utf-8", errors="ignore").strip()
        conn.close()
        if msg == "toggle":
            window.toggle_visibility()
        else:
            window.showNormal()
            window.raise_()
            window.activateWindow()

    server.newConnection.connect(_on_new_connection)

    if not args.minimized:
        window.show()

    rc = app.exec()
    server.close()
    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())

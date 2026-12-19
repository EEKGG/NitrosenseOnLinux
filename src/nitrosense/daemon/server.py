"""Unix domain socket JSON-RPC server for ``nitrosense-daemon``."""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import socket
import threading
import time
from pathlib import Path
from typing import Any

from nitrosense.config import DEFAULT_DAEMON_CONFIG_PATH, DEFAULT_SOCKET_PATH
from nitrosense.daemon.controller import NitroSenseController

log = logging.getLogger(__name__)


class NitroSenseServer:
    """Line-delimited JSON-RPC server over a Unix domain socket."""

    def __init__(
        self,
        controller: NitroSenseController,
        socket_path: Path = DEFAULT_SOCKET_PATH,
        poll_interval: float = 1.0,
    ) -> None:
        self.controller = controller
        self.socket_path = Path(socket_path)
        self.poll_interval = poll_interval
        self._stop_event = threading.Event()
        self._sock: socket.socket | None = None

    def dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        method = request.get("method")
        params = request.get("params") or {}
        if not isinstance(params, dict):
            return {"ok": False, "error": "params must be a JSON object"}

        try:
            if method == "get_state":
                return {"ok": True, "result": self.controller.get_state()}
            if method == "get_history":
                return {"ok": True, "result": self.controller.get_history()}
            if method == "set_fan_mode":
                return {"ok": True, "result": self.controller.set_fan_mode(str(params.get("mode", "")))}
            if method == "set_custom_fans":
                return {
                    "ok": True,
                    "result": self.controller.set_custom_fans(
                        int(params.get("cpu_pct", 0)),
                        int(params.get("gpu_pct", 0)),
                    ),
                }
            if method == "set_coolboost":
                return {"ok": True, "result": self.controller.set_coolboost(bool(params.get("enabled", False)))}
            if method == "set_power_profile":
                return {
                    "ok": True,
                    "result": self.controller.set_power_profile(
                        str(params.get("source", "")),
                        str(params.get("profile", "")),
                    ),
                }
            if method == "set_battery_limiter":
                return {
                    "ok": True,
                    "result": self.controller.set_battery_limiter(bool(params.get("enabled", False))),
                }
            if method == "update_settings":
                settings = params.get("settings") or {}
                if not isinstance(settings, dict):
                    return {"ok": False, "error": "settings must be a JSON object"}
                return {"ok": True, "result": self.controller.update_settings(settings)}
            return {"ok": False, "error": f"Unknown method: {method}"}
        except (ValueError, TypeError) as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # pragma: no cover - defensive guard
            log.exception("Unhandled error while handling %s", method)
            return {"ok": False, "error": str(exc)}

    def _handle_client(self, conn: socket.socket) -> None:
        with conn:
            conn.settimeout(5.0)
            try:
                f = conn.makefile("rwb")
                while not self._stop_event.is_set():
                    line = f.readline(65536)
                    if not line:
                        break
                    try:
                        req = json.loads(line.decode("utf-8"))
                        if not isinstance(req, dict):
                            resp = {"ok": False, "error": "Request must be a JSON object"}
                        else:
                            resp = self.dispatch(req)
                    except (UnicodeDecodeError, ValueError) as exc:
                        resp = {"ok": False, "error": f"Invalid JSON: {exc}"}
                    f.write((json.dumps(resp) + "\n").encode("utf-8"))
                    f.flush()
            except OSError:
                pass

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.controller.sample_once()
            except Exception:  # pragma: no cover
                log.exception("Telemetry poll loop error")
            self._stop_event.wait(self.poll_interval)

    def serve_forever(self) -> None:
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        if self.socket_path.exists():
            try:
                self.socket_path.unlink()
            except OSError:
                pass

        self.controller.sample_once()

        poll_thread = threading.Thread(target=self._poll_loop, daemon=True, name="nitrosense-poll")
        poll_thread.start()

        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock = sock
        try:
            sock.bind(str(self.socket_path))
            os.chmod(self.socket_path, 0o666)
            sock.listen(16)
            sock.settimeout(0.5)
            log.info("nitrosense-daemon listening on %s", self.socket_path)

            while not self._stop_event.is_set():
                try:
                    conn, _ = sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                t = threading.Thread(target=self._handle_client, args=(conn,), daemon=True)
                t.start()
        finally:
            self._stop_event.set()
            try:
                sock.close()
            except OSError:
                pass
            if self.socket_path.exists():
                try:
                    self.socket_path.unlink()
                except OSError:
                    pass
            # Return fans to safe BIOS auto mode when the daemon stops cleanly.
            try:
                self.controller.set_fan_mode("auto")
            except Exception:
                pass
            poll_thread.join(timeout=2.0)

    def stop(self) -> None:
        self._stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass


def main() -> None:
    parser = argparse.ArgumentParser(description="NitroSense for Linux background daemon")
    parser.add_argument("--socket", type=Path, default=DEFAULT_SOCKET_PATH)
    parser.add_argument("--config", type=Path, default=DEFAULT_DAEMON_CONFIG_PATH)
    parser.add_argument("--poll-interval", type=float, default=1.0)
    parser.add_argument("--no-hw", action="store_true", help="Do not write to hardware sysfs nodes")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    controller = NitroSenseController(
        config_path=args.config,
        persist_config=not args.no_hw,
        apply_hardware=not args.no_hw,
    )
    server = NitroSenseServer(controller, socket_path=args.socket, poll_interval=args.poll_interval)

    def _on_signal(_signum: int, _frame: Any) -> None:
        log.info("Shutting down nitrosense-daemon...")
        server.stop()

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    server.serve_forever()


if __name__ == "__main__":
    main()

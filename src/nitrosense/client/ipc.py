"""Unix socket client with automatic local read-only / demo fallback."""

from __future__ import annotations

import json
import math
import socket
import time
from pathlib import Path
from typing import Any

from nitrosense.config import DEFAULT_SOCKET_PATH, default_ui_config_path
from nitrosense.daemon.controller import NitroSenseController


class DaemonClient:
    """Connects to ``nitrosense-daemon`` when available; falls back to local telemetry otherwise."""

    def __init__(self, socket_path: Path = DEFAULT_SOCKET_PATH, demo: bool = False) -> None:
        self.socket_path = Path(socket_path)
        self.demo = demo
        self.connected_to_daemon: bool = False
        self._fallback: NitroSenseController | None = None
        self._demo_tick: int = 0
        if self.demo:
            self._ensure_fallback()

    def _ensure_fallback(self) -> NitroSenseController:
        if self._fallback is None:
            cfg_path = default_ui_config_path().with_name("demo-daemon.json")
            self._fallback = NitroSenseController(
                config_path=cfg_path,
                persist_config=False,
                apply_hardware=False,
            )
            self._fallback.sample_once()
        return self._fallback

    def _rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        req = {"method": method, "params": params or {}}
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(2.0)
            sock.connect(str(self.socket_path))
            payload = (json.dumps(req) + "\n").encode("utf-8")
            sock.sendall(payload)
            chunks: list[bytes] = []
            while True:
                data = sock.recv(65536)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data:
                    break
        raw = b"".join(chunks).split(b"\n", 1)[0].decode("utf-8")
        resp = json.loads(raw)
        if not resp.get("ok"):
            raise RuntimeError(resp.get("error", "Unknown daemon error"))
        return resp["result"]

    def _call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        if not self.demo and self.socket_path.exists():
            try:
                result = self._rpc(method, params)
                self.connected_to_daemon = True
                return result
            except (OSError, ValueError, RuntimeError):
                self.connected_to_daemon = False

        self.connected_to_daemon = False
        fb = self._ensure_fallback()
        p = params or {}
        if method == "get_state":
            state = fb.sample_once()
            if self.demo:
                state = self._apply_demo_telemetry(state, fb)
            state["daemon_connected"] = False
            state["demo_mode"] = self.demo
            return state
        if method == "get_history":
            return fb.get_history()
        if method == "set_fan_mode":
            state = fb.set_fan_mode(str(p["mode"]))
        elif method == "set_custom_fans":
            state = fb.set_custom_fans(int(p["cpu_pct"]), int(p["gpu_pct"]))
        elif method == "set_coolboost":
            state = fb.set_coolboost(bool(p["enabled"]))
        elif method == "set_power_profile":
            state = fb.set_power_profile(str(p["source"]), str(p["profile"]))
        elif method == "set_battery_limiter":
            state = fb.set_battery_limiter(bool(p["enabled"]))
        elif method == "update_settings":
            state = fb.update_settings(dict(p["settings"]))
        else:
            raise ValueError(f"Unknown method: {method}")

        if self.demo:
            state = self._apply_demo_telemetry(state, fb)
        state["daemon_connected"] = False
        state["demo_mode"] = self.demo
        return state

    def _apply_demo_telemetry(self, state: dict[str, Any], fb: NitroSenseController) -> dict[str, Any]:
        """Inject smooth realistic sample metrics for UI preview/testing."""
        self._demo_tick += 1
        t = self._demo_tick
        mode = state["fan_mode"]
        base_temp = 46.0 if mode == "auto" else 42.0 if mode == "max" else 52.0 if mode == "quiet" else 49.0
        cpu_temp = round(base_temp + 6.0 * math.sin(t * 0.23) + 2.5 * math.cos(t * 0.51), 1)
        cpu_usage = round(max(4.0, min(95.0, 22.0 + 14.0 * math.sin(t * 0.31) + 6.0 * math.cos(t * 0.7))), 1)

        if mode == "auto":
            cpu_rpm, gpu_rpm = 2450, 0
        elif mode == "quiet":
            cpu_rpm, gpu_rpm = (0 if cpu_temp < 56 else 1850), 0
        elif mode == "max":
            cpu_rpm, gpu_rpm = 5900, 5600
        else:
            cpu_rpm = int(state["custom_cpu_pct"] * 59)
            gpu_rpm = int(state["custom_gpu_pct"] * 56)

        gpu_active = mode in ("max", "custom") and state["custom_gpu_pct"] > 0
        gpu_temp = round(44.0 + 4.0 * math.sin(t * 0.19), 1) if gpu_active else None
        gpu_usage = round(max(0.0, 12.0 + 10.0 * math.sin(t * 0.29)), 1) if gpu_active else None
        igpu_temp = round(43.0 + 3.5 * math.sin(t * 0.17), 1)
        igpu_usage = round(max(0.0, min(100.0, 9.0 + 8.0 * math.sin(t * 0.25))), 1)

        state.update(
            {
                "cpu_temp": cpu_temp,
                "cpu_usage": cpu_usage,
                "cpu_min_temp": 38.0,
                "cpu_max_temp": 68.0,
                "gpu_available": True,
                "gpu_active": gpu_active,
                "gpu_name": "RTX 3050",
                "gpu_temp": gpu_temp,
                "gpu_usage": gpu_usage,
                "gpu_min_temp": 36.0 if gpu_active else None,
                "gpu_max_temp": 62.0 if gpu_active else None,
                "igpu_available": True,
                "igpu_active": True,
                "igpu_name": "AMD Radeon",
                "igpu_temp": igpu_temp,
                "igpu_usage": igpu_usage,
                "igpu_min_temp": 39.0,
                "igpu_max_temp": 56.0,
                "cpu_rpm": cpu_rpm,
                "gpu_rpm": gpu_rpm,
            }
        )
        if fb.history:
            fb.history[-1].update(
                {
                    "ts": time.time(),
                    "cpu_temp": cpu_temp,
                    "cpu_usage": cpu_usage,
                    "gpu_temp": gpu_temp,
                    "gpu_usage": gpu_usage,
                    "igpu_temp": igpu_temp,
                    "igpu_usage": igpu_usage,
                    "cpu_rpm": cpu_rpm,
                    "gpu_rpm": gpu_rpm,
                }
            )
        return state

    def get_state(self) -> dict[str, Any]:
        state = self._call("get_state")
        if self.connected_to_daemon:
            state["daemon_connected"] = True
            state["demo_mode"] = False
        return state

    def get_history(self) -> list[dict[str, Any]]:
        return self._call("get_history")

    def set_fan_mode(self, mode: str) -> dict[str, Any]:
        state = self._call("set_fan_mode", {"mode": mode})
        if self.connected_to_daemon:
            state["daemon_connected"] = True
            state["demo_mode"] = False
        return state

    def set_custom_fans(self, cpu_pct: int, gpu_pct: int) -> dict[str, Any]:
        state = self._call("set_custom_fans", {"cpu_pct": cpu_pct, "gpu_pct": gpu_pct})
        if self.connected_to_daemon:
            state["daemon_connected"] = True
            state["demo_mode"] = False
        return state

    def set_coolboost(self, enabled: bool) -> dict[str, Any]:
        state = self._call("set_coolboost", {"enabled": enabled})
        if self.connected_to_daemon:
            state["daemon_connected"] = True
            state["demo_mode"] = False
        return state

    def set_power_profile(self, source: str, profile: str) -> dict[str, Any]:
        state = self._call("set_power_profile", {"source": source, "profile": profile})
        if self.connected_to_daemon:
            state["daemon_connected"] = True
            state["demo_mode"] = False
        return state

    def set_battery_limiter(self, enabled: bool) -> dict[str, Any]:
        state = self._call("set_battery_limiter", {"enabled": enabled})
        if self.connected_to_daemon:
            state["daemon_connected"] = True
            state["demo_mode"] = False
        return state

    def update_settings(self, settings: dict[str, Any]) -> dict[str, Any]:
        state = self._call("update_settings", {"settings": settings})
        if self.connected_to_daemon:
            state["daemon_connected"] = True
            state["demo_mode"] = False
        return state

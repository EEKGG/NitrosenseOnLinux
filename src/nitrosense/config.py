"""Configuration dataclasses and JSON persistence for NitroSense daemon and UI."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

DEFAULT_DAEMON_CONFIG_PATH = Path("/etc/nitrosense/config.json")
DEFAULT_SOCKET_PATH = Path("/run/nitrosense/daemon.sock")

VALID_FAN_MODES = ("auto", "quiet", "max", "custom")
VALID_POWER_PROFILES = ("power-saver", "balanced", "performance")


def default_ui_config_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "nitrosense" / "ui.json"


@dataclass
class DaemonConfig:
    """Persistent configuration owned by ``nitrosense-daemon``.

    Note: The daemon *always* starts in ``auto`` fan mode on boot for safety,
    so the active fan mode is intentionally not restored from disk.
    """

    quiet_idle_pct: int = 1
    quiet_spin_temp: int = 58
    quiet_warm_pct: int = 20
    quiet_warm_temp: int = 74
    quiet_hot_pct: int = 45
    quiet_safety_temp: int = 88
    quiet_hysteresis: int = 8
    quiet_guard_pct: int = 80

    coolboost: bool = False
    coolboost_trigger_temp: int = 72
    coolboost_pct: int = 85

    ac_power_profile: str = "balanced"
    battery_power_profile: str = "power-saver"

    battery_limiter: bool = False

    def validate(self) -> None:
        self.quiet_idle_pct = max(1, min(60, int(self.quiet_idle_pct)))
        self.quiet_warm_pct = max(self.quiet_idle_pct, min(80, int(self.quiet_warm_pct)))
        self.quiet_hot_pct = max(self.quiet_warm_pct, min(100, int(self.quiet_hot_pct)))
        self.quiet_guard_pct = max(60, min(100, int(self.quiet_guard_pct)))

        self.quiet_spin_temp = max(40, min(80, int(self.quiet_spin_temp)))
        self.quiet_warm_temp = max(self.quiet_spin_temp + 4, min(88, int(self.quiet_warm_temp)))
        self.quiet_safety_temp = max(self.quiet_warm_temp + 4, min(98, int(self.quiet_safety_temp)))
        self.quiet_hysteresis = max(3, min(20, int(self.quiet_hysteresis)))

        self.coolboost = bool(self.coolboost)
        self.coolboost_trigger_temp = max(55, min(90, int(self.coolboost_trigger_temp)))
        self.coolboost_pct = max(50, min(100, int(self.coolboost_pct)))

        if self.ac_power_profile not in VALID_POWER_PROFILES:
            self.ac_power_profile = "balanced"
        if self.battery_power_profile not in VALID_POWER_PROFILES:
            self.battery_power_profile = "power-saver"

        self.battery_limiter = bool(self.battery_limiter)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DaemonConfig":
        allowed = {f.name for f in fields(cls)}
        filtered = {k: v for k, v in data.items() if k in allowed}
        cfg = cls(**filtered)
        cfg.validate()
        return cfg

    @classmethod
    def load(cls, path: Path = DEFAULT_DAEMON_CONFIG_PATH) -> "DaemonConfig":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return cls.from_dict(raw)
        except (OSError, ValueError, TypeError):
            pass
        return cls()

    def save(self, path: Path = DEFAULT_DAEMON_CONFIG_PATH) -> None:
        self.validate()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, path)


@dataclass
class UiConfig:
    """User-level UI preferences."""

    tray_notice_shown: bool = False
    start_minimized: bool = False
    last_custom_cpu: int = 50
    last_custom_gpu: int = 50
    nitro_shortcut: str = ""
    selected_gpu: str = "dgpu"  # "dgpu" | "igpu"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "UiConfig":
        allowed = {f.name for f in fields(cls)}
        filtered = {k: v for k, v in data.items() if k in allowed}
        return cls(**filtered)

    @classmethod
    def load(cls, path: Path | None = None) -> "UiConfig":
        target = path or default_ui_config_path()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return cls.from_dict(raw)
        except (OSError, ValueError, TypeError):
            pass
        return cls()

    def save(self, path: Path | None = None) -> None:
        target = path or default_ui_config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, target)

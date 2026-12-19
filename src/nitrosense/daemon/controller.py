"""Core fan-control state machine, thermal safety guard (quiet mode only), and telemetry."""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import psutil

from nitrosense.config import (
    DEFAULT_DAEMON_CONFIG_PATH,
    VALID_FAN_MODES,
    VALID_POWER_PROFILES,
    DaemonConfig,
)
from nitrosense.hardware import (
    AcerSysfsBackend,
    GpuMetrics,
    GpuMonitor,
    HardwareCapabilities,
    PowerProfileManager,
    PowerSupplyInfo,
)

log = logging.getLogger(__name__)


class NitroSenseController:
    """Thread-safe controller backing both ``nitrosense-daemon`` and local fallback mode."""

    def __init__(
        self,
        backend: AcerSysfsBackend | None = None,
        gpu_monitor: GpuMonitor | None = None,
        power_manager: PowerProfileManager | None = None,
        config_path: Path = DEFAULT_DAEMON_CONFIG_PATH,
        history_len: int = 120,
        persist_config: bool = True,
        apply_hardware: bool = True,
    ) -> None:
        self._lock = threading.RLock()
        self.backend = backend or AcerSysfsBackend()
        self.gpu_monitor = gpu_monitor or GpuMonitor()
        self.power_manager = power_manager or PowerProfileManager()
        self.config_path = Path(config_path)
        self.persist_config = persist_config
        self.apply_hardware = apply_hardware

        self.config = DaemonConfig.load(self.config_path) if persist_config else DaemonConfig()
        self.capabilities: HardwareCapabilities = self.backend.get_capabilities()

        # Always boot in safe "auto" mode per user design decision.
        self.fan_mode: str = "auto"
        self.custom_cpu_pct: int = 50
        self.custom_gpu_pct: int = 50
        self.applied_cpu_pct: int = 0
        self.applied_gpu_pct: int = 0
        self.thermal_guard_active: bool = False
        self.coolboost_engaged: bool = False
        self._last_written_fans: tuple[int, int] | None = None
        self._last_ac_online: bool | None = None

        # Telemetry state
        self.cpu_temp: float | None = None
        self.cpu_usage: float = 0.0
        self.cpu_min_temp: float | None = None
        self.cpu_max_temp: float | None = None
        self.gpu_metrics: GpuMetrics = GpuMetrics()
        self.gpu_min_temp: float | None = None
        self.gpu_max_temp: float | None = None
        self.igpu_metrics: GpuMetrics = GpuMetrics()
        self.igpu_min_temp: float | None = None
        self.igpu_max_temp: float | None = None
        self.cpu_rpm: int = 0
        self.gpu_rpm: int = 0
        self.power_supply: PowerSupplyInfo = PowerSupplyInfo()
        self.active_power_profile: str | None = None
        self.platform_profile: str | None = None
        self.battery_limiter: bool = self.config.battery_limiter
        self.history: deque[dict[str, Any]] = deque(maxlen=history_len)
        self.last_error: str | None = None

        # Prime psutil cpu_percent counter so subsequent calls return meaningful values.
        psutil.cpu_percent(interval=None)

        if self.apply_hardware:
            self._init_hardware()

    def _init_hardware(self) -> None:
        self.capabilities = self.backend.get_capabilities()
        if self.capabilities.has_fan_control:
            self._write_fans_if_changed(0, 0, force=True)
        if self.capabilities.has_hw_coolboost:
            self.backend.write_hw_coolboost(self.config.coolboost)
        if self.capabilities.has_battery_limiter:
            current_lim = self.backend.read_battery_limiter()
            if current_lim is not None:
                self.battery_limiter = current_lim
                self.config.battery_limiter = current_lim

        ps = self.backend.read_power_supply()
        self.power_supply = ps
        self._last_ac_online = ps.ac_online
        current_prof = self.power_manager.get_active_profile() if self.power_manager.is_available() else None
        if current_prof in VALID_POWER_PROFILES:
            self.active_power_profile = current_prof
            if ps.ac_online:
                self.config.ac_power_profile = current_prof
            else:
                self.config.battery_power_profile = current_prof
            self._save_config()
        else:
            self._sync_power_profile_for_source(ps.ac_online)

    def _save_config(self) -> None:
        if not self.persist_config:
            return
        try:
            self.config.save(self.config_path)
        except OSError as exc:
            log.warning("Could not persist daemon config to %s: %s", self.config_path, exc)

    def _write_fans_if_changed(self, cpu_pct: int, gpu_pct: int, force: bool = False) -> None:
        cpu = max(0, min(100, int(cpu_pct)))
        gpu = max(0, min(100, int(gpu_pct)))
        if not force and self._last_written_fans == (cpu, gpu):
            return
        self.applied_cpu_pct = cpu
        self.applied_gpu_pct = gpu
        if self.apply_hardware and self.capabilities.has_fan_control:
            ok = self.backend.write_fan_speed_pct(cpu, gpu)
            if ok:
                self._last_written_fans = (cpu, gpu)
                self.last_error = None
            else:
                self.last_error = "Failed to write fan speed (driver error)."
        else:
            self._last_written_fans = (cpu, gpu)

    def _apply_quiet_platform_profile(self, ac_online: bool) -> None:
        if not self.apply_hardware:
            return
        choices = self.capabilities.platform_profile_choices
        if not choices:
            return
        if ac_online and "quiet" in choices:
            ok, err = self.backend.write_platform_profile("quiet")
            if ok:
                self.platform_profile = "quiet"
                # Linuwu-Sense resets fan_speed to (0,0) when setting quiet/low-power.
                self._last_written_fans = None
                return
            log.debug("quiet profile rejected (%s), trying fallback", err)
        if "low-power" in choices:
            ok, _ = self.backend.write_platform_profile("low-power")
            if ok:
                self.platform_profile = "low-power"
                self._last_written_fans = None

    def _apply_balanced_platform_profile(self) -> None:
        if not self.apply_hardware:
            return
        choices = self.capabilities.platform_profile_choices
        if "balanced" in choices:
            ok, _ = self.backend.write_platform_profile("balanced")
            if ok:
                self.platform_profile = "balanced"
                self._last_written_fans = None

    def _sync_power_profile_for_source(self, ac_online: bool) -> None:
        target = self.config.ac_power_profile if ac_online else self.config.battery_power_profile
        if self.apply_hardware and self.power_manager.is_available():
            if self.power_manager.set_active_profile(target):
                self.active_power_profile = target
        else:
            self.active_power_profile = target

    def _max_active_temp(self) -> float | None:
        temps: list[float] = []
        if self.cpu_temp is not None:
            temps.append(self.cpu_temp)
        if self.gpu_metrics.active and self.gpu_metrics.temp_c is not None:
            temps.append(self.gpu_metrics.temp_c)
        return max(temps) if temps else None

    def _evaluate_fan_policy(self) -> None:
        """Compute and apply the target fan speed for the active mode."""
        mode = self.fan_mode
        peak_temp = self._max_active_temp()

        if mode == "auto":
            self.thermal_guard_active = False
            if (
                not self.capabilities.has_hw_coolboost
                and self.config.coolboost
                and peak_temp is not None
            ):
                if not self.coolboost_engaged and peak_temp >= self.config.coolboost_trigger_temp:
                    self.coolboost_engaged = True
                elif self.coolboost_engaged and peak_temp <= (self.config.coolboost_trigger_temp - 6):
                    self.coolboost_engaged = False
                if self.coolboost_engaged:
                    pct = self.config.coolboost_pct
                    self._write_fans_if_changed(pct, pct)
                    return
            else:
                self.coolboost_engaged = False
            self._write_fans_if_changed(0, 0)
            return

        if mode == "max":
            self.thermal_guard_active = False
            self.coolboost_engaged = False
            self._write_fans_if_changed(100, 100)
            return

        if mode == "custom":
            # User explicitly chose NO thermal guard override in custom mode.
            self.thermal_guard_active = False
            self.coolboost_engaged = False
            self._write_fans_if_changed(self.custom_cpu_pct, self.custom_gpu_pct)
            return

        if mode == "quiet":
            self.coolboost_engaged = False
            if peak_temp is None:
                self.thermal_guard_active = False
                pct = self.config.quiet_idle_pct
                self._write_fans_if_changed(pct, pct)
                return

            if self.thermal_guard_active:
                release_temp = self.config.quiet_safety_temp - self.config.quiet_hysteresis
                if peak_temp <= release_temp:
                    self.thermal_guard_active = False
                    self._apply_quiet_platform_profile(self.power_supply.ac_online)
                else:
                    guard_pct = self.config.quiet_guard_pct
                    self._write_fans_if_changed(guard_pct, guard_pct)
                    return
            elif peak_temp >= self.config.quiet_safety_temp:
                self.thermal_guard_active = True
                self._apply_balanced_platform_profile()
                guard_pct = self.config.quiet_guard_pct
                self._write_fans_if_changed(guard_pct, guard_pct)
                return

            if peak_temp < self.config.quiet_spin_temp:
                target_pct = self.config.quiet_idle_pct
            elif peak_temp < self.config.quiet_warm_temp:
                target_pct = self.config.quiet_warm_pct
            else:
                target_pct = self.config.quiet_hot_pct

            self._write_fans_if_changed(target_pct, target_pct)

    def sample_once(self) -> dict[str, Any]:
        """Poll sensors, update history, handle AC/Battery transitions, and enforce fan policy."""
        with self._lock:
            self.capabilities = self.backend.get_capabilities()
            self.cpu_temp = self.backend.read_cpu_temp()
            self.cpu_usage = round(float(psutil.cpu_percent(interval=None)), 1)
            self.gpu_metrics = self.gpu_monitor.read()
            self.igpu_metrics = self.gpu_monitor.read_igpu()

            if self.cpu_temp is not None:
                self.cpu_min_temp = self.cpu_temp if self.cpu_min_temp is None else min(self.cpu_min_temp, self.cpu_temp)
                self.cpu_max_temp = self.cpu_temp if self.cpu_max_temp is None else max(self.cpu_max_temp, self.cpu_temp)

            if self.gpu_metrics.active and self.gpu_metrics.temp_c is not None:
                gt = self.gpu_metrics.temp_c
                self.gpu_min_temp = gt if self.gpu_min_temp is None else min(self.gpu_min_temp, gt)
                self.gpu_max_temp = gt if self.gpu_max_temp is None else max(self.gpu_max_temp, gt)

            if self.igpu_metrics.active and self.igpu_metrics.temp_c is not None:
                it = self.igpu_metrics.temp_c
                self.igpu_min_temp = it if self.igpu_min_temp is None else min(self.igpu_min_temp, it)
                self.igpu_max_temp = it if self.igpu_max_temp is None else max(self.igpu_max_temp, it)

            cpu_rpm, gpu_rpm = self.backend.read_fan_rpms()
            if cpu_rpm is not None:
                self.cpu_rpm = cpu_rpm
            elif not self.capabilities.has_fan_rpm:
                self.cpu_rpm = 0
            if gpu_rpm is not None:
                self.gpu_rpm = gpu_rpm
            elif not self.capabilities.has_fan_rpm:
                self.gpu_rpm = 0

            ps = self.backend.read_power_supply()
            self.power_supply = ps
            ac_changed = False
            if self._last_ac_online is None:
                self._last_ac_online = ps.ac_online
            elif ps.ac_online != self._last_ac_online:
                self._last_ac_online = ps.ac_online
                ac_changed = True
                self._sync_power_profile_for_source(ps.ac_online)

            if not ac_changed and self.apply_hardware and self.power_manager.is_available():
                current_prof = self.power_manager.get_active_profile()
                if current_prof in VALID_POWER_PROFILES:
                    self.active_power_profile = current_prof
                    # Sync external changes (e.g. from KDE Plasma battery applet) back into config
                    if ps.ac_online and self.config.ac_power_profile != current_prof:
                        self.config.ac_power_profile = current_prof
                        self._save_config()
                    elif not ps.ac_online and self.config.battery_power_profile != current_prof:
                        self.config.battery_power_profile = current_prof
                        self._save_config()

            self.platform_profile = self.backend.read_platform_profile()

            self._evaluate_fan_policy()

            point = {
                "ts": time.time(),
                "cpu_temp": self.cpu_temp,
                "cpu_usage": self.cpu_usage,
                "gpu_temp": self.gpu_metrics.temp_c if self.gpu_metrics.active else None,
                "gpu_usage": self.gpu_metrics.usage_pct if self.gpu_metrics.active else None,
                "igpu_temp": self.igpu_metrics.temp_c if self.igpu_metrics.active else None,
                "igpu_usage": self.igpu_metrics.usage_pct if self.igpu_metrics.active else None,
                "cpu_rpm": self.cpu_rpm,
                "gpu_rpm": self.gpu_rpm,
            }
            self.history.append(point)
            return self.get_state()

    def set_fan_mode(self, mode: str) -> dict[str, Any]:
        if mode not in VALID_FAN_MODES:
            raise ValueError(f"Invalid fan mode: {mode}")
        with self._lock:
            self.fan_mode = mode
            self.thermal_guard_active = False
            self.coolboost_engaged = False
            if mode == "quiet":
                self._apply_quiet_platform_profile(self.power_supply.ac_online)
            elif mode in ("auto", "max"):
                self._apply_balanced_platform_profile()
            self._evaluate_fan_policy()
            return self.get_state()

    def set_custom_fans(self, cpu_pct: int, gpu_pct: int) -> dict[str, Any]:
        with self._lock:
            self.custom_cpu_pct = max(0, min(100, int(cpu_pct)))
            self.custom_gpu_pct = max(0, min(100, int(gpu_pct)))
            self.fan_mode = "custom"
            self.thermal_guard_active = False
            self.coolboost_engaged = False
            self._write_fans_if_changed(self.custom_cpu_pct, self.custom_gpu_pct, force=True)
            return self.get_state()

    def set_coolboost(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self.config.coolboost = bool(enabled)
            if self.apply_hardware and self.capabilities.has_hw_coolboost:
                self.backend.write_hw_coolboost(self.config.coolboost)
            self._save_config()
            self._evaluate_fan_policy()
            return self.get_state()

    def set_power_profile(self, source: str, profile: str) -> dict[str, Any]:
        if source not in ("ac", "battery"):
            raise ValueError(f"Invalid power source: {source}")
        if profile not in VALID_POWER_PROFILES:
            raise ValueError(f"Invalid power profile: {profile}")
        with self._lock:
            if source == "ac":
                self.config.ac_power_profile = profile
            else:
                self.config.battery_power_profile = profile
            self._save_config()

            is_current = (source == "ac" and self.power_supply.ac_online) or (
                source == "battery" and not self.power_supply.ac_online
            )
            if is_current:
                if self.apply_hardware and self.power_manager.is_available():
                    self.power_manager.set_active_profile(profile)
                self.active_power_profile = profile
            return self.get_state()

    def set_battery_limiter(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            val = bool(enabled)
            self.config.battery_limiter = val
            if self.apply_hardware and self.capabilities.has_battery_limiter:
                ok = self.backend.write_battery_limiter(val)
                if ok:
                    self.battery_limiter = val
                    self.last_error = None
                else:
                    self.last_error = "Failed to write 80% battery charge limit."
            else:
                self.battery_limiter = val
            self._save_config()
            return self.get_state()

    def update_settings(self, settings: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "quiet_idle_pct",
            "quiet_spin_temp",
            "quiet_warm_pct",
            "quiet_warm_temp",
            "quiet_hot_pct",
            "quiet_safety_temp",
            "quiet_hysteresis",
            "quiet_guard_pct",
            "coolboost_trigger_temp",
            "coolboost_pct",
        }
        with self._lock:
            for key, value in settings.items():
                if key in allowed:
                    setattr(self.config, key, value)
            self.config.validate()
            self._save_config()
            if self.fan_mode in ("quiet", "auto"):
                self._evaluate_fan_policy()
            return self.get_state()

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "fan_mode": self.fan_mode,
                "custom_cpu_pct": self.custom_cpu_pct,
                "custom_gpu_pct": self.custom_gpu_pct,
                "applied_cpu_pct": self.applied_cpu_pct,
                "applied_gpu_pct": self.applied_gpu_pct,
                "thermal_guard_active": self.thermal_guard_active,
                "coolboost": self.config.coolboost,
                "coolboost_engaged": self.coolboost_engaged,
                "battery_limiter": self.battery_limiter,
                "ac_power_profile": self.config.ac_power_profile,
                "battery_power_profile": self.config.battery_power_profile,
                "active_power_profile": self.active_power_profile,
                "platform_profile": self.platform_profile,
                "ac_online": self.power_supply.ac_online,
                "battery_pct": self.power_supply.battery_pct,
                "battery_status": self.power_supply.battery_status,
                "cpu_temp": self.cpu_temp,
                "cpu_usage": self.cpu_usage,
                "cpu_min_temp": self.cpu_min_temp,
                "cpu_max_temp": self.cpu_max_temp,
                "gpu_available": self.gpu_metrics.available,
                "gpu_active": self.gpu_metrics.active,
                "gpu_name": self.gpu_metrics.name,
                "gpu_temp": self.gpu_metrics.temp_c if self.gpu_metrics.active else None,
                "gpu_usage": self.gpu_metrics.usage_pct if self.gpu_metrics.active else None,
                "gpu_min_temp": self.gpu_min_temp,
                "gpu_max_temp": self.gpu_max_temp,
                "igpu_available": self.igpu_metrics.available,
                "igpu_active": self.igpu_metrics.active,
                "igpu_name": self.igpu_metrics.name,
                "igpu_temp": self.igpu_metrics.temp_c if self.igpu_metrics.active else None,
                "igpu_usage": self.igpu_metrics.usage_pct if self.igpu_metrics.active else None,
                "igpu_min_temp": self.igpu_min_temp,
                "igpu_max_temp": self.igpu_max_temp,
                "cpu_rpm": self.cpu_rpm,
                "gpu_rpm": self.gpu_rpm,
                "capabilities": self.capabilities.to_dict(),
                "settings": {
                    "quiet_idle_pct": self.config.quiet_idle_pct,
                    "quiet_spin_temp": self.config.quiet_spin_temp,
                    "quiet_warm_pct": self.config.quiet_warm_pct,
                    "quiet_warm_temp": self.config.quiet_warm_temp,
                    "quiet_hot_pct": self.config.quiet_hot_pct,
                    "quiet_safety_temp": self.config.quiet_safety_temp,
                    "quiet_hysteresis": self.config.quiet_hysteresis,
                    "quiet_guard_pct": self.config.quiet_guard_pct,
                    "coolboost_trigger_temp": self.config.coolboost_trigger_temp,
                    "coolboost_pct": self.config.coolboost_pct,
                },
                "last_error": self.last_error,
            }

    def get_history(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self.history)

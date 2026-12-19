"""Sysfs backend for Linuwu-Sense (Acer WMI), hwmon sensors, and power supply."""

from __future__ import annotations

import errno
import logging
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class HardwareCapabilities:
    driver_available: bool = False
    control_path: str | None = None
    driver_variant: str | None = None  # "nitro_sense" | "predator_sense"
    has_fan_control: bool = False
    has_fan_rpm: bool = False
    has_battery_limiter: bool = False
    has_hw_coolboost: bool = False
    platform_profile_choices: list[str] = field(default_factory=list)
    product_name: str = "Acer Nitro"
    sys_vendor: str = "Acer"
    bios_version: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "driver_available": self.driver_available,
            "control_path": self.control_path,
            "driver_variant": self.driver_variant,
            "has_fan_control": self.has_fan_control,
            "has_fan_rpm": self.has_fan_rpm,
            "has_battery_limiter": self.has_battery_limiter,
            "has_hw_coolboost": self.has_hw_coolboost,
            "platform_profile_choices": list(self.platform_profile_choices),
            "product_name": self.product_name,
            "sys_vendor": self.sys_vendor,
            "bios_version": self.bios_version,
        }


@dataclass
class PowerSupplyInfo:
    ac_online: bool = True
    battery_pct: int | None = None
    battery_status: str = "Unknown"


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _read_int(path: Path) -> int | None:
    raw = _read_text(path)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


class AcerSysfsBackend:
    """Interfaces with Linuwu-Sense sysfs nodes, hwmon, DMI, and power_supply."""

    def __init__(self, sysfs_root: Path = Path("/sys")) -> None:
        self.sysfs_root = Path(sysfs_root)
        self._control_dir: Path | None = None
        self._driver_variant: str | None = None
        self._fan_hwmon_dir: Path | None = None
        self._cpu_temp_file: Path | None = None
        self.refresh_paths()

    def refresh_paths(self) -> None:
        """Re-discover sysfs nodes (safe to call after module load/reload)."""
        self._control_dir = None
        self._driver_variant = None
        base_candidates = [
            self.sysfs_root / "devices" / "platform" / "acer-wmi",
            self.sysfs_root / "module" / "linuwu_sense" / "drivers" / "platform:acer-wmi" / "acer-wmi",
        ]
        for base in base_candidates:
            for variant in ("nitro_sense", "predator_sense"):
                candidate = base / variant
                if candidate.is_dir():
                    self._control_dir = candidate
                    self._driver_variant = variant
                    break
            if self._control_dir is not None:
                break

        self._fan_hwmon_dir = self._find_fan_hwmon()
        self._cpu_temp_file = self._find_cpu_temp_file()

    def _find_fan_hwmon(self) -> Path | None:
        hwmon_root = self.sysfs_root / "class" / "hwmon"
        if not hwmon_root.is_dir():
            return None
        for entry in sorted(hwmon_root.iterdir()):
            name = (_read_text(entry / "name") or "").lower()
            if name in ("acer", "acer_wmi", "linuwu_sense", "predator_sense", "nitro_sense"):
                if (entry / "fan1_input").exists() or (entry / "fan2_input").exists():
                    return entry
        return None

    def _find_cpu_temp_file(self) -> Path | None:
        hwmon_root = self.sysfs_root / "class" / "hwmon"
        if not hwmon_root.is_dir():
            return None

        preferred_order = ("k10temp", "zenpower", "coretemp", "acpitz")
        found: dict[str, Path] = {}
        for entry in sorted(hwmon_root.iterdir()):
            name = (_read_text(entry / "name") or "").lower()
            if name in preferred_order and name not in found:
                # Prefer Tctl/Tdie/Package label when available
                fallback: Path | None = None
                for temp_file in sorted(entry.glob("temp*_input")):
                    if fallback is None:
                        fallback = temp_file
                    label_file = entry / temp_file.name.replace("_input", "_label")
                    label = (_read_text(label_file) or "").lower()
                    if any(k in label for k in ("tctl", "tdie", "package", "cpu")):
                        found[name] = temp_file
                        break
                if name not in found and fallback is not None:
                    found[name] = fallback

        for name in preferred_order:
            if name in found:
                return found[name]
        return None

    @property
    def control_dir(self) -> Path | None:
        return self._control_dir

    @property
    def platform_profile_path(self) -> Path:
        return self.sysfs_root / "firmware" / "acpi" / "platform_profile"

    @property
    def platform_profile_choices_path(self) -> Path:
        return self.sysfs_root / "firmware" / "acpi" / "platform_profile_choices"

    def get_capabilities(self) -> HardwareCapabilities:
        if self._control_dir is None or not self._control_dir.is_dir():
            self.refresh_paths()

        dmi_dir = self.sysfs_root / "devices" / "virtual" / "dmi" / "id"
        product_name = _read_text(dmi_dir / "product_name") or "Acer Nitro"
        sys_vendor = _read_text(dmi_dir / "sys_vendor") or "Acer"
        bios_version = _read_text(dmi_dir / "bios_version") or ""

        choices_raw = _read_text(self.platform_profile_choices_path) or ""
        choices = [c for c in choices_raw.split() if c]

        ctrl = self._control_dir
        has_fan_control = bool(ctrl and (ctrl / "fan_speed").exists())
        has_battery_limiter = bool(ctrl and (ctrl / "battery_limiter").exists())
        has_hw_coolboost = bool(ctrl and (ctrl / "coolboost").exists())
        has_fan_rpm = bool(self._fan_hwmon_dir and (self._fan_hwmon_dir / "fan1_input").exists())

        return HardwareCapabilities(
            driver_available=bool(ctrl and ctrl.is_dir()),
            control_path=str(ctrl) if ctrl else None,
            driver_variant=self._driver_variant,
            has_fan_control=has_fan_control,
            has_fan_rpm=has_fan_rpm,
            has_battery_limiter=has_battery_limiter,
            has_hw_coolboost=has_hw_coolboost,
            platform_profile_choices=choices,
            product_name=product_name,
            sys_vendor=sys_vendor,
            bios_version=bios_version,
        )

    def read_fan_speed_pct(self) -> tuple[int, int] | None:
        if not self._control_dir:
            return None
        raw = _read_text(self._control_dir / "fan_speed")
        if not raw or "," not in raw:
            return None
        try:
            cpu_s, gpu_s = raw.split(",", 1)
            return int(cpu_s.strip()), int(gpu_s.strip())
        except ValueError:
            return None

    def write_fan_speed_pct(self, cpu_pct: int, gpu_pct: int) -> bool:
        """Write ``CPU,GPU`` percentage (0 = auto, 1..100 = manual) to ``fan_speed``."""
        if not self._control_dir:
            return False
        path = self._control_dir / "fan_speed"
        if not path.exists():
            return False
        cpu = max(0, min(100, int(cpu_pct)))
        gpu = max(0, min(100, int(gpu_pct)))
        try:
            path.write_text(f"{cpu},{gpu}\n", encoding="utf-8")
            return True
        except OSError as exc:
            log.error("Failed writing fan_speed (%d,%d): %s", cpu, gpu, exc)
            return False

    def read_fan_rpms(self) -> tuple[int | None, int | None]:
        if self._fan_hwmon_dir is None:
            self._fan_hwmon_dir = self._find_fan_hwmon()
        if self._fan_hwmon_dir is None:
            return None, None
        cpu_rpm = _read_int(self._fan_hwmon_dir / "fan1_input")
        gpu_rpm = _read_int(self._fan_hwmon_dir / "fan2_input")
        return cpu_rpm, gpu_rpm

    def read_cpu_temp(self) -> float | None:
        if self._cpu_temp_file is None or not self._cpu_temp_file.exists():
            self._cpu_temp_file = self._find_cpu_temp_file()
        if self._cpu_temp_file is None:
            return None
        milli = _read_int(self._cpu_temp_file)
        if milli is None:
            return None
        return round(milli / 1000.0, 1)

    def read_platform_profile(self) -> str | None:
        return _read_text(self.platform_profile_path)

    def read_platform_profile_choices(self) -> list[str]:
        raw = _read_text(self.platform_profile_choices_path) or ""
        return [c for c in raw.split() if c]

    def write_platform_profile(self, profile: str) -> tuple[bool, str | None]:
        choices = self.read_platform_profile_choices()
        if not self.platform_profile_path.exists():
            return False, "platform_profile unavailable"
        if choices and profile not in choices:
            return False, f"unsupported profile: {profile}"
        try:
            self.platform_profile_path.write_text(f"{profile}\n", encoding="utf-8")
            return True, None
        except OSError as exc:
            if exc.errno in (errno.EOPNOTSUPP, errno.ENOTSUP):
                return False, "not_supported_on_battery"
            log.warning("Failed writing platform_profile=%s: %s", profile, exc)
            return False, str(exc)

    def read_battery_limiter(self) -> bool | None:
        if not self._control_dir:
            return None
        val = _read_int(self._control_dir / "battery_limiter")
        if val is None:
            return None
        return val != 0

    def write_battery_limiter(self, enabled: bool) -> bool:
        if not self._control_dir:
            return False
        path = self._control_dir / "battery_limiter"
        if not path.exists():
            return False
        try:
            path.write_text("1\n" if enabled else "0\n", encoding="utf-8")
            return True
        except OSError as exc:
            log.error("Failed writing battery_limiter=%s: %s", enabled, exc)
            return False

    def read_hw_coolboost(self) -> bool | None:
        if not self._control_dir:
            return None
        path = self._control_dir / "coolboost"
        if not path.exists():
            return None
        val = _read_int(path)
        return None if val is None else (val != 0)

    def write_hw_coolboost(self, enabled: bool) -> bool:
        if not self._control_dir:
            return False
        path = self._control_dir / "coolboost"
        if not path.exists():
            return False
        try:
            path.write_text("1\n" if enabled else "0\n", encoding="utf-8")
            return True
        except OSError as exc:
            log.warning("Failed writing coolboost=%s: %s", enabled, exc)
            return False

    def read_power_supply(self) -> PowerSupplyInfo:
        ps_root = self.sysfs_root / "class" / "power_supply"
        ac_online = True
        saw_ac = False
        battery_pct: int | None = None
        battery_status = "Unknown"

        if ps_root.is_dir():
            for entry in sorted(ps_root.iterdir()):
                ps_type = (_read_text(entry / "type") or "").lower()
                if ps_type == "mains":
                    online = _read_int(entry / "online")
                    if online is not None:
                        if not saw_ac:
                            ac_online = False
                            saw_ac = True
                        if online == 1:
                            ac_online = True
                elif ps_type == "battery" and battery_pct is None:
                    battery_pct = _read_int(entry / "capacity")
                    battery_status = _read_text(entry / "status") or "Unknown"

        return PowerSupplyInfo(
            ac_online=ac_online,
            battery_pct=battery_pct,
            battery_status=battery_status,
        )

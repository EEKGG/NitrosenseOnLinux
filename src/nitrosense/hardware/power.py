"""System power profile control via org.freedesktop.UPower.PowerProfiles (tuned-ppd)."""

from __future__ import annotations

import logging
import shutil
import subprocess

from nitrosense.config import VALID_POWER_PROFILES

log = logging.getLogger(__name__)

DBUS_SERVICE = "org.freedesktop.UPower.PowerProfiles"
DBUS_PATH = "/org/freedesktop/UPower/PowerProfiles"
DBUS_IFACE = "org.freedesktop.UPower.PowerProfiles"


class PowerProfileManager:
    """Gets/sets Linux power profiles (power-saver, balanced, performance)."""

    def __init__(self) -> None:
        self._dbus_proxy = None
        self._dbus_available = False
        self._init_dbus()

    def _init_dbus(self) -> None:
        try:
            import dbus  # type: ignore[import-untyped]

            bus = dbus.SystemBus()
            obj = bus.get_object(DBUS_SERVICE, DBUS_PATH)
            self._dbus_proxy = dbus.Interface(obj, "org.freedesktop.DBus.Properties")
            self._dbus_available = True
        except Exception:
            self._dbus_proxy = None
            self._dbus_available = False

    def is_available(self) -> bool:
        return self._dbus_available or shutil.which("busctl") is not None or shutil.which("powerprofilesctl") is not None

    def get_active_profile(self) -> str | None:
        if self._dbus_proxy is not None:
            try:
                val = str(self._dbus_proxy.Get(DBUS_IFACE, "ActiveProfile"))
                if val in VALID_POWER_PROFILES:
                    return val
            except Exception as exc:
                log.debug("D-Bus Get ActiveProfile failed: %s", exc)
                self._init_dbus()

        if shutil.which("powerprofilesctl"):
            try:
                proc = subprocess.run(
                    ["powerprofilesctl", "get"],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                    check=False,
                )
                val = proc.stdout.strip()
                if proc.returncode == 0 and val in VALID_POWER_PROFILES:
                    return val
            except (OSError, subprocess.SubprocessError):
                pass

        if shutil.which("busctl"):
            try:
                proc = subprocess.run(
                    ["busctl", "--system", "get-property", DBUS_SERVICE, DBUS_PATH, DBUS_IFACE, "ActiveProfile"],
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                    check=False,
                )
                if proc.returncode == 0:
                    parts = proc.stdout.strip().split(None, 1)
                    if len(parts) == 2:
                        val = parts[1].strip('"')
                        if val in VALID_POWER_PROFILES:
                            return val
            except (OSError, subprocess.SubprocessError):
                pass

        return None

    def set_active_profile(self, profile: str) -> bool:
        if profile not in VALID_POWER_PROFILES:
            return False

        if self._dbus_proxy is not None:
            try:
                import dbus  # type: ignore[import-untyped]

                self._dbus_proxy.Set(DBUS_IFACE, "ActiveProfile", dbus.String(profile))
                return True
            except Exception as exc:
                log.warning("D-Bus Set ActiveProfile=%s failed: %s", profile, exc)
                self._init_dbus()

        if shutil.which("powerprofilesctl"):
            try:
                proc = subprocess.run(
                    ["powerprofilesctl", "set", profile],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                if proc.returncode == 0:
                    return True
            except (OSError, subprocess.SubprocessError):
                pass

        if shutil.which("busctl"):
            try:
                proc = subprocess.run(
                    [
                        "busctl",
                        "--system",
                        "set-property",
                        DBUS_SERVICE,
                        DBUS_PATH,
                        DBUS_IFACE,
                        "ActiveProfile",
                        "s",
                        profile,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                return proc.returncode == 0
            except (OSError, subprocess.SubprocessError):
                pass

        return False

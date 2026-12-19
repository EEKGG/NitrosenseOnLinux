"""NVIDIA dGPU and AMD/Intel iGPU monitors (without waking a suspended dGPU)."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass
class GpuMetrics:
    available: bool = False
    active: bool = False
    temp_c: float | None = None
    usage_pct: float | None = None
    name: str = ""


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


def _shorten_gpu_name(raw_name: str, fallback: str) -> str:
    """Turn verbose lspci/sysfs strings into concise UI labels (e.g. 'RTX 3050', 'AMD Radeon')."""
    text = raw_name.strip()
    if not text:
        return fallback
    m_nv = re.search(r"(RTX\s*\d{3,4}(?:\s*(?:Ti|Super))?|GTX\s*\d{3,4}(?:\s*Ti)?|MX\d{3})", text, re.IGNORECASE)
    if m_nv:
        return re.sub(r"\s+", " ", m_nv.group(1)).upper().replace("TI", "Ti").replace("SUPER", "Super")
    m_radeon = re.search(r"(Radeon\s+[A-Za-z0-9]+(?:\s+[A-Za-z0-9]+)?)", text, re.IGNORECASE)
    if m_radeon:
        return f"AMD {m_radeon.group(1).strip()}"
    if "amd" in text.lower() or "ati" in text.lower():
        return "AMD Radeon"
    if "intel" in text.lower():
        m_intel = re.search(r"((?:Iris|UHD|Arc)\s+[A-Za-z0-9]+)", text, re.IGNORECASE)
        return f"Intel {m_intel.group(1)}" if m_intel else "Intel iGPU"
    return fallback


def _lspci_name_for_slot(slot: str, fallback: str) -> str:
    """Query lspci once for a PCI slot (does not wake a suspended NVIDIA dGPU)."""
    if shutil.which("lspci") is None or not slot:
        return fallback
    try:
        proc = subprocess.run(
            ["lspci", "-s", slot],
            capture_output=True,
            text=True,
            timeout=1.0,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return fallback
        line = proc.stdout.strip().splitlines()[0]
        # Prefer bracketed marketing name when present (e.g. [GeForce RTX 3050 Mobile])
        brackets = re.findall(r"\[([^\]]+)\]", line)
        for br in brackets:
            if any(tok in br for tok in ("RTX", "GTX", "Radeon", "Iris", "UHD", "Arc", "MX")):
                return _shorten_gpu_name(br, fallback)
        return _shorten_gpu_name(line, fallback)
    except (OSError, subprocess.SubprocessError):
        return fallback


def find_nvidia_pci_device(sysfs_root: Path = Path("/sys")) -> Path | None:
    """Locate the first NVIDIA VGA/3D controller under ``/sys/bus/pci/devices``."""
    pci_root = sysfs_root / "bus" / "pci" / "devices"
    if not pci_root.is_dir():
        return None
    for dev in sorted(pci_root.iterdir()):
        vendor = (_read_text(dev / "vendor") or "").lower()
        dev_class = (_read_text(dev / "class") or "").lower()
        if vendor == "0x10de" and (dev_class.startswith("0x0300") or dev_class.startswith("0x0302")):
            return dev
    return None


def find_igpu_pci_device(sysfs_root: Path = Path("/sys")) -> Path | None:
    """Locate the first AMD or Intel integrated GPU under ``/sys/bus/pci/devices``."""
    pci_root = sysfs_root / "bus" / "pci" / "devices"
    if not pci_root.is_dir():
        return None
    for dev in sorted(pci_root.iterdir()):
        vendor = (_read_text(dev / "vendor") or "").lower()
        dev_class = (_read_text(dev / "class") or "").lower()
        if vendor in ("0x1002", "0x8086") and (dev_class.startswith("0x0300") or dev_class.startswith("0x0380")):
            return dev
    return None


def _default_nvidia_smi_runner() -> str | None:
    if shutil.which("nvidia-smi") is None:
        return None
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=temperature.gpu,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if proc.returncode != 0:
            return None
        return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


class GpuMonitor:
    """Reads NVIDIA dGPU (D3cold-safe) and AMD/Intel iGPU telemetry."""

    def __init__(
        self,
        sysfs_root: Path = Path("/sys"),
        smi_runner: Callable[[], str | None] | None = None,
    ) -> None:
        self.sysfs_root = Path(sysfs_root)
        self._smi_runner = smi_runner if smi_runner is not None else _default_nvidia_smi_runner
        self._pci_dev: Path | None = find_nvidia_pci_device(self.sysfs_root)
        self._igpu_pci_dev: Path | None = find_igpu_pci_device(self.sysfs_root)
        self._igpu_hwmon_temp: Path | None = None
        self._igpu_busy_file: Path | None = None
        self._dgpu_name: str = ""
        self._igpu_name: str = ""
        self._refresh_igpu_paths()
        self._refresh_names()

    def _refresh_names(self) -> None:
        if self._pci_dev is not None:
            self._dgpu_name = _lspci_name_for_slot(self._pci_dev.name, "NVIDIA dGPU")
        else:
            self._dgpu_name = ""

        if self._igpu_pci_dev is not None:
            vendor = (_read_text(self._igpu_pci_dev / "vendor") or "").lower()
            fallback = "AMD Radeon" if vendor == "0x1002" else "Intel iGPU"
            self._igpu_name = _lspci_name_for_slot(self._igpu_pci_dev.name, fallback)
        elif self._igpu_hwmon_temp is not None:
            hw_name = (_read_text(self._igpu_hwmon_temp.parent / "name") or "").lower()
            self._igpu_name = "AMD Radeon" if "amd" in hw_name else "Intel iGPU"
        else:
            self._igpu_name = ""

    def _refresh_igpu_paths(self) -> None:
        self._igpu_hwmon_temp = None
        self._igpu_busy_file = None

        hwmon_root = self.sysfs_root / "class" / "hwmon"
        if hwmon_root.is_dir():
            for entry in sorted(hwmon_root.iterdir()):
                name = (_read_text(entry / "name") or "").lower()
                if name in ("amdgpu", "i915", "xe"):
                    temp_file = entry / "temp1_input"
                    if temp_file.exists():
                        self._igpu_hwmon_temp = temp_file
                        break

        drm_root = self.sysfs_root / "class" / "drm"
        if drm_root.is_dir():
            for card in sorted(drm_root.glob("card[0-9]*")):
                if "-" in card.name:
                    continue
                vendor = (_read_text(card / "device" / "vendor") or "").lower()
                if vendor in ("0x1002", "0x8086"):
                    busy = card / "device" / "gpu_busy_percent"
                    if busy.exists():
                        self._igpu_busy_file = busy
                        break

    def read(self) -> GpuMetrics:
        """Read NVIDIA discrete GPU metrics without waking a D3cold-suspended card."""
        if self._pci_dev is None or not self._pci_dev.exists():
            self._pci_dev = find_nvidia_pci_device(self.sysfs_root)
            self._refresh_names()

        if self._pci_dev is None:
            return GpuMetrics(available=False, active=False, name="")

        runtime_status = (_read_text(self._pci_dev / "power" / "runtime_status") or "").lower()
        # Critical: never invoke nvidia-smi while the dGPU is in D3cold/suspended,
        # because querying it would wake the GPU and drain battery.
        if runtime_status == "suspended":
            return GpuMetrics(available=True, active=False, temp_c=None, usage_pct=None, name=self._dgpu_name)

        output = self._smi_runner()
        if not output:
            return GpuMetrics(available=True, active=False, temp_c=None, usage_pct=None, name=self._dgpu_name)

        first_line = output.splitlines()[0].strip()
        parts = [p.strip() for p in first_line.split(",")]
        if len(parts) < 2:
            return GpuMetrics(available=True, active=False, temp_c=None, usage_pct=None, name=self._dgpu_name)

        try:
            temp_c = float(parts[0])
            usage_pct = float(parts[1])
        except ValueError:
            return GpuMetrics(available=True, active=False, temp_c=None, usage_pct=None, name=self._dgpu_name)

        return GpuMetrics(
            available=True,
            active=True,
            temp_c=round(temp_c, 1),
            usage_pct=round(max(0.0, min(100.0, usage_pct)), 1),
            name=self._dgpu_name,
        )

    def read_igpu(self) -> GpuMetrics:
        """Read AMD/Intel integrated GPU temperature and utilization from sysfs."""
        if self._igpu_hwmon_temp is None or not self._igpu_hwmon_temp.exists():
            self._refresh_igpu_paths()
            self._refresh_names()

        if self._igpu_hwmon_temp is None and self._igpu_busy_file is None:
            return GpuMetrics(available=False, active=False, name="")

        temp_c: float | None = None
        if self._igpu_hwmon_temp is not None:
            milli = _read_int(self._igpu_hwmon_temp)
            if milli is not None:
                temp_c = round(milli / 1000.0, 1)

        usage_pct: float | None = None
        if self._igpu_busy_file is not None and self._igpu_busy_file.exists():
            raw_busy = _read_int(self._igpu_busy_file)
            if raw_busy is not None:
                usage_pct = round(max(0.0, min(100.0, float(raw_busy))), 1)

        active = temp_c is not None or usage_pct is not None
        return GpuMetrics(
            available=True,
            active=active,
            temp_c=temp_c,
            usage_pct=usage_pct,
            name=self._igpu_name or "Integrated GPU",
        )

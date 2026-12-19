"""Hardware abstraction layer for Acer Nitro laptops on Linux."""

from .gpu import GpuMetrics, GpuMonitor
from .power import PowerProfileManager
from .sysfs import AcerSysfsBackend, HardwareCapabilities, PowerSupplyInfo

__all__ = [
    "AcerSysfsBackend",
    "GpuMetrics",
    "GpuMonitor",
    "HardwareCapabilities",
    "PowerProfileManager",
    "PowerSupplyInfo",
]

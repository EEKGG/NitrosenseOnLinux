"""Unit tests for NitroSense hardware layer, fan controller, GPU D3cold guard, and IPC."""

from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path

from nitrosense.client.ipc import DaemonClient
from nitrosense.daemon.controller import NitroSenseController
from nitrosense.daemon.server import NitroSenseServer
from nitrosense.hardware.gpu import GpuMonitor
from nitrosense.hardware.sysfs import AcerSysfsBackend


class FakePowerManager:
    def __init__(self, initial: str = "balanced") -> None:
        self.profile = initial
        self.history: list[str] = []

    def is_available(self) -> bool:
        return True

    def get_active_profile(self) -> str | None:
        return self.profile

    def set_active_profile(self, profile: str) -> bool:
        self.profile = profile
        self.history.append(profile)
        return True


def _build_fake_sysfs(root: Path, ac_online: int = 1, gpu_status: str = "suspended") -> Path:
    # DMI
    dmi = root / "devices" / "virtual" / "dmi" / "id"
    dmi.mkdir(parents=True)
    (dmi / "sys_vendor").write_text("Acer\n")
    (dmi / "product_name").write_text("Nitro AN515-46\n")
    (dmi / "bios_version").write_text("V1.19\n")

    # nitro_sense control dir
    ctrl = root / "devices" / "platform" / "acer-wmi" / "nitro_sense"
    ctrl.mkdir(parents=True)
    (ctrl / "fan_speed").write_text("0,0\n")
    (ctrl / "battery_limiter").write_text("0\n")

    # platform_profile
    acpi = root / "firmware" / "acpi"
    acpi.mkdir(parents=True)
    (acpi / "platform_profile_choices").write_text("low-power quiet balanced performance\n")
    (acpi / "platform_profile").write_text("balanced\n")

    # hwmon: acer fan rpm + k10temp cpu temp
    hm_acer = root / "class" / "hwmon" / "hwmon10"
    hm_acer.mkdir(parents=True)
    (hm_acer / "name").write_text("acer\n")
    (hm_acer / "fan1_input").write_text("2150\n")
    (hm_acer / "fan2_input").write_text("0\n")

    hm_cpu = root / "class" / "hwmon" / "hwmon6"
    hm_cpu.mkdir(parents=True)
    (hm_cpu / "name").write_text("k10temp\n")
    (hm_cpu / "temp1_label").write_text("Tctl\n")
    (hm_cpu / "temp1_input").write_text("46000\n")

    # power supply
    acad = root / "class" / "power_supply" / "ACAD"
    acad.mkdir(parents=True)
    (acad / "type").write_text("Mains\n")
    (acad / "online").write_text(f"{ac_online}\n")

    bat = root / "class" / "power_supply" / "BAT1"
    bat.mkdir(parents=True)
    (bat / "type").write_text("Battery\n")
    (bat / "capacity").write_text("92\n")
    (bat / "status").write_text("Discharging\n" if ac_online == 0 else "Charging\n")

    # NVIDIA PCI device
    gpu = root / "bus" / "pci" / "devices" / "0000:01:00.0"
    (gpu / "power").mkdir(parents=True)
    (gpu / "vendor").write_text("0x10de\n")
    (gpu / "class").write_text("0x030000\n")
    (gpu / "power" / "runtime_status").write_text(f"{gpu_status}\n")

    return root


class TestSysfsAndGpu(unittest.TestCase):
    def test_sysfs_discovery_and_reads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _build_fake_sysfs(Path(tmp))
            backend = AcerSysfsBackend(sysfs_root=root)
            caps = backend.get_capabilities()
            self.assertTrue(caps.driver_available)
            self.assertEqual(caps.driver_variant, "nitro_sense")
            self.assertTrue(caps.has_fan_control)
            self.assertTrue(caps.has_fan_rpm)
            self.assertTrue(caps.has_battery_limiter)
            self.assertFalse(caps.has_hw_coolboost)
            self.assertEqual(caps.product_name, "Nitro AN515-46")
            self.assertEqual(backend.read_fan_rpms(), (2150, 0))
            self.assertEqual(backend.read_cpu_temp(), 46.0)
            self.assertTrue(backend.write_fan_speed_pct(35, 65))
            self.assertEqual(backend.read_fan_speed_pct(), (35, 65))

    def test_gpu_suspended_does_not_call_nvidia_smi(self) -> None:
        calls = 0

        def fake_smi() -> str:
            nonlocal calls
            calls += 1
            return "51, 18"

        with tempfile.TemporaryDirectory() as tmp:
            root = _build_fake_sysfs(Path(tmp), gpu_status="suspended")
            mon = GpuMonitor(sysfs_root=root, smi_runner=fake_smi)
            metrics = mon.read()
            self.assertTrue(metrics.available)
            self.assertFalse(metrics.active)
            self.assertIsNone(metrics.temp_c)
            self.assertEqual(calls, 0, "nvidia-smi must NOT be invoked while dGPU is suspended")

    def test_gpu_active_parses_nvidia_smi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _build_fake_sysfs(Path(tmp), gpu_status="active")
            mon = GpuMonitor(sysfs_root=root, smi_runner=lambda: "54.0, 23")
            metrics = mon.read()
            self.assertTrue(metrics.available)
            self.assertTrue(metrics.active)
            self.assertEqual(metrics.temp_c, 54.0)
            self.assertEqual(metrics.usage_pct, 23.0)

    def test_igpu_reads_amdgpu_temp_and_busy_percent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _build_fake_sysfs(Path(tmp), gpu_status="suspended")
            # Add fake amdgpu hwmon + drm card1 busy percent
            hm_igpu = root / "class" / "hwmon" / "hwmon5"
            hm_igpu.mkdir(parents=True)
            (hm_igpu / "name").write_text("amdgpu\n")
            (hm_igpu / "temp1_input").write_text("47000\n")

            card1 = root / "class" / "drm" / "card1" / "device"
            card1.mkdir(parents=True)
            (card1 / "vendor").write_text("0x1002\n")
            (card1 / "gpu_busy_percent").write_text("14\n")

            mon = GpuMonitor(sysfs_root=root, smi_runner=lambda: "0, 0")
            igpu = mon.read_igpu()
            self.assertTrue(igpu.available)
            self.assertTrue(igpu.active)
            self.assertEqual(igpu.temp_c, 47.0)
            self.assertEqual(igpu.usage_pct, 14.0)
            self.assertTrue(len(igpu.name) > 0)

    def test_controller_records_both_dgpu_and_igpu_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            root = _build_fake_sysfs(tmp_path / "sys", gpu_status="active")
            hm_igpu = root / "class" / "hwmon" / "hwmon5"
            hm_igpu.mkdir(parents=True)
            (hm_igpu / "name").write_text("amdgpu\n")
            (hm_igpu / "temp1_input").write_text("43000\n")
            card1 = root / "class" / "drm" / "card1" / "device"
            card1.mkdir(parents=True)
            (card1 / "vendor").write_text("0x1002\n")
            (card1 / "gpu_busy_percent").write_text("9\n")

            ctrl = NitroSenseController(
                backend=AcerSysfsBackend(sysfs_root=root),
                gpu_monitor=GpuMonitor(sysfs_root=root, smi_runner=lambda: "55, 42"),
                power_manager=FakePowerManager(),
                config_path=tmp_path / "config.json",
                persist_config=False,
                apply_hardware=False,
            )
            st = ctrl.sample_once()
            self.assertEqual(st["gpu_temp"], 55.0)
            self.assertEqual(st["igpu_temp"], 43.0)
            self.assertEqual(st["igpu_usage"], 9.0)
            self.assertEqual(st["igpu_min_temp"], 43.0)
            self.assertEqual(st["igpu_max_temp"], 43.0)

            hist = ctrl.get_history()
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0]["gpu_temp"], 55.0)
            self.assertEqual(hist[0]["igpu_temp"], 43.0)
            self.assertEqual(hist[0]["igpu_usage"], 9.0)

    def test_monitor_graph_hover_mapping_and_gpu_switch(self) -> None:
        import time
        from PySide6.QtCore import QPointF, QRectF
        from PySide6.QtWidgets import QApplication
        from nitrosense.ui.widgets.monitor_graph import MonitorGraph

        app = QApplication.instance() or QApplication([])
        g = MonitorGraph()
        now = time.time()
        history = [
            {"ts": now - (10 - i), "cpu_temp": 45 + i, "cpu_usage": 20 + i, "gpu_temp": 50 + i, "gpu_usage": 30, "igpu_temp": 42 + i, "igpu_usage": 10}
            for i in range(10)
        ]
        g.update_data({"cpu_temp": 54, "cpu_usage": 29, "gpu_available": True, "gpu_active": True, "igpu_available": True, "igpu_active": True}, history)
        g._cpu_plot_rect = QRectF(0, 20, 476, 80)
        g._gpu_plot_rect = QRectF(0, 130, 476, 80)

        # Far right should map to last sample (index 9)
        row, idx = g.sample_index_at(QPointF(475.0, 50.0))
        self.assertEqual(row, "cpu")
        self.assertEqual(idx, 9)

        row_g, idx_g = g.sample_index_at(QPointF(475.0, 160.0))
        self.assertEqual(row_g, "gpu")
        self.assertEqual(idx_g, 9)

        # Empty left side before history starts should return None
        row_e, idx_e = g.sample_index_at(QPointF(10.0, 50.0))
        self.assertIsNone(row_e)
        self.assertIsNone(idx_e)

        # GPU switcher toggles cleanly
        self.assertEqual(g.gpu_source, "dgpu")
        g.set_gpu_source("igpu")
        self.assertEqual(g.gpu_source, "igpu")
        _ = app


class TestControllerAndIpc(unittest.TestCase):
    def _make_controller(self, tmp: Path, ac_online: int = 1) -> tuple[NitroSenseController, Path, FakePowerManager]:
        root = _build_fake_sysfs(tmp / "sys", ac_online=ac_online)
        backend = AcerSysfsBackend(sysfs_root=root)
        gpu_mon = GpuMonitor(sysfs_root=root, smi_runner=lambda: "50, 10")
        pwr = FakePowerManager()
        ctrl = NitroSenseController(
            backend=backend,
            gpu_monitor=gpu_mon,
            power_manager=pwr,
            config_path=tmp / "config.json",
            persist_config=True,
            apply_hardware=True,
        )
        return ctrl, root, pwr

    def test_always_boots_in_auto_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctrl, root, _ = self._make_controller(Path(tmp))
            self.assertEqual(ctrl.get_state()["fan_mode"], "auto")
            self.assertEqual((root / "devices/platform/acer-wmi/nitro_sense/fan_speed").read_text().strip(), "0,0")

    def test_quiet_mode_sets_profile_first_and_thermal_guard_hysteresis(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctrl, root, _ = self._make_controller(Path(tmp))
            fan_file = root / "devices/platform/acer-wmi/nitro_sense/fan_speed"
            prof_file = root / "firmware/acpi/platform_profile"
            temp_file = root / "class/hwmon/hwmon6/temp1_input"

            # Cool CPU -> quiet profile + minimum non-auto speed (1,1)
            temp_file.write_text("45000\n")
            ctrl.sample_once()
            ctrl.set_fan_mode("quiet")
            self.assertEqual(prof_file.read_text().strip(), "quiet")
            self.assertEqual(fan_file.read_text().strip(), "1,1")
            self.assertFalse(ctrl.thermal_guard_active)

            # Warm CPU (62°C) -> 20,20
            temp_file.write_text("62000\n")
            ctrl.sample_once()
            self.assertEqual(fan_file.read_text().strip(), "20,20")

            # Hot CPU (90°C >= 88°C) -> thermal guard engages
            temp_file.write_text("90000\n")
            st = ctrl.sample_once()
            self.assertTrue(st["thermal_guard_active"])
            self.assertEqual(fan_file.read_text().strip(), "80,80")
            self.assertEqual(prof_file.read_text().strip(), "balanced")

            # Still above release (88 - 8 = 80°C) -> guard stays active
            temp_file.write_text("83000\n")
            st = ctrl.sample_once()
            self.assertTrue(st["thermal_guard_active"])
            self.assertEqual(fan_file.read_text().strip(), "80,80")

            # Drops below release (75°C <= 80°C) -> guard releases, back to quiet
            temp_file.write_text("75000\n")
            st = ctrl.sample_once()
            self.assertFalse(st["thermal_guard_active"])
            self.assertEqual(prof_file.read_text().strip(), "quiet")
            self.assertEqual(fan_file.read_text().strip(), "45,45")

    def test_custom_mode_never_triggers_thermal_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctrl, root, _ = self._make_controller(Path(tmp))
            fan_file = root / "devices/platform/acer-wmi/nitro_sense/fan_speed"
            temp_file = root / "class/hwmon/hwmon6/temp1_input"

            ctrl.set_custom_fans(15, 25)
            temp_file.write_text("95000\n")
            st = ctrl.sample_once()
            self.assertFalse(st["thermal_guard_active"])
            self.assertEqual(fan_file.read_text().strip(), "15,25")

    def test_ac_battery_power_profile_switching(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctrl, root, pwr = self._make_controller(Path(tmp), ac_online=1)
            ctrl.set_power_profile("ac", "performance")
            ctrl.set_power_profile("battery", "power-saver")
            self.assertEqual(pwr.profile, "performance")

            # Unplug AC
            (root / "class/power_supply/ACAD/online").write_text("0\n")
            ctrl.sample_once()
            self.assertEqual(pwr.profile, "power-saver")

            # Plug AC back in
            (root / "class/power_supply/ACAD/online").write_text("1\n")
            ctrl.sample_once()
            self.assertEqual(pwr.profile, "performance")

    def test_external_power_profile_change_syncs_current_source_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctrl, _, pwr = self._make_controller(Path(tmp), ac_online=0)
            ctrl.set_power_profile("ac", "performance")
            ctrl.set_power_profile("battery", "balanced")

            # Simulate KDE Plasma changing battery profile externally to power-saver
            pwr.profile = "power-saver"
            st = ctrl.sample_once()
            self.assertEqual(st["active_power_profile"], "power-saver")
            self.assertEqual(st["battery_power_profile"], "power-saver")
            # AC stored profile must remain untouched
            self.assertEqual(st["ac_power_profile"], "performance")

    def test_unix_socket_ipc_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ctrl, _, _ = self._make_controller(tmp_path)
            sock_path = tmp_path / "daemon.sock"
            server = NitroSenseServer(ctrl, socket_path=sock_path, poll_interval=5.0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # Wait briefly for socket creation
                import time

                for _ in range(30):
                    if sock_path.exists():
                        break
                    time.sleep(0.05)

                client = DaemonClient(socket_path=sock_path)
                st = client.get_state()
                self.assertTrue(st["daemon_connected"])
                self.assertEqual(st["fan_mode"], "auto")

                st2 = client.set_custom_fans(40, 70)
                self.assertEqual(st2["fan_mode"], "custom")
                self.assertEqual(st2["custom_cpu_pct"], 40)
                self.assertEqual(st2["custom_gpu_pct"], 70)

                st3 = client.set_battery_limiter(True)
                self.assertTrue(st3["battery_limiter"])

                st4 = client.set_fan_mode("max")
                self.assertEqual(st4["applied_cpu_pct"], 100)
                self.assertEqual(st4["applied_gpu_pct"], 100)
            finally:
                server.stop()
                thread.join(timeout=2.0)


class TestShortcuts(unittest.TestCase):
    def test_qt_key_event_to_kde_shortcut(self) -> None:
        from PySide6.QtCore import Qt
        from nitrosense.client.shortcuts import qt_key_event_to_kde_shortcut

        no_mod = Qt.KeyboardModifier.NoModifier
        self.assertEqual(qt_key_event_to_kde_shortcut(Qt.Key.Key_Launch1, no_mod), "Launch (1)")
        self.assertEqual(qt_key_event_to_kde_shortcut(Qt.Key.Key_F15, no_mod), "F15")
        self.assertEqual(
            qt_key_event_to_kde_shortcut(
                Qt.Key.Key_N,
                Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier,
            ),
            "Ctrl+Alt+N",
        )
        # Lone modifiers and unknown keys must be ignored
        self.assertIsNone(qt_key_event_to_kde_shortcut(Qt.Key.Key_Shift, Qt.KeyboardModifier.ShiftModifier))
        self.assertIsNone(qt_key_event_to_kde_shortcut(Qt.Key.Key_Control, Qt.KeyboardModifier.ControlModifier))
        self.assertIsNone(qt_key_event_to_kde_shortcut(Qt.Key.Key_Meta, Qt.KeyboardModifier.MetaModifier))
        self.assertIsNone(qt_key_event_to_kde_shortcut(Qt.Key.Key_unknown, no_mod))

    def test_shortcut_to_qt_key_int(self) -> None:
        from nitrosense.client.shortcuts import shortcut_to_qt_key_int

        self.assertEqual(shortcut_to_qt_key_int("Launch (1)"), 16777379)
        self.assertEqual(shortcut_to_qt_key_int("Ctrl+Alt+T"), 201326676)
        self.assertIsNone(shortcut_to_qt_key_int(""))

    def test_ensure_user_desktop_files_and_read_shortcut(self) -> None:
        from nitrosense.client.shortcuts import ensure_user_desktop_files, read_kde_shortcut

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            desktop_path = ensure_user_desktop_files(repo_root=Path(__file__).resolve().parents[1], autostart=True, home_dir=fake_home)
            self.assertTrue(desktop_path.exists())
            content = desktop_path.read_text(encoding="utf-8")
            self.assertIn("X-KDE-GlobalAccel-CommandShortcut=true", content)
            self.assertIn("--toggle", content)
            self.assertTrue((fake_home / ".config" / "autostart" / "nitrosense-autostart.desktop").exists())

            rc = fake_home / ".config" / "kglobalshortcutsrc"
            rc.parent.mkdir(parents=True, exist_ok=True)
            rc.write_text("[services][nitrosense.desktop]\n_launch=Launch (1)\n", encoding="utf-8")
            self.assertEqual(read_kde_shortcut(config_path=rc), "Launch (1)")

            # Stale Plasma 5 format should NOT be mistaken for active Plasma 6 binding
            rc.write_text("[nitrosense.desktop]\n_launch=Launch (4),none,NitroSense\n", encoding="utf-8")
            self.assertEqual(read_kde_shortcut(config_path=rc), "")


if __name__ == "__main__":
    unittest.main()

"""Settings dialog: Battery 80% limiter, Quiet thermal guard tuning, live Nitro key capture, diagnostics."""

from __future__ import annotations

import platform
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from nitrosense.client.ipc import DaemonClient
from nitrosense.client.shortcuts import (
    qt_key_event_to_kde_shortcut,
    read_kde_shortcut,
    save_kde_shortcut,
)
from nitrosense.config import UiConfig
from nitrosense.ui.theme import ACCENT_RED_BRIGHT, OK_GREEN, TEXT_MUTED, TEXT_SECONDARY, WARN_AMBER
from nitrosense.ui.widgets.toggle_switch import ToggleSwitch


class SettingsDialog(QDialog):
    """NitroSense settings dialog with live keyboard shortcut capture."""

    def __init__(
        self,
        client: DaemonClient,
        state: dict[str, Any],
        ui_config: UiConfig | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.client = client
        self._state = state
        self.ui_config = ui_config or UiConfig.load()
        self._capturing_key: bool = False

        self.setWindowTitle("NitroSense Settings")
        self.setModal(True)
        self.setMinimumWidth(540)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(14)

        title = QLabel("SETTINGS")
        title.setStyleSheet("font-size: 16px; font-weight: 700; letter-spacing: 3px;")
        root.addWidget(title)

        # --- Battery 80% limiter card ---
        batt_card = self._make_card()
        batt_lay = QVBoxLayout(batt_card)
        batt_lay.setContentsMargins(14, 12, 14, 12)
        batt_lay.setSpacing(6)

        batt_row = QHBoxLayout()
        batt_lbl = QLabel("Battery Charge Limit (80%)")
        batt_lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
        self.batt_switch = ToggleSwitch(bool(state.get("battery_limiter", False)))
        self.batt_switch.toggled_value.connect(self._on_battery_limiter_toggled)
        batt_row.addWidget(batt_lbl)
        batt_row.addStretch()
        batt_row.addWidget(self.batt_switch)
        batt_lay.addLayout(batt_row)

        batt_note = QLabel(
            "Caps charging around 80% to preserve battery health. "
            "Note: This setting is stored in the Embedded Controller (EC) and also persists in Windows NitroSense."
        )
        batt_note.setWordWrap(True)
        batt_note.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        batt_lay.addWidget(batt_note)
        root.addWidget(batt_card)

        # --- Quiet mode tuning card ---
        quiet_card = self._make_card()
        quiet_lay = QVBoxLayout(quiet_card)
        quiet_lay.setContentsMargins(14, 12, 14, 12)
        quiet_lay.setSpacing(8)

        q_title = QLabel("Quiet Mode Thermal Guard & Curve")
        q_title.setStyleSheet("font-weight: 700; font-size: 13px;")
        quiet_lay.addWidget(q_title)

        q_note = QLabel(
            "Automatic thermal guard is active only in Quiet mode; Custom (Manual) mode is never overridden."
        )
        q_note.setWordWrap(True)
        q_note.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        quiet_lay.addWidget(q_note)

        settings = state.get("settings") or {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)

        self.idle_pct_spin = QSpinBox()
        self.idle_pct_spin.setRange(1, 30)
        self.idle_pct_spin.setSuffix(" %")
        self.idle_pct_spin.setValue(int(settings.get("quiet_idle_pct", 1)))

        self.spin_temp_spin = QSpinBox()
        self.spin_temp_spin.setRange(40, 80)
        self.spin_temp_spin.setSuffix(" °C")
        self.spin_temp_spin.setValue(int(settings.get("quiet_spin_temp", 58)))

        self.safety_temp_spin = QSpinBox()
        self.safety_temp_spin.setRange(70, 96)
        self.safety_temp_spin.setSuffix(" °C")
        self.safety_temp_spin.setValue(int(settings.get("quiet_safety_temp", 88)))

        self.guard_pct_spin = QSpinBox()
        self.guard_pct_spin.setRange(60, 100)
        self.guard_pct_spin.setSuffix(" %")
        self.guard_pct_spin.setValue(int(settings.get("quiet_guard_pct", 80)))

        grid.addWidget(QLabel("Idle minimum fan speed:"), 0, 0)
        grid.addWidget(self.idle_pct_spin, 0, 1)
        grid.addWidget(QLabel("Fan ramp-up threshold:"), 1, 0)
        grid.addWidget(self.spin_temp_spin, 1, 1)
        grid.addWidget(QLabel("Thermal guard threshold:"), 2, 0)
        grid.addWidget(self.safety_temp_spin, 2, 1)
        grid.addWidget(QLabel("Thermal guard fan speed:"), 3, 0)
        grid.addWidget(self.guard_pct_spin, 3, 1)
        quiet_lay.addLayout(grid)
        root.addWidget(quiet_card)

        # --- Nitro key shortcut card (live capture) ---
        key_card = self._make_card()
        key_lay = QVBoxLayout(key_card)
        key_lay.setContentsMargins(14, 12, 14, 12)
        key_lay.setSpacing(8)

        k_row = QHBoxLayout()
        k_title = QLabel("Physical Nitro (N) Key Shortcut")
        k_title.setStyleSheet("font-weight: 700; font-size: 13px;")
        self.bind_btn = QPushButton("Set Shortcut")
        self.bind_btn.setObjectName("SecondaryBtn")
        self.bind_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bind_btn.clicked.connect(self._toggle_key_capture)
        k_row.addWidget(k_title)
        k_row.addStretch()
        k_row.addWidget(self.bind_btn)
        key_lay.addLayout(k_row)

        active_shortcut = read_kde_shortcut() or self.ui_config.nitro_shortcut
        if active_shortcut:
            shortcut_text = f"Active shortcut: {active_shortcut}"
            shortcut_color = OK_GREEN
        else:
            shortcut_text = "Not set — click the button and press your Nitro key (or any shortcut)."
            shortcut_color = TEXT_SECONDARY

        self.bind_status = QLabel(shortcut_text)
        self.bind_status.setWordWrap(True)
        self.bind_status.setStyleSheet(f"color: {shortcut_color}; font-size: 11px; font-weight: 600;")
        key_lay.addWidget(self.bind_status)
        root.addWidget(key_card)

        # --- Diagnostics card ---
        diag_card = self._make_card()
        diag_lay = QVBoxLayout(diag_card)
        diag_lay.setContentsMargins(14, 12, 14, 12)
        diag_lay.setSpacing(4)

        d_title = QLabel("System & Driver Status")
        d_title.setStyleSheet("font-weight: 700; font-size: 13px;")
        diag_lay.addWidget(d_title)

        caps = state.get("capabilities") or {}
        daemon_ok = bool(state.get("daemon_connected", False))
        driver_ok = bool(caps.get("driver_available", False))
        model = caps.get("product_name", "Acer Nitro")
        bios = caps.get("bios_version", "")
        kver = platform.release()

        self._add_diag_row(diag_lay, "Device:", f"{model} (BIOS {bios})" if bios else str(model), TEXT_SECONDARY)
        self._add_diag_row(diag_lay, "Kernel:", kver, TEXT_SECONDARY)
        self._add_diag_row(
            diag_lay,
            "Linuwu-Sense driver:",
            "Active" if driver_ok else "Not installed (preview/read-only)",
            OK_GREEN if driver_ok else WARN_AMBER,
        )
        self._add_diag_row(
            diag_lay,
            "Background daemon:",
            "Connected (nitrosense-daemon)" if daemon_ok else "Disconnected",
            OK_GREEN if daemon_ok else WARN_AMBER,
        )
        self._add_diag_row(
            diag_lay,
            "Fan RPM sensor:",
            "Available" if caps.get("has_fan_rpm") else "Waiting for driver",
            OK_GREEN if caps.get("has_fan_rpm") else TEXT_MUTED,
        )
        self._add_diag_row(
            diag_lay,
            "CoolBoost mode:",
            "Hardware" if caps.get("has_hw_coolboost") else "Smart software boost",
            TEXT_SECONDARY,
        )
        root.addWidget(diag_card)

        # --- Footer buttons ---
        btns = QHBoxLayout()
        btns.addStretch()
        cancel_btn = QPushButton("Close")
        cancel_btn.setObjectName("SecondaryBtn")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.clicked.connect(self._on_save)
        btns.addWidget(cancel_btn)
        btns.addWidget(save_btn)
        root.addLayout(btns)

    def _make_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("NitroCard")
        return card

    def _add_diag_row(self, layout: QVBoxLayout, label: str, value: str, color: str) -> None:
        row = QHBoxLayout()
        lbl = QLabel(label)
        lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        val = QLabel(value)
        val.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 600;")
        row.addWidget(lbl)
        row.addStretch()
        row.addWidget(val)
        layout.addLayout(row)

    def _on_battery_limiter_toggled(self, enabled: bool) -> None:
        self.client.set_battery_limiter(enabled)

    def _repo_root_hint(self) -> Path | None:
        candidate = Path(__file__).resolve().parents[3]
        return candidate if (candidate / "packaging" / "nitrosense.desktop").exists() else None

    def _start_key_capture(self) -> None:
        self._capturing_key = True
        self.bind_btn.setText("Press a key... (Esc to cancel)")
        self.bind_btn.setObjectName("CaptureBtnActive")
        self.bind_btn.style().unpolish(self.bind_btn)
        self.bind_btn.style().polish(self.bind_btn)
        self.bind_status.setText("Press the Nitro (N) key or your desired shortcut on the keyboard...")
        self.bind_status.setStyleSheet(f"color: {WARN_AMBER}; font-size: 11px; font-weight: 600;")
        self.grabKeyboard()

    def _stop_key_capture(self) -> None:
        if self._capturing_key:
            self._capturing_key = False
            self.releaseKeyboard()
        self.bind_btn.setText("Set Shortcut")
        self.bind_btn.setObjectName("SecondaryBtn")
        self.bind_btn.style().unpolish(self.bind_btn)
        self.bind_btn.style().polish(self.bind_btn)

    def _toggle_key_capture(self) -> None:
        if self._capturing_key:
            self._stop_key_capture()
            active = read_kde_shortcut() or self.ui_config.nitro_shortcut
            if active:
                self.bind_status.setText(f"Active shortcut: {active}")
                self.bind_status.setStyleSheet(f"color: {OK_GREEN}; font-size: 11px; font-weight: 600;")
            else:
                self.bind_status.setText("Shortcut capture cancelled.")
                self.bind_status.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        else:
            self._start_key_capture()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if not self._capturing_key:
            super().keyPressEvent(event)
            return

        event.accept()
        if event.key() == Qt.Key.Key_Escape:
            self._toggle_key_capture()
            return

        if event.key() in (Qt.Key.Key_unknown, 0):
            scan = event.nativeScanCode()
            self._stop_key_capture()
            self.bind_status.setText(
                f"This key is not mapped in Linux yet (nativeScanCode={scan}). "
                "Run 'sudo ./scripts/install.sh' first to install the AN515-46 hwdb keymap."
            )
            self.bind_status.setStyleSheet(f"color: {WARN_AMBER}; font-size: 11px; font-weight: 600;")
            return

        shortcut = qt_key_event_to_kde_shortcut(event.key(), event.modifiers())
        if shortcut is None:
            # Lone modifier (Shift/Ctrl/Alt/Meta): keep waiting for the main key
            return

        self._stop_key_capture()
        ok, msg = save_kde_shortcut(shortcut, repo_root=self._repo_root_hint())
        if ok:
            self.ui_config.nitro_shortcut = shortcut
            self.ui_config.save()
            self.bind_status.setText(msg)
            self.bind_status.setStyleSheet(f"color: {OK_GREEN}; font-size: 11px; font-weight: 600;")
        else:
            self.bind_status.setText(f"Error: {msg}")
            self.bind_status.setStyleSheet(f"color: {ACCENT_RED_BRIGHT}; font-size: 11px; font-weight: 600;")

    def _on_save(self) -> None:
        self._stop_key_capture()
        settings = {
            "quiet_idle_pct": self.idle_pct_spin.value(),
            "quiet_spin_temp": self.spin_temp_spin.value(),
            "quiet_safety_temp": self.safety_temp_spin.value(),
            "quiet_guard_pct": self.guard_pct_spin.value(),
        }
        self.client.update_settings(settings)
        self.accept()

    def reject(self) -> None:
        self._stop_key_capture()
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._stop_key_capture()
        super().closeEvent(event)

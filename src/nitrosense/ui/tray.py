"""KDE Plasma system tray integration for NitroSense."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtGui import QAction, QActionGroup, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget


class NitroTrayIcon(QSystemTrayIcon):
    """System tray icon allowing quick fan mode switching and window toggle."""

    def __init__(
        self,
        icon: QIcon,
        on_toggle_window: Callable[[], None],
        on_set_mode: Callable[[str], None],
        on_quit: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(icon, parent)
        self._on_toggle_window = on_toggle_window
        self._on_set_mode = on_set_mode
        self._on_quit = on_quit

        menu = QMenu()
        self.toggle_action = QAction("Show / Hide NitroSense", menu)
        self.toggle_action.triggered.connect(self._on_toggle_window)
        menu.addAction(self.toggle_action)
        menu.addSeparator()

        self._mode_group = QActionGroup(menu)
        self._mode_group.setExclusive(True)
        self._mode_actions: dict[str, QAction] = {}
        for mode_key, label in (
            ("auto", "Auto"),
            ("quiet", "Quiet"),
            ("max", "Max"),
            ("custom", "Custom"),
        ):
            act = QAction(label, menu)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, m=mode_key: self._on_set_mode(m))
            self._mode_group.addAction(act)
            menu.addAction(act)
            self._mode_actions[mode_key] = act

        menu.addSeparator()
        quit_action = QAction("Quit", menu)
        quit_action.triggered.connect(self._on_quit)
        menu.addAction(quit_action)

        self.setContextMenu(menu)
        self.setToolTip("NitroSense")
        self.activated.connect(self._handle_activated)

    def _handle_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._on_toggle_window()

    def update_state(self, state: dict[str, Any]) -> None:
        mode = state.get("fan_mode", "auto")
        if mode in self._mode_actions:
            self._mode_actions[mode].setChecked(True)

        cpu_t = state.get("cpu_temp")
        gpu_t = state.get("gpu_temp") if state.get("gpu_active") else None
        mode_labels = {"auto": "Auto", "quiet": "Quiet", "max": "Max", "custom": "Custom"}
        cpu_str = f"{int(round(cpu_t))}°C" if cpu_t is not None else "--"
        gpu_str = f"{int(round(gpu_t))}°C" if gpu_t is not None else "sleeping"
        self.setToolTip(f"NitroSense ({mode_labels.get(mode, mode)}) — CPU: {cpu_str} | GPU: {gpu_str}")

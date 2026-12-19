"""Main NitroSense desktop window matching the dark/red Acer NitroSense aesthetic."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSlider,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from nitrosense.client.ipc import DaemonClient
from nitrosense.config import UiConfig
from nitrosense.ui.settings_dialog import SettingsDialog
from nitrosense.ui.theme import ACCENT_RED_BRIGHT, TEXT_MUTED, TEXT_PRIMARY, TEXT_SECONDARY
from nitrosense.ui.tray import NitroTrayIcon
from nitrosense.ui.widgets.fan_gauge import FanGauge
from nitrosense.ui.widgets.monitor_graph import MonitorGraph
from nitrosense.ui.widgets.toggle_switch import ToggleSwitch


def _make_vector_icon(kind: str, color: str, size: int = 18) -> QIcon:
    """Crisp minimal vector icons for fan modes, power plans, and header controls."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    s = float(size)
    c = s / 2.0

    if kind == "fan_auto":
        p.drawEllipse(int(c - 5.5), int(c - 5.5), 11, 11)
        p.setBrush(QColor(color))
        p.drawEllipse(int(c - 1.5), int(c - 1.5), 3, 3)
        p.drawText(int(c + 1), int(s - 1), "A")
    elif kind == "fan_quiet":
        # Crescent moon / quiet leaf
        path = QPainterPath()
        path.moveTo(c + 3.5, 3.0)
        path.cubicTo(2.0, 4.0, 2.0, s - 4.0, c + 4.0, s - 3.5)
        path.cubicTo(c - 1.5, s - 6.0, c - 1.5, 6.0, c + 3.5, 3.0)
        p.drawPath(path)
    elif kind == "fan_max":
        for deg in (0, 60, 120, 180, 240, 300):
            p.save()
            p.translate(c, c)
            p.rotate(deg)
            p.drawLine(0, -2, 3, -6.5)
            p.restore()
        p.drawEllipse(int(c - 2), int(c - 2), 4, 4)
    elif kind == "fan_custom":
        # Minimal horizontal sliders icon
        for y, knob_x in ((4.8, 6.5), (9.0, 12.0), (13.2, 8.0)):
            p.drawLine(int(2.5), int(y), int(s - 2.5), int(y))
            p.setBrush(QColor(color))
            p.drawEllipse(int(knob_x - 1.8), int(y - 1.8), 3.6, 3.6)
    elif kind == "pwr_saver":
        p.drawArc(3, 3, int(s - 6), int(s - 6), 45 * 16, 250 * 16)
        p.drawLine(int(c), int(c), int(c - 3), int(c - 3.5))
    elif kind == "pwr_balanced":
        p.drawArc(3, 3, int(s - 6), int(s - 6), -30 * 16, 240 * 16)
        p.drawLine(int(c), int(c), int(c), int(4.5))
    elif kind == "pwr_perf":
        p.drawArc(3, 3, int(s - 6), int(s - 6), -30 * 16, 240 * 16)
        p.drawLine(int(c), int(c), int(c + 4), int(c - 3.5))
    elif kind == "gear":
        # Crisp cogwheel icon with 8 outer teeth and hollow center
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        for deg in range(0, 360, 45):
            p.save()
            p.translate(c, c)
            p.rotate(deg)
            p.drawRoundedRect(-2, -int(c - 1.2), 4, 4, 1, 1)
            p.restore()
        p.drawEllipse(int(c - 5.2), int(c - 5.2), 10, 10)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.drawEllipse(int(c - 2.4), int(c - 2.4), 5, 5)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    elif kind == "info":
        p.drawEllipse(2, 2, int(s - 4), int(s - 4))
        p.drawPoint(int(c), int(c - 3.5))
        p.drawLine(int(c), int(c - 0.5), int(c), int(c + 4.0))
    p.end()
    return QIcon(pm)


def load_app_icon() -> QIcon:
    asset = Path(__file__).resolve().parent / "assets" / "nitrosense.svg"
    if asset.exists():
        return QIcon(str(asset))
    return _make_vector_icon("fan_max", ACCENT_RED_BRIGHT, 64)


class MainWindow(QMainWindow):
    """Main NitroSense control panel window."""

    def __init__(
        self,
        client: DaemonClient,
        ui_config: UiConfig | None = None,
        enable_tray: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.client = client
        self.ui_config = ui_config or UiConfig.load()
        self._state: dict[str, Any] = {}
        self._selected_power_tab: str = "ac"
        self._power_tab_user_chosen: bool = False
        self._quitting: bool = False
        self._drag_pos: QPoint | None = None
        self.tray: NitroTrayIcon | None = None

        self.setWindowTitle("NitroSense")
        self.setWindowIcon(load_app_icon())
        self.resize(1040, 700)
        self.setMinimumSize(900, 660)

        central = QWidget()
        self.setCentralWidget(central)
        main_lay = QVBoxLayout(central)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # --- Header bar ---
        main_lay.addWidget(self._build_header())

        # --- Body ---
        body = QWidget()
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(16, 12, 16, 14)
        body_lay.setSpacing(12)

        # Optional status banner (shown when daemon/driver isn't yet installed)
        self.status_banner = self._build_status_banner()
        body_lay.addWidget(self.status_banner)

        # Top card: Fan Control
        body_lay.addWidget(self._build_fan_card(), stretch=6)

        # Bottom row: Power Plan (left) + Monitoring (right)
        bottom = QHBoxLayout()
        bottom.setSpacing(12)
        bottom.addWidget(self._build_power_card(), stretch=3)
        bottom.addWidget(self._build_monitor_card(), stretch=7)
        body_lay.addLayout(bottom, stretch=5)

        main_lay.addWidget(body, stretch=1)

        # Debounce timer for manual fan sliders
        self._slider_debounce = QTimer(self)
        self._slider_debounce.setSingleShot(True)
        self._slider_debounce.setInterval(100)
        self._slider_debounce.timeout.connect(self._send_custom_fans)

        # Tray icon
        if enable_tray and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = NitroTrayIcon(
                icon=load_app_icon(),
                on_toggle_window=self.toggle_visibility,
                on_set_mode=self._on_fan_mode_clicked,
                on_quit=self.quit_app,
                parent=self,
            )
            self.tray.show()

        # Polling timer (1s)
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(1000)
        self._poll_timer.timeout.connect(self.refresh_state)
        self.refresh_state()
        self._poll_timer.start()

    def _build_header(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("HeaderBar")
        bar.setFixedHeight(50)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(18, 0, 18, 0)
        lay.setSpacing(0)

        # Equal-width left and right containers keep NITROSENSE dead-centered
        left_wrap = QWidget()
        left_wrap.setFixedWidth(130)
        left_lay = QHBoxLayout(left_wrap)
        left_lay.setContentsMargins(0, 0, 0, 0)
        brand = QLabel("acer")
        brand.setObjectName("BrandWordmark")
        left_lay.addWidget(brand, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        title = QLabel("NITROSENSE")
        title.setObjectName("AppTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        right_wrap = QWidget()
        right_wrap.setFixedWidth(130)
        right_lay = QHBoxLayout(right_wrap)
        right_lay.setContentsMargins(0, 0, 0, 0)
        self.settings_btn = QPushButton("  Settings")
        self.settings_btn.setObjectName("HeaderSettingsBtn")
        self.settings_btn.setFixedHeight(30)
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.setIcon(_make_vector_icon("gear", TEXT_SECONDARY, 16))
        self.settings_btn.setIconSize(QSize(16, 16))
        self.settings_btn.setToolTip("Settings")
        self.settings_btn.clicked.connect(self.open_settings)
        right_lay.addWidget(self.settings_btn, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        lay.addWidget(left_wrap)
        lay.addStretch()
        lay.addWidget(title)
        lay.addStretch()
        lay.addWidget(right_wrap)
        return bar

    def _build_status_banner(self) -> QFrame:
        banner = QFrame()
        banner.setObjectName("StatusBanner")
        lay = QHBoxLayout(banner)
        lay.setContentsMargins(12, 6, 12, 6)
        self.banner_label = QLabel("")
        self.banner_label.setStyleSheet("color: #f9d182; font-size: 12px;")
        lay.addWidget(self.banner_label)
        lay.addStretch()
        banner.setVisible(False)
        return banner

    def _build_card_header(self, title: str, right_widget: QWidget | None = None) -> QFrame:
        hdr = QFrame()
        hdr.setObjectName("CardHeaderStrip")
        hdr.setFixedHeight(34)
        lay = QHBoxLayout(hdr)
        lay.setContentsMargins(14, 0, 12, 0)
        lbl = QLabel(title)
        lbl.setObjectName("CardTitle")
        lay.addWidget(lbl)
        lay.addStretch()
        if right_widget is not None:
            lay.addWidget(right_widget)
        return hdr

    def _build_fan_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("NitroCard")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Header right side: optional thermal guard badge + CoolBoost toggle
        cb_wrap = QWidget()
        cb_lay = QHBoxLayout(cb_wrap)
        cb_lay.setContentsMargins(0, 0, 0, 0)
        cb_lay.setSpacing(8)

        self.guard_badge = QLabel("Thermal Guard Active")
        self.guard_badge.setObjectName("GuardBadge")
        self.guard_badge.setVisible(False)
        cb_lay.addWidget(self.guard_badge)

        info_lbl = QLabel()
        info_lbl.setPixmap(_make_vector_icon("info", TEXT_SECONDARY, 16).pixmap(16, 16))
        info_lbl.setToolTip(
            "CoolBoost™: Increases fan cooling aggressiveness under load in Auto mode."
        )
        cb_lay.addWidget(info_lbl)

        cb_text = QLabel("CoolBoost™")
        cb_text.setStyleSheet("font-weight: 700; font-size: 12px;")
        cb_lay.addWidget(cb_text)

        self.coolboost_switch = ToggleSwitch(False)
        self.coolboost_switch.toggled_value.connect(self._on_coolboost_toggled)
        cb_lay.addWidget(self.coolboost_switch)

        outer.addWidget(self._build_card_header("Fan Control", cb_wrap))

        # Body content
        content = QVBoxLayout()
        content.setContentsMargins(16, 12, 18, 12)
        content.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.setSpacing(20)

        # Left column: 4 mode buttons
        mode_col = QVBoxLayout()
        mode_col.setSpacing(6)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_buttons: dict[str, QPushButton] = {}
        mode_defs = [
            ("auto", "Auto", "fan_auto"),
            ("quiet", "Quiet", "fan_quiet"),
            ("max", "Max", "fan_max"),
            ("custom", "Custom", "fan_custom"),
        ]
        for key, label, icon_kind in mode_defs:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("ModeBtn")
            btn.setCheckable(True)
            btn.setFixedWidth(182)
            btn.setMinimumHeight(38)
            btn.setProperty("icon_kind", icon_kind)
            btn.setIcon(_make_vector_icon(icon_kind, TEXT_SECONDARY, 18))
            btn.setIconSize(QSize(18, 18))
            btn.clicked.connect(lambda checked=False, m=key: self._on_fan_mode_clicked(m))
            self._mode_group.addButton(btn)
            self._mode_buttons[key] = btn
            mode_col.addWidget(btn)
        mode_col.addStretch()
        top_row.addLayout(mode_col)

        # Center gauges
        top_row.addStretch()
        cpu_g_wrap = QHBoxLayout()
        cpu_g_wrap.setSpacing(8)
        cpu_lbl = QLabel("CPU")
        cpu_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-weight: 700; font-size: 13px;")
        cpu_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        self.cpu_gauge = FanGauge("CPU")
        cpu_g_wrap.addWidget(cpu_lbl)
        cpu_g_wrap.addWidget(self.cpu_gauge)
        top_row.addLayout(cpu_g_wrap)

        top_row.addSpacing(26)

        gpu_g_wrap = QHBoxLayout()
        gpu_g_wrap.setSpacing(8)
        gpu_lbl = QLabel("GPU")
        gpu_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-weight: 700; font-size: 13px;")
        gpu_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        self.gpu_gauge = FanGauge("GPU")
        gpu_g_wrap.addWidget(gpu_lbl)
        gpu_g_wrap.addWidget(self.gpu_gauge)
        top_row.addLayout(gpu_g_wrap)
        top_row.addStretch()

        content.addLayout(top_row, stretch=1)

        # Dynamic Custom (Manual) drawer inside Fan Control
        self.custom_drawer = QFrame()
        self.custom_drawer.setObjectName("CustomDrawer")
        cd_lay = QHBoxLayout(self.custom_drawer)
        cd_lay.setContentsMargins(16, 8, 16, 8)
        cd_lay.setSpacing(24)

        cpu_s_col = QVBoxLayout()
        cpu_s_hdr = QHBoxLayout()
        cpu_s_title = QLabel("CPU Fan")
        cpu_s_title.setStyleSheet("font-weight: 700; font-size: 12px;")
        self.cpu_slider_val = QLabel("50%")
        self.cpu_slider_val.setStyleSheet(f"color: {ACCENT_RED_BRIGHT}; font-weight: 700; font-size: 12px;")
        cpu_s_hdr.addWidget(cpu_s_title)
        cpu_s_hdr.addStretch()
        cpu_s_hdr.addWidget(self.cpu_slider_val)
        self.cpu_slider = QSlider(Qt.Orientation.Horizontal)
        self.cpu_slider.setRange(0, 100)
        self.cpu_slider.setValue(self.ui_config.last_custom_cpu)
        self.cpu_slider.setToolTip("0% = Auto, 1–100% = Fixed manual speed")
        self.cpu_slider.valueChanged.connect(self._on_slider_changed)
        cpu_s_col.addLayout(cpu_s_hdr)
        cpu_s_col.addWidget(self.cpu_slider)

        gpu_s_col = QVBoxLayout()
        gpu_s_hdr = QHBoxLayout()
        gpu_s_title = QLabel("GPU Fan")
        gpu_s_title.setStyleSheet("font-weight: 700; font-size: 12px;")
        self.gpu_slider_val = QLabel("50%")
        self.gpu_slider_val.setStyleSheet(f"color: {ACCENT_RED_BRIGHT}; font-weight: 700; font-size: 12px;")
        gpu_s_hdr.addWidget(gpu_s_title)
        gpu_s_hdr.addStretch()
        gpu_s_hdr.addWidget(self.gpu_slider_val)
        self.gpu_slider = QSlider(Qt.Orientation.Horizontal)
        self.gpu_slider.setRange(0, 100)
        self.gpu_slider.setValue(self.ui_config.last_custom_gpu)
        self.gpu_slider.setToolTip("0% = Auto, 1–100% = Fixed manual speed")
        self.gpu_slider.valueChanged.connect(self._on_slider_changed)
        gpu_s_col.addLayout(gpu_s_hdr)
        gpu_s_col.addWidget(self.gpu_slider)

        cd_lay.addLayout(cpu_s_col, stretch=1)
        cd_lay.addLayout(gpu_s_col, stretch=1)

        custom_hint = QLabel("0% = Auto\nThermal guard\ndisabled")
        custom_hint.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 10px;")
        custom_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cd_lay.addWidget(custom_hint)

        self.custom_drawer.setVisible(False)
        content.addWidget(self.custom_drawer)

        outer.addLayout(content, stretch=1)
        return card

    def _build_power_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("NitroCard")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_card_header("Power Plan"))

        content = QVBoxLayout()
        content.setContentsMargins(14, 10, 14, 14)
        content.setSpacing(10)

        sub = QLabel("Mode")
        sub.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px; font-weight: 600;")
        content.addWidget(sub)

        # Plugged in / Battery segmented tabs
        tabs_row = QHBoxLayout()
        tabs_row.setSpacing(0)
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self.ac_tab_btn = QPushButton("Plugged in")
        self.ac_tab_btn.setObjectName("TabBtn")
        self.ac_tab_btn.setCheckable(True)
        self.ac_tab_btn.setChecked(True)
        self.ac_tab_btn.clicked.connect(lambda: self._on_power_tab_changed("ac"))
        self.batt_tab_btn = QPushButton("Battery")
        self.batt_tab_btn.setObjectName("TabBtn")
        self.batt_tab_btn.setCheckable(True)
        self.batt_tab_btn.clicked.connect(lambda: self._on_power_tab_changed("battery"))
        self._tab_group.addButton(self.ac_tab_btn)
        self._tab_group.addButton(self.batt_tab_btn)
        tabs_row.addWidget(self.ac_tab_btn, stretch=1)
        tabs_row.addWidget(self.batt_tab_btn, stretch=1)
        content.addLayout(tabs_row)

        # 3 Power plan buttons
        self._power_group = QButtonGroup(self)
        self._power_group.setExclusive(True)
        self._power_buttons: dict[str, QPushButton] = {}
        pwr_defs = [
            ("power-saver", "Power Saver", "pwr_saver"),
            ("balanced", "Balanced", "pwr_balanced"),
            ("performance", "High Performance", "pwr_perf"),
        ]
        for key, label, icon_kind in pwr_defs:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("PowerBtn")
            btn.setCheckable(True)
            btn.setProperty("icon_kind", icon_kind)
            btn.setIcon(_make_vector_icon(icon_kind, TEXT_SECONDARY, 18))
            btn.setIconSize(QSize(18, 18))
            btn.clicked.connect(lambda checked=False, p=key: self._on_power_profile_clicked(p))
            self._power_group.addButton(btn)
            self._power_buttons[key] = btn
            content.addWidget(btn)

        content.addStretch()
        outer.addLayout(content, stretch=1)
        return card

    def _build_monitor_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("NitroCard")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Compact Discrete / Integrated GPU switcher in the Monitoring header
        gpu_sw = QWidget()
        gpu_sw_lay = QHBoxLayout(gpu_sw)
        gpu_sw_lay.setContentsMargins(0, 0, 0, 0)
        gpu_sw_lay.setSpacing(4)
        self._gpu_switch_group = QButtonGroup(self)
        self._gpu_switch_group.setExclusive(True)

        self.dgpu_btn = QPushButton("Discrete GPU")
        self.dgpu_btn.setObjectName("MiniTabBtn")
        self.dgpu_btn.setCheckable(True)
        self.dgpu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dgpu_btn.clicked.connect(lambda: self._on_gpu_source_changed("dgpu"))

        self.igpu_btn = QPushButton("Integrated GPU")
        self.igpu_btn.setObjectName("MiniTabBtn")
        self.igpu_btn.setCheckable(True)
        self.igpu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.igpu_btn.clicked.connect(lambda: self._on_gpu_source_changed("igpu"))

        self._gpu_switch_group.addButton(self.dgpu_btn)
        self._gpu_switch_group.addButton(self.igpu_btn)
        gpu_sw_lay.addWidget(self.dgpu_btn)
        gpu_sw_lay.addWidget(self.igpu_btn)

        outer.addWidget(self._build_card_header("Monitoring", gpu_sw))

        content = QVBoxLayout()
        content.setContentsMargins(14, 10, 14, 12)
        content.setSpacing(6)

        sub = QLabel("Temperature (°C) / Usage (%)  —  hover over graph for timestamp & values")
        sub.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px; font-weight: 600;")
        content.addWidget(sub)

        self.monitor_graph = MonitorGraph()
        initial_gpu = "igpu" if self.ui_config.selected_gpu == "igpu" else "dgpu"
        self.monitor_graph.set_gpu_source(initial_gpu)
        self.dgpu_btn.setChecked(initial_gpu == "dgpu")
        self.igpu_btn.setChecked(initial_gpu == "igpu")
        content.addWidget(self.monitor_graph, stretch=1)

        outer.addLayout(content, stretch=1)
        return card

    # --- Actions ---
    def _on_fan_mode_clicked(self, mode: str) -> None:
        if mode == "custom":
            state = self.client.set_custom_fans(self.cpu_slider.value(), self.gpu_slider.value())
        else:
            state = self.client.set_fan_mode(mode)
        self._apply_state(state)

    def _on_slider_changed(self, _value: int) -> None:
        cpu = self.cpu_slider.value()
        gpu = self.gpu_slider.value()
        self.cpu_slider_val.setText("Auto (0%)" if cpu == 0 else f"{cpu}%")
        self.gpu_slider_val.setText("Auto (0%)" if gpu == 0 else f"{gpu}%")
        self._slider_debounce.start()

    def _send_custom_fans(self) -> None:
        cpu = self.cpu_slider.value()
        gpu = self.gpu_slider.value()
        self.ui_config.last_custom_cpu = cpu
        self.ui_config.last_custom_gpu = gpu
        self.ui_config.save()
        if self._state.get("fan_mode") == "custom":
            state = self.client.set_custom_fans(cpu, gpu)
            self._apply_state(state)

    def _on_coolboost_toggled(self, enabled: bool) -> None:
        state = self.client.set_coolboost(enabled)
        self._apply_state(state)

    def _on_power_tab_changed(self, source: str) -> None:
        self._selected_power_tab = source
        self._power_tab_user_chosen = True
        self._update_power_buttons()

    def _on_power_profile_clicked(self, profile: str) -> None:
        state = self.client.set_power_profile(self._selected_power_tab, profile)
        self._apply_state(state)

    def _on_gpu_source_changed(self, source: str) -> None:
        self.monitor_graph.set_gpu_source(source)
        self.ui_config.selected_gpu = self.monitor_graph.gpu_source
        self.ui_config.save()

    def _update_power_buttons(self) -> None:
        ac_online = bool(self._state.get("ac_online", True))
        is_current_source = (self._selected_power_tab == "ac" and ac_online) or (
            self._selected_power_tab == "battery" and not ac_online
        )
        key = "ac_power_profile" if self._selected_power_tab == "ac" else "battery_power_profile"
        active_prof = self._state.get("active_power_profile")
        selected_prof = active_prof if (is_current_source and active_prof) else self._state.get(key, "balanced")
        for pkey, btn in self._power_buttons.items():
            is_active = pkey == selected_prof
            btn.setChecked(is_active)
            color = ACCENT_RED_BRIGHT if is_active else TEXT_SECONDARY
            btn.setIcon(_make_vector_icon(btn.property("icon_kind"), color, 18))

    def _apply_state(self, state: dict[str, Any]) -> None:
        self._state = state
        mode = state.get("fan_mode", "auto")

        for mkey, btn in self._mode_buttons.items():
            is_active = mkey == mode
            btn.setChecked(is_active)
            color = ACCENT_RED_BRIGHT if is_active else TEXT_SECONDARY
            btn.setIcon(_make_vector_icon(btn.property("icon_kind"), color, 18))

        self.custom_drawer.setVisible(mode == "custom")
        self.guard_badge.setVisible(bool(state.get("thermal_guard_active", False)))
        self.coolboost_switch.setCheckedSilent(bool(state.get("coolboost", False)))

        # Gauges
        cpu_rpm = int(state.get("cpu_rpm", 0) or 0)
        gpu_rpm = int(state.get("gpu_rpm", 0) or 0)
        self.cpu_gauge.set_rpm(cpu_rpm, active=mode in ("max", "custom") or cpu_rpm > 0)
        self.gpu_gauge.set_rpm(gpu_rpm, active=mode in ("max", "custom") or gpu_rpm > 0)

        # AC / Battery tab indicator dot
        ac_online = bool(state.get("ac_online", True))
        if not self._power_tab_user_chosen:
            self._selected_power_tab = "ac" if ac_online else "battery"
            self.ac_tab_btn.setChecked(ac_online)
            self.batt_tab_btn.setChecked(not ac_online)
        batt_pct = state.get("battery_pct")
        self.ac_tab_btn.setText("● Plugged in" if ac_online else "Plugged in")
        batt_suffix = f" ({batt_pct}%)" if batt_pct is not None else ""
        self.batt_tab_btn.setText(f"● Battery{batt_suffix}" if not ac_online else f"Battery{batt_suffix}")
        self._update_power_buttons()

        # Status banner when daemon/driver is not ready
        daemon_ok = bool(state.get("daemon_connected", False))
        demo_mode = bool(state.get("demo_mode", False))
        caps = state.get("capabilities") or {}
        driver_ok = bool(caps.get("driver_available", False))
        if demo_mode:
            self.banner_label.setText(
                "Preview (Demo) mode — showing sample telemetry. For real fan control run: sudo ./scripts/install.sh"
            )
            self.status_banner.setVisible(True)
        elif not daemon_ok or not driver_ok:
            self.banner_label.setText(
                "Driver or background daemon is inactive — read-only monitoring mode. Install with: sudo ./scripts/install.sh"
            )
            self.status_banner.setVisible(True)
        else:
            self.status_banner.setVisible(False)

        # Update GPU switcher availability & tooltips
        dgpu_avail = bool(state.get("gpu_available", False))
        igpu_avail = bool(state.get("igpu_available", False))
        dgpu_name = (state.get("gpu_name") or "").strip()
        igpu_name = (state.get("igpu_name") or "").strip()
        self.dgpu_btn.setToolTip(f"Discrete GPU ({dgpu_name})" if dgpu_name else "Discrete GPU")
        self.igpu_btn.setToolTip(f"Integrated GPU ({igpu_name})" if igpu_name else "Integrated GPU")
        if dgpu_avail or igpu_avail:
            self.dgpu_btn.setEnabled(dgpu_avail)
            self.igpu_btn.setEnabled(igpu_avail)
            if self.monitor_graph.gpu_source == "dgpu" and not dgpu_avail and igpu_avail:
                self.monitor_graph.set_gpu_source("igpu")
                self.igpu_btn.setChecked(True)
            elif self.monitor_graph.gpu_source == "igpu" and not igpu_avail and dgpu_avail:
                self.monitor_graph.set_gpu_source("dgpu")
                self.dgpu_btn.setChecked(True)

        if self.tray is not None:
            self.tray.update_state(state)

    def refresh_state(self) -> None:
        try:
            state = self.client.get_state()
            history = self.client.get_history()
            self._apply_state(state)
            self.monitor_graph.update_data(state, history)
        except Exception:
            pass

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.client, self._state, ui_config=self.ui_config, parent=self)
        if dlg.exec():
            self.refresh_state()

    def toggle_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
            self.hide()
        else:
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def quit_app(self) -> None:
        self._quitting = True
        self._poll_timer.stop()
        self.cpu_gauge.stop_animation()
        self.gpu_gauge.stop_animation()
        if self.tray is not None:
            self.tray.hide()
        self.close()
        from PySide6.QtWidgets import QApplication

        QApplication.quit()

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._quitting and self.tray is not None and self.tray.isVisible():
            event.ignore()
            self.hide()
            if not self.ui_config.tray_notice_shown:
                self.tray.showMessage(
                    "NitroSense",
                    "NitroSense is still running in the system tray. Right-click the tray icon to quit.",
                    QSystemTrayIcon.MessageIcon.Information,
                    3500,
                )
                self.ui_config.tray_notice_shown = True
                self.ui_config.save()
            return
        self._poll_timer.stop()
        self.cpu_gauge.stop_animation()
        self.gpu_gauge.stop_animation()
        super().closeEvent(event)

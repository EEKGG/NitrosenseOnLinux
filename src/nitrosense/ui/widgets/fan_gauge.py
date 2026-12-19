"""Animated NitroSense circular turbine fan RPM gauge."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from nitrosense.ui.theme import ACCENT_RED, ACCENT_RED_BRIGHT, TEXT_MUTED, TEXT_PRIMARY


class FanGauge(QWidget):
    """Circular turbine gauge matching Acer NitroSense's CPU/GPU RPM rings."""

    def __init__(self, label: str, max_rpm: int = 6200, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.max_rpm = max_rpm
        self._rpm: int = 0
        self._display_rpm: float = 0.0
        self._angle_deg: float = 0.0
        self._active: bool = False
        self._sub_label: str = "RPM"
        self.setMinimumSize(176, 176)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(33)  # ~30 FPS smooth rotation
        self._anim_timer.timeout.connect(self._tick)
        self._anim_timer.start()

    def set_rpm(self, rpm: int, active: bool = True, sub_label: str = "RPM") -> None:
        self._rpm = max(0, int(rpm))
        self._active = active
        self._sub_label = sub_label
        self.update()

    def _tick(self) -> None:
        # Smooth numeric interpolation
        delta = self._rpm - self._display_rpm
        if abs(delta) > 1.0:
            self._display_rpm += delta * 0.25
        else:
            self._display_rpm = float(self._rpm)

        if self._display_rpm > 50:
            speed_factor = min(1.0, self._display_rpm / float(self.max_rpm))
            # Rotate between ~1.4 and ~11 deg per frame depending on RPM
            self._angle_deg = (self._angle_deg + 1.4 + speed_factor * 9.5) % 360.0
            self.update()
        elif abs(delta) > 1.0:
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        size = min(w, h)
        cx = w / 2.0
        cy = h / 2.0
        outer_r = size * 0.46
        inner_r = size * 0.29

        ratio = min(1.0, self._display_rpm / float(self.max_rpm)) if self.max_rpm > 0 else 0.0
        glow_alpha = int(45 + ratio * 95) if (self._rpm > 0 or self._active) else 35

        # Soft crimson ambient glow behind turbine ring
        glow = QRadialGradient(QPointF(cx, cy), outer_r * 1.05)
        glow.setColorAt(0.45, QColor(230, 28, 46, glow_alpha))
        glow.setColorAt(0.75, QColor(230, 28, 46, int(glow_alpha * 0.3)))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setBrush(glow)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), outer_r * 1.05, outer_r * 1.05)

        # Dark center hub background
        hub = QRadialGradient(QPointF(cx, cy), inner_r)
        hub.setColorAt(0.0, QColor("#181a20"))
        hub.setColorAt(0.85, QColor("#0d0e12"))
        hub.setColorAt(1.0, QColor("#090a0d"))
        p.setBrush(hub)
        p.setPen(QPen(QColor("#2c303a"), 1.2))
        p.drawEllipse(QPointF(cx, cy), inner_r, inner_r)

        # Subtle inner crimson accent ring
        ring_color = QColor(ACCENT_RED_BRIGHT if self._rpm > 0 else "#7d2029")
        ring_color.setAlpha(int(120 + ratio * 125))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(ring_color, 1.8))
        p.drawEllipse(QPointF(cx, cy), inner_r + 1.8, inner_r + 1.8)

        # Draw 34 angled turbine blades
        num_blades = 34
        p.save()
        p.translate(cx, cy)
        p.rotate(self._angle_deg)
        for i in range(num_blades):
            blade_angle = i * (360.0 / num_blades)
            p.save()
            p.rotate(blade_angle)

            path = QPainterPath()
            p0 = QPointF(inner_r + 3.0, -1.6)
            p1 = QPointF(inner_r + (outer_r - inner_r) * 0.55, 2.2)
            p2 = QPointF(outer_r, 6.2)
            p3 = QPointF(outer_r - 1.5, 4.0)
            p4 = QPointF(inner_r + (outer_r - inner_r) * 0.5, -0.3)
            p5 = QPointF(inner_r + 3.0, -3.0)
            path.moveTo(p0)
            path.quadTo(p1, p2)
            path.lineTo(p3)
            path.quadTo(p4, p5)
            path.closeSubpath()

            grad = QLinearGradient(QPointF(inner_r, 0), QPointF(outer_r, 0))
            if self._rpm > 0:
                grad.setColorAt(0.0, QColor(ACCENT_RED))
                grad.setColorAt(0.35, QColor(180, 42, 54, 210))
                grad.setColorAt(0.85, QColor("#7c808b"))
                grad.setColorAt(1.0, QColor("#4d515b"))
            else:
                grad.setColorAt(0.0, QColor("#8f242f"))
                grad.setColorAt(0.3, QColor("#635259"))
                grad.setColorAt(1.0, QColor("#40444d"))

            p.fillPath(path, grad)
            p.restore()
        p.restore()

        # Subtle outer tick ring arc proportional to RPM
        if self._rpm > 0:
            arc_pen = QPen(QColor(ACCENT_RED_BRIGHT), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(arc_pen)
            rect = QRectF(cx - outer_r - 4, cy - outer_r - 4, (outer_r + 4) * 2, (outer_r + 4) * 2)
            span = int(-360 * 16 * max(0.04, ratio))
            p.drawArc(rect, 90 * 16, span)

        # Center RPM numeric text
        rpm_text = str(int(round(self._display_rpm)))
        font_val = QFont(self.font())
        font_val.setPointSize(max(16, int(size * 0.13)))
        font_val.setBold(True)
        p.setFont(font_val)
        p.setPen(QColor(TEXT_PRIMARY))
        p.drawText(
            QRectF(cx - inner_r, cy - inner_r * 0.45, inner_r * 2, inner_r * 0.65),
            Qt.AlignmentFlag.AlignCenter,
            rpm_text,
        )

        # Center "RPM" label
        font_sub = QFont(self.font())
        font_sub.setPointSize(max(8, int(size * 0.052)))
        font_sub.setBold(True)
        font_sub.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        p.setFont(font_sub)
        p.setPen(QColor(TEXT_MUTED))
        p.drawText(
            QRectF(cx - inner_r, cy + inner_r * 0.16, inner_r * 2, inner_r * 0.36),
            Qt.AlignmentFlag.AlignCenter,
            self._sub_label,
        )

        p.end()

    def stop_animation(self) -> None:
        self._anim_timer.stop()

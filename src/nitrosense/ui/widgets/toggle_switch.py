"""NitroSense crimson pill toggle switch widget."""

from __future__ import annotations

from PySide6.QtCore import QPropertyAnimation, Property, QEasingCurve, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QAbstractButton, QWidget

from nitrosense.ui.theme import ACCENT_RED_BRIGHT


class ToggleSwitch(QAbstractButton):
    """Smooth animated pill switch inspired by NitroSense CoolBoost toggle."""

    toggled_value = Signal(bool)

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(46, 22)

        self._thumb_pos: float = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"thumbPos", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self.toggled.connect(self._on_toggled)

    def _get_thumb_pos(self) -> float:
        return self._thumb_pos

    def _set_thumb_pos(self, pos: float) -> None:
        self._thumb_pos = pos
        self.update()

    thumbPos = Property(float, _get_thumb_pos, _set_thumb_pos)  # noqa: N815

    def _on_toggled(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._thumb_pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()
        self.toggled_value.emit(checked)

    def setCheckedSilent(self, checked: bool) -> None:  # noqa: N802
        if self.isChecked() == checked:
            return
        self.blockSignals(True)
        self.setChecked(checked)
        self._thumb_pos = 1.0 if checked else 0.0
        self.blockSignals(False)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        radius = h / 2.0

        # Track
        if self.isEnabled():
            off_col = QColor("#2c303a")
            on_col = QColor(ACCENT_RED_BRIGHT)
        else:
            off_col = QColor("#20232a")
            on_col = QColor("#6e232a")

        t = self._thumb_pos
        track_col = QColor(
            int(off_col.red() + (on_col.red() - off_col.red()) * t),
            int(off_col.green() + (on_col.green() - off_col.green()) * t),
            int(off_col.blue() + (on_col.blue() - off_col.blue()) * t),
        )
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track_col)
        p.drawRoundedRect(QRectF(0, 0, w, h), radius, radius)

        # Thumb
        margin = 3.0
        thumb_d = h - margin * 2.0
        x = margin + (w - thumb_d - margin * 2.0) * t
        p.setBrush(QColor("#f5f6f8" if self.isEnabled() else "#9aa0ac"))
        p.drawEllipse(QRectF(x, margin, thumb_d, thumb_d))
        p.end()

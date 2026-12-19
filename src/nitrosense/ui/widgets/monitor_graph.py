"""Live dual CPU/GPU temperature & load time-series graph panel with hover tooltip and GPU switcher."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from nitrosense.ui.theme import ACCENT_RED_BRIGHT, LOAD_COLOR, TEMP_COLOR, TEXT_MUTED, TEXT_PRIMARY

_SLOTS = 120


class MonitorGraph(QWidget):
    """Dual stacked chart rendering CPU and switchable GPU (dGPU/iGPU) temp (°C) and usage (%)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(460, 210)
        self.setMouseTracking(True)
        self._history: list[dict[str, Any]] = []
        self._state: dict[str, Any] = {}
        self._gpu_source: str = "dgpu"  # "dgpu" | "igpu"
        self._cpu_plot_rect: QRectF = QRectF()
        self._gpu_plot_rect: QRectF = QRectF()
        self._hover_row: str | None = None
        self._hover_idx: int | None = None

    @property
    def gpu_source(self) -> str:
        return self._gpu_source

    def set_gpu_source(self, source: str) -> None:
        normalized = "igpu" if source == "igpu" else "dgpu"
        if normalized != self._gpu_source:
            self._gpu_source = normalized
            self.update()

    def update_data(self, state: dict[str, Any], history: list[dict[str, Any]]) -> None:
        self._state = state
        self._history = history[-_SLOTS:]
        if self._hover_idx is not None and self._hover_idx >= len(self._history):
            self._hover_idx = None
            self._hover_row = None
        self.update()

    def sample_index_at(self, pos: QPointF) -> tuple[str | None, int | None]:
        """Map a widget coordinate to ``(row_key, history_index)``."""
        if not self._history:
            return None, None

        row_key: str | None = None
        plot: QRectF | None = None
        if self._cpu_plot_rect.contains(pos):
            row_key = "cpu"
            plot = self._cpu_plot_rect
        elif self._gpu_plot_rect.contains(pos):
            row_key = "gpu"
            plot = self._gpu_plot_rect

        if row_key is None or plot is None or plot.width() <= 0:
            return None, None

        step_x = plot.width() / float(_SLOTS - 1)
        start_idx = _SLOTS - len(self._history)
        slot = round((pos.x() - plot.left()) / step_x)
        idx = slot - start_idx
        if idx < 0 or idx >= len(self._history):
            return None, None
        return row_key, idx

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        row, idx = self.sample_index_at(event.position())
        if row != self._hover_row or idx != self._hover_idx:
            self._hover_row = row
            self._hover_idx = idx
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_row is not None or self._hover_idx is not None:
            self._hover_row = None
            self._hover_idx = None
            self.update()
        super().leaveEvent(event)

    def _draw_hover_overlay(
        self,
        p: QPainter,
        plot: QRectF,
        temp_key: str,
        usage_key: str,
        idx: int,
    ) -> None:
        if idx < 0 or idx >= len(self._history):
            return
        item = self._history[idx]
        step_x = plot.width() / float(_SLOTS - 1)
        start_idx = _SLOTS - len(self._history)
        x = plot.left() + (start_idx + idx) * step_x

        # Vertical crosshair line
        p.setPen(QPen(QColor(255, 255, 255, 95), 1.0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))

        temp_val = item.get(temp_key)
        usage_val = item.get(usage_key)

        if temp_val is not None:
            t_norm = max(0.0, min(1.0, (float(temp_val) - 20.0) / 85.0))
            y_t = plot.bottom() - t_norm * (plot.height() - 4.0) - 2.0
            p.setPen(QPen(QColor("#ffffff"), 1.2))
            p.setBrush(QColor(TEMP_COLOR))
            p.drawEllipse(QPointF(x, y_t), 3.6, 3.6)

        if usage_val is not None:
            u_norm = max(0.0, min(100.0, float(usage_val))) / 100.0
            y_u = plot.bottom() - u_norm * (plot.height() - 4.0) - 2.0
            p.setPen(QPen(QColor("#ffffff"), 1.2))
            p.setBrush(QColor(LOAD_COLOR))
            p.drawEllipse(QPointF(x, y_u), 3.4, 3.4)

        # Format tooltip lines
        ts_raw = item.get("ts")
        if isinstance(ts_raw, (int, float)):
            time_str = datetime.fromtimestamp(float(ts_raw)).strftime("%H:%M:%S")
        else:
            time_str = "--:--:--"
        temp_str = f"{float(temp_val):.1f}°C" if temp_val is not None else "--°"
        usage_str = f"{int(round(float(usage_val)))} %" if usage_val is not None else "-- %"

        lines = [
            (time_str, QColor(TEXT_PRIMARY), True),
            (f"Temp: {temp_str}", QColor(TEMP_COLOR if temp_val is not None else TEXT_MUTED), False),
            (f"Usage: {usage_str}", QColor(LOAD_COLOR if usage_val is not None else TEXT_MUTED), False),
        ]

        box_w = 128.0
        box_h = 54.0
        pad_x = 9.0
        tx = x + 10.0
        if tx + box_w > plot.right() - 2.0:
            tx = x - box_w - 10.0
        if tx < plot.left() + 2.0:
            tx = plot.left() + 2.0
        ty = plot.top() + max(4.0, (plot.height() - box_h) / 2.0)

        tip_rect = QRectF(tx, ty, box_w, box_h)
        p.setPen(QPen(QColor(ACCENT_RED_BRIGHT), 1.0))
        p.setBrush(QColor(18, 20, 26, 238))
        p.drawRoundedRect(tip_rect, 4.0, 4.0)

        for i, (text, color, bold) in enumerate(lines):
            f = QFont(self.font())
            f.setPointSize(8 if i > 0 else 9)
            f.setBold(bold)
            p.setFont(f)
            p.setPen(color)
            p.drawText(
                QRectF(tx + pad_x, ty + 5.0 + i * 15.0, box_w - pad_x * 2, 15.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                text,
            )

    def _draw_row(
        self,
        p: QPainter,
        rect: QRectF,
        row_key: str,
        title: str,
        temp_key: str,
        usage_key: str,
        cur_temp: float | None,
        cur_usage: float | None,
        min_temp: float | None,
        max_temp: float | None,
        inactive_note: str | None = None,
    ) -> QRectF:
        readout_w = 88.0
        header_h = 20.0
        plot = QRectF(rect.left(), rect.top() + header_h, rect.width() - readout_w - 10.0, rect.height() - header_h)
        readout = QRectF(plot.right() + 10.0, rect.top() + header_h - 2.0, readout_w, rect.height() - header_h)

        # Row title (left) and Min / Max (right of plot)
        font_hdr = QFont(self.font())
        font_hdr.setPointSize(9)
        font_hdr.setBold(True)
        p.setFont(font_hdr)
        p.setPen(QColor(TEXT_PRIMARY))
        p.drawText(
            QRectF(plot.left(), rect.top(), plot.width() - 150.0, header_h),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title,
        )

        font_mm = QFont(self.font())
        font_mm.setPointSize(8)
        p.setFont(font_mm)
        p.setPen(QColor(TEXT_MUTED))
        min_s = f"{int(round(min_temp))}°" if min_temp is not None else "--°"
        max_s = f"{int(round(max_temp))}°" if max_temp is not None else "--°"
        mm_text = f"Min : {min_s}    Max : {max_s}"
        p.drawText(
            QRectF(plot.left(), rect.top(), plot.width(), header_h),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            mm_text,
        )

        # Plot box background & subtle grid
        p.fillRect(plot, QColor("#0d0f13"))
        grid_pen = QPen(QColor("#20242d"), 1.0)
        p.setPen(grid_pen)
        for frac in (0.25, 0.5, 0.75):
            y = plot.top() + plot.height() * frac
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
        p.setPen(QPen(QColor("#2a2f3a"), 1.0))
        p.drawRect(plot)

        if self._history:
            step_x = plot.width() / float(_SLOTS - 1)
            start_idx = _SLOTS - len(self._history)

            usage_pts: list[QPointF] = []
            temp_pts: list[QPointF] = []
            for idx, item in enumerate(self._history):
                x = plot.left() + (start_idx + idx) * step_x
                u = item.get(usage_key)
                if u is not None:
                    u_norm = max(0.0, min(100.0, float(u))) / 100.0
                    y_u = plot.bottom() - u_norm * (plot.height() - 4.0) - 2.0
                    usage_pts.append(QPointF(x, y_u))
                t = item.get(temp_key)
                if t is not None:
                    t_norm = max(0.0, min(1.0, (float(t) - 20.0) / 85.0))
                    y_t = plot.bottom() - t_norm * (plot.height() - 4.0) - 2.0
                    temp_pts.append(QPointF(x, y_t))

            if len(usage_pts) >= 2:
                area = QPainterPath()
                area.moveTo(usage_pts[0].x(), plot.bottom())
                for pt in usage_pts:
                    area.lineTo(pt)
                area.lineTo(usage_pts[-1].x(), plot.bottom())
                area.closeSubpath()

                u_grad = QLinearGradient(0, plot.top(), 0, plot.bottom())
                u_grad.setColorAt(0.0, QColor(232, 146, 58, 120))
                u_grad.setColorAt(1.0, QColor(232, 146, 58, 25))
                p.fillPath(area, u_grad)

                line_path = QPainterPath()
                line_path.moveTo(usage_pts[0])
                for pt in usage_pts[1:]:
                    line_path.lineTo(pt)
                p.setPen(QPen(QColor(LOAD_COLOR), 1.4))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(line_path)

            if len(temp_pts) >= 2:
                t_area = QPainterPath()
                t_area.moveTo(temp_pts[0].x(), plot.bottom())
                for pt in temp_pts:
                    t_area.lineTo(pt)
                t_area.lineTo(temp_pts[-1].x(), plot.bottom())
                t_area.closeSubpath()

                t_grad = QLinearGradient(0, plot.top(), 0, plot.bottom())
                t_grad.setColorAt(0.0, QColor(232, 74, 42, 70))
                t_grad.setColorAt(1.0, QColor(232, 74, 42, 10))
                p.fillPath(t_area, t_grad)

                t_path = QPainterPath()
                t_path.moveTo(temp_pts[0])
                for pt in temp_pts[1:]:
                    t_path.lineTo(pt)
                p.setPen(QPen(QColor(TEMP_COLOR), 1.8))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(t_path)

        if cur_temp is None and inactive_note:
            font_note = QFont(self.font())
            font_note.setPointSize(9)
            p.setFont(font_note)
            p.setPen(QColor(TEXT_MUTED))
            p.drawText(plot, Qt.AlignmentFlag.AlignCenter, inactive_note)

        # Hover crosshair & tooltip
        if self._hover_row == row_key and self._hover_idx is not None:
            self._draw_hover_overlay(p, plot, temp_key, usage_key, self._hover_idx)

        # Right-side current temperature & load readouts
        font_temp = QFont(self.font())
        font_temp.setPointSize(21)
        font_temp.setBold(True)
        p.setFont(font_temp)
        p.setPen(QColor(TEMP_COLOR if cur_temp is not None else TEXT_MUTED))
        temp_str = f"{int(round(cur_temp))}°" if cur_temp is not None else "--°"
        p.drawText(
            QRectF(readout.left(), readout.top(), readout.width(), readout.height() * 0.56),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
            temp_str,
        )

        font_load = QFont(self.font())
        font_load.setPointSize(13)
        font_load.setBold(False)
        p.setFont(font_load)
        p.setPen(QColor(LOAD_COLOR if cur_usage is not None else TEXT_MUTED))
        load_str = f"{int(round(cur_usage))} %" if cur_usage is not None else "-- %"
        p.drawText(
            QRectF(readout.left(), readout.top() + readout.height() * 0.56, readout.width(), readout.height() * 0.44),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
            load_str,
        )
        return plot

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        gap = 12.0
        row_h = (h - gap - 4.0) / 2.0

        st = self._state
        self._cpu_plot_rect = self._draw_row(
            p,
            QRectF(0, 0, w, row_h),
            "cpu",
            "CPU",
            "cpu_temp",
            "cpu_usage",
            st.get("cpu_temp"),
            st.get("cpu_usage"),
            st.get("cpu_min_temp"),
            st.get("cpu_max_temp"),
        )

        if self._gpu_source == "igpu":
            igpu_name = (st.get("igpu_name") or "").strip()
            gpu_title = f"GPU · Integrated ({igpu_name})" if igpu_name else "GPU · Integrated"
            igpu_active = bool(st.get("igpu_active"))
            gpu_note = None if igpu_active else "Integrated GPU sensor unavailable"
            self._gpu_plot_rect = self._draw_row(
                p,
                QRectF(0, row_h + gap, w, row_h),
                "gpu",
                gpu_title,
                "igpu_temp",
                "igpu_usage",
                st.get("igpu_temp") if igpu_active else None,
                st.get("igpu_usage") if igpu_active else None,
                st.get("igpu_min_temp"),
                st.get("igpu_max_temp"),
                inactive_note=gpu_note,
            )
        else:
            dgpu_name = (st.get("gpu_name") or "").strip()
            gpu_title = f"GPU · Discrete ({dgpu_name})" if dgpu_name else "GPU · Discrete"
            gpu_active = bool(st.get("gpu_active"))
            gpu_note = None if gpu_active else "Discrete GPU sleeping (D3cold)" if st.get("gpu_available") else "Discrete GPU not found"
            self._gpu_plot_rect = self._draw_row(
                p,
                QRectF(0, row_h + gap, w, row_h),
                "gpu",
                gpu_title,
                "gpu_temp",
                "gpu_usage",
                st.get("gpu_temp") if gpu_active else None,
                st.get("gpu_usage") if gpu_active else None,
                st.get("gpu_min_temp"),
                st.get("gpu_max_temp"),
                inactive_note=gpu_note,
            )

        p.end()

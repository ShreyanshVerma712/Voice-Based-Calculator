"""Material UI Soft Touch floating speech bubble with live sound-wave meter & smooth fade."""

from __future__ import annotations

import math
from enum import Enum
from typing import Dict, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRect,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pet.movement import get_screen_geometry_for_point
from ui.material_theme import build_material_tokens


class BubbleMode(str, Enum):
    INFO = "info"
    LISTENING = "listening"
    THINKING = "thinking"
    RESULT = "result"
    ERROR = "error"


class SoundWaveWidget(QWidget):
    """Animated mini sound-wave equalizer driven by live microphone loudness."""

    def __init__(self, accent_hex: str = "#FF6B9E", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._accent = QColor(accent_hex)
        self._level = 0.0
        self._phase = 0.0
        self._mode = BubbleMode.LISTENING
        self.setFixedSize(82, 24)

    def set_accent(self, accent_hex: str) -> None:
        self._accent = QColor(accent_hex)
        self.update()

    def set_mode(self, mode: BubbleMode) -> None:
        self._mode = mode
        self.update()

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, level))

    def tick(self) -> None:
        self._phase += 0.28
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)

        if self._mode == BubbleMode.THINKING:
            for i in range(3):
                y_off = math.sin(self._phase * 1.15 - i * 0.9) * 3.8
                alpha = 140 + int(115 * (0.5 + 0.5 * math.sin(self._phase * 1.15 - i * 0.9)))
                c = QColor(self._accent)
                c.setAlpha(alpha)
                p.setBrush(c)
                p.drawEllipse(QRectF(16 + i * 20, 8.5 + y_off, 7.2, 7.2))
            return

        n = 7
        bar_w = 4.6
        gap = 5.6
        total_w = n * bar_w + (n - 1) * gap
        start_x = (self.width() - total_w) / 2.0
        mid_y = self.height() / 2.0
        for i in range(n):
            center_weight = 1.0 - abs(i - (n - 1) / 2.0) / ((n - 1) / 2.0 + 0.8)
            idle_wave = 0.22 + 0.16 * abs(math.sin(self._phase + i * 0.72))
            amp = max(
                idle_wave,
                self._level
                * (0.55 + 0.75 * center_weight)
                * (0.85 + 0.25 * math.sin(self._phase * 1.8 + i)),
            )
            h = max(4.5, min(self.height() - 3.0, amp * (self.height() - 3.0)))
            c = QColor(self._accent)
            c.setAlpha(int(180 + 75 * center_weight))
            p.setBrush(c)
            p.drawRoundedRect(QRectF(start_x + i * (bar_w + gap), mid_y - h / 2.0, bar_w, h), 2.3, 2.3)


class SpeechBubble(QWidget):
    """Material 3 soft-touch translucent speech bubble anchored near the desktop pet."""

    cancel_requested = Signal()
    retry_requested = Signal()
    replay_requested = Signal()
    dismissed = Signal()

    def __init__(self, theme: Dict[str, str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._theme = theme
        self._tokens = build_material_tokens(theme)
        self._mode = BubbleMode.INFO
        self._pointer_below = True
        self._pointer_x_ratio = 0.5
        self._hovered = False
        self._auto_hide_ms = 7500
        self._last_spoken_text = ""

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.finished.connect(self._on_fade_finished)
        self._hiding = False

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.fade_out)

        self._wave_timer = QTimer(self)
        self._wave_timer.setInterval(45)
        self._wave_timer.timeout.connect(self._tick_wave)

        self._build_ui()
        self.apply_theme(theme)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 26)
        root.setSpacing(8)

        # Header row: status chip/query + verified pill + close circle
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        top_row.addWidget(self.status_label, 1)

        self.badge_label = QLabel("✓ Verified")
        self.badge_label.setVisible(False)
        top_row.addWidget(self.badge_label, 0, Qt.AlignmentFlag.AlignTop)

        self.close_btn = QPushButton("×")
        self.close_btn.setFixedSize(22, 22)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setToolTip("Dismiss")
        self.close_btn.clicked.connect(self._on_close_clicked)
        top_row.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(top_row)

        # Dedicated wave container (prevents vertical layout jitter when hidden)
        self.wave_container = QWidget(self)
        wave_row = QHBoxLayout(self.wave_container)
        wave_row.setContentsMargins(0, 2, 0, 2)
        wave_row.setSpacing(8)
        self.wave = SoundWaveWidget(self._tokens.primary, self.wave_container)
        wave_row.addWidget(self.wave, 0, Qt.AlignmentFlag.AlignLeft)
        self.wave_hint = QLabel("")
        self.wave_hint.setWordWrap(True)
        wave_row.addWidget(self.wave_hint, 1)
        root.addWidget(self.wave_container)

        # Hero numeric answer
        self.answer_label = QLabel("")
        self.answer_label.setWordWrap(True)
        self.answer_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.answer_label.setVisible(False)
        root.addWidget(self.answer_label)

        # Conversational summary / query
        self.body_label = QLabel("")
        self.body_label.setWordWrap(True)
        self.body_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        self.body_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(self.body_label)

        # Action pills container (collapsed cleanly when no action buttons are visible)
        self.actions_container = QWidget(self)
        btn_row = QHBoxLayout(self.actions_container)
        btn_row.setContentsMargins(0, 2, 0, 0)
        btn_row.setSpacing(8)

        self.replay_btn = QPushButton("🔊 Replay")
        self.replay_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.replay_btn.clicked.connect(self.replay_requested.emit)
        btn_row.addWidget(self.replay_btn)

        self.retry_btn = QPushButton("↻ Retry")
        self.retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.retry_btn.clicked.connect(self.retry_requested.emit)
        btn_row.addWidget(self.retry_btn)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self._on_cancel_clicked)
        btn_row.addWidget(self.cancel_btn)

        btn_row.addStretch(1)
        root.addWidget(self.actions_container)

        self.setFixedWidth(308)

    def apply_theme(self, theme: Dict[str, str]) -> None:
        self._theme = theme
        t = build_material_tokens(theme)
        self._tokens = t

        self.wave.set_accent(t.primary)
        self.status_label.setStyleSheet(
            f"color: {t.on_surface_variant}; font-family: 'Segoe UI'; font-size: 11px; "
            f"font-weight: 600; background: transparent;"
        )
        self.wave_hint.setStyleSheet(
            f"color: {t.on_surface_variant}; font-family: 'Segoe UI'; font-size: 11.5px; "
            f"background: transparent;"
        )
        self.answer_label.setStyleSheet(
            f"color: {t.on_surface}; font-family: 'Segoe UI'; font-size: 22px; "
            f"font-weight: 700; background: transparent;"
        )
        self.body_label.setStyleSheet(
            f"color: {t.on_surface}; font-family: 'Segoe UI'; font-size: 12.5px; "
            f"background: transparent;"
        )
        self.badge_label.setStyleSheet(
            f"color: {t.success}; background: {t.success_container}; "
            f"border-radius: 10px; padding: 2px 8px; font-family: 'Segoe UI'; "
            f"font-size: 10px; font-weight: 700;"
        )
        self.close_btn.setStyleSheet(
            f"QPushButton {{ color: {t.on_surface_variant}; background: transparent; border: none; "
            f"border-radius: 11px; font-size: 15px; font-weight: bold; padding: 0px; }}"
            f"QPushButton:hover {{ color: {t.on_surface}; background: {t.surface_container_high}; }}"
        )
        tonal_pill = (
            f"QPushButton {{ color: {t.on_primary_container}; background: {t.primary_container}; "
            f"border: none; border-radius: 12px; padding: 5px 12px; font-family: 'Segoe UI'; "
            f"font-size: 11px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {t.surface_container_high}; }}"
            f"QPushButton:pressed {{ background: {t.outline_variant}; }}"
        )
        subtle_pill = (
            f"QPushButton {{ color: {t.on_surface_variant}; background: {t.surface_container_low}; "
            f"border: 1px solid {t.outline_variant}; border-radius: 12px; padding: 5px 12px; "
            f"font-family: 'Segoe UI'; font-size: 11px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {t.surface_container_high}; color: {t.on_surface}; }}"
        )
        filled_pill = (
            f"QPushButton {{ color: {t.on_primary}; background: {t.primary}; border: none; "
            f"border-radius: 12px; padding: 5px 14px; font-family: 'Segoe UI'; "
            f"font-size: 11px; font-weight: 700; }}"
            f"QPushButton:hover {{ background: {t.primary_hover}; }}"
            f"QPushButton:pressed {{ background: {t.primary_pressed}; }}"
        )
        self.replay_btn.setStyleSheet(tonal_pill)
        self.retry_btn.setStyleSheet(filled_pill)
        self.cancel_btn.setStyleSheet(subtle_pill)
        self.update()

    def set_auto_hide_seconds(self, seconds: float) -> None:
        self._auto_hide_ms = max(2500, int(seconds * 1000))

    def set_audio_level(self, level: float) -> None:
        self.wave.set_level(level)

    def _tick_wave(self) -> None:
        self.wave.tick()

    def _on_close_clicked(self) -> None:
        self._hide_timer.stop()
        self.fade_out()
        self.dismissed.emit()

    def _on_cancel_clicked(self) -> None:
        self.cancel_requested.emit()

    def _set_actions_visibility(self, replay: bool = False, retry: bool = False, cancel: bool = False) -> None:
        self.replay_btn.setVisible(replay)
        self.retry_btn.setVisible(retry)
        self.cancel_btn.setVisible(cancel)
        self.actions_container.setVisible(replay or retry or cancel)

    def show_listening(self, pet_rect: QRect, hint: str = "Speak your math question...") -> None:
        self._mode = BubbleMode.LISTENING
        self._hide_timer.stop()
        self.status_label.setText("Listening")
        self.badge_label.setVisible(False)
        self.wave.set_mode(BubbleMode.LISTENING)
        self.wave_container.setVisible(True)
        self.wave_hint.setText(hint)
        self.answer_label.setVisible(False)
        self.body_label.setVisible(False)
        self._set_actions_visibility(cancel=True)
        self._wave_timer.start()
        self._present(pet_rect, auto_hide=False)

    def show_thinking(self, pet_rect: QRect, recognized_text: str) -> None:
        self._mode = BubbleMode.THINKING
        self._hide_timer.stop()
        self.status_label.setText("Calculating")
        self.badge_label.setVisible(False)
        self.wave.set_mode(BubbleMode.THINKING)
        self.wave_container.setVisible(True)
        self.wave_hint.setText("Checking math...")
        self.answer_label.setVisible(False)
        self.body_label.setText(f"“{recognized_text}”" if recognized_text else "Thinking...")
        self.body_label.setVisible(True)
        self._set_actions_visibility(cancel=True)
        self._wave_timer.start()
        self._present(pet_rect, auto_hide=False)

    def show_result(
        self,
        pet_rect: QRect,
        query: str,
        display_answer: str,
        spoken_text: str,
        verified: bool = False,
        offline: bool = False,
    ) -> None:
        self._mode = BubbleMode.RESULT
        self._wave_timer.stop()
        self._last_spoken_text = spoken_text
        self.status_label.setText(f"“{query}”" if query else "Answer")
        self.badge_label.setText("✓ Offline" if offline else "✓ Verified")
        self.badge_label.setVisible(verified or offline)
        self.wave_container.setVisible(False)

        if display_answer:
            self.answer_label.setText(display_answer)
            self.answer_label.setVisible(True)
        else:
            self.answer_label.setVisible(False)

        self.body_label.setText(spoken_text)
        self.body_label.setVisible(bool(spoken_text))
        self._set_actions_visibility(replay=bool(spoken_text))
        self._present(pet_rect, auto_hide=True)

    def show_error(self, pet_rect: QRect, message: str, show_retry: bool = True) -> None:
        self._mode = BubbleMode.ERROR
        self._wave_timer.stop()
        self.status_label.setText("Oops!")
        self.badge_label.setVisible(False)
        self.wave_container.setVisible(False)
        self.answer_label.setVisible(False)
        self.body_label.setText(message)
        self.body_label.setVisible(True)
        self._set_actions_visibility(retry=show_retry)
        self._present(pet_rect, auto_hide=True, duration_ms=max(self._auto_hide_ms, 8500))

    def show_info(self, pet_rect: QRect, title: str, message: str, duration_ms: int = 3800) -> None:
        self._mode = BubbleMode.INFO
        self._wave_timer.stop()
        self.status_label.setText(title)
        self.badge_label.setVisible(False)
        self.wave_container.setVisible(False)
        self.answer_label.setVisible(False)
        self.body_label.setText(message)
        self.body_label.setVisible(bool(message))
        self._set_actions_visibility()
        self._present(pet_rect, auto_hide=True, duration_ms=duration_ms)

    def schedule_hide_after_speech(self, extra_ms: int = 3200) -> None:
        if self.isVisible() and not self._hovered and self._mode in (BubbleMode.RESULT, BubbleMode.INFO):
            self._hide_timer.start(max(2200, extra_ms))

    def _present(self, pet_rect: QRect, auto_hide: bool = True, duration_ms: Optional[int] = None) -> None:
        self.ensurePolished()
        if self.layout() is not None:
            self.layout().activate()
        self.resize(self.sizeHint())
        self.adjustSize()
        self.reposition(pet_rect)
        self._hiding = False
        self._fade_anim.stop()
        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.show()
        self.raise_()
        self._fade_anim.setDuration(190)
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()
        if auto_hide:
            self._hide_timer.start(duration_ms or self._auto_hide_ms)
        else:
            self._hide_timer.stop()

    def fade_out(self) -> None:
        if not self.isVisible() or self._hiding:
            return
        self._hiding = True
        self._wave_timer.stop()
        self._fade_anim.stop()
        self._fade_anim.setDuration(220)
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.start()

    def _on_fade_finished(self) -> None:
        if self._hiding:
            self._hiding = False
            self.hide()

    def reposition(self, pet_rect: QRect) -> None:
        """Anchor bubble cleanly near the pet while staying inside the current monitor."""
        geo = get_screen_geometry_for_point(pet_rect.center())
        hint = self.sizeHint()
        bw = max(self.width(), hint.width())
        bh = max(self.height(), hint.height())

        margin = 6
        if pet_rect.top() - bh - margin >= geo.top():
            y = pet_rect.top() - bh - margin + 8
            self._pointer_below = True
        else:
            y = pet_rect.bottom() + margin - 4
            self._pointer_below = False

        desired_x = pet_rect.center().x() - bw // 2
        x = max(geo.left() + 10, min(geo.right() - bw - 10, desired_x))
        pointer_px = pet_rect.center().x() - x
        self._pointer_x_ratio = max(0.16, min(0.84, pointer_px / max(1, bw)))

        self.move(QPoint(x, y))
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        if self._hide_timer.isActive():
            self._hide_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        if self._mode in (BubbleMode.RESULT, BubbleMode.ERROR, BubbleMode.INFO) and self.isVisible():
            self._hide_timer.start(2800)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        bg = QColor(self._tokens.surface_container)
        bg.setAlpha(250)
        border = QColor(self._tokens.outline_variant)

        w = float(self.width())
        h = float(self.height())
        pad = 6.0
        tail_h = 9.0
        radius = 20.0

        top = pad if self._pointer_below else pad + tail_h
        bottom = h - pad - tail_h if self._pointer_below else h - pad
        left = pad
        right = w - pad
        px = left + (right - left) * self._pointer_x_ratio
        tail_half = 8.5

        path = QPainterPath()
        path.addRoundedRect(QRectF(left, top, right - left, bottom - top), radius, radius)

        tail = QPainterPath()
        if self._pointer_below:
            tail.moveTo(px - tail_half, bottom - 2)
            tail.lineTo(px, bottom + tail_h)
            tail.lineTo(px + tail_half, bottom - 2)
        else:
            tail.moveTo(px - tail_half, top + 2)
            tail.lineTo(px, top - tail_h)
            tail.lineTo(px + tail_half, top + 2)
        tail.closeSubpath()
        combined = path.united(tail)

        # Layered Material soft-touch ambient elevation shadow
        p.setPen(Qt.PenStyle.NoPen)
        for dy, alpha in ((4.5, 16), (2.2, 26)):
            p.setBrush(QColor(22, 16, 32, alpha))
            p.save()
            p.translate(0, dy)
            p.drawPath(combined)
            p.restore()

        p.setPen(QPen(border, 1.3))
        p.setBrush(bg)
        p.drawPath(combined)

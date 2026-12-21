"""Frameless, transparent, always-on-top floating desktop pet window."""

from __future__ import annotations

import math
import random
import time
from typing import Dict, Optional

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QMouseEvent, QPainter
from PySide6.QtWidgets import QWidget

from config import AppConfig
from pet.animations import PetAnimator, PetState
from pet.character import render_pet
from pet.movement import DesktopRoamer, clamp_to_monitors, get_default_home_position


class PetWindow(QWidget):
    """Windowless floating mascot widget that never unnecessarily steals keyboard focus."""

    activated = Signal()             # Click / double-click to start voice listening
    context_menu_requested = Signal(QPoint)  # Global screen point
    position_changed = Signal(int, int)      # Persisted after drag ends
    hovered_changed = Signal(bool)

    def __init__(self, config: AppConfig, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.config = config
        self._theme: Dict[str, str] = config.get_theme()
        self.animator = PetAnimator()
        self.roamer = DesktopRoamer(speed=config.roam_speed)
        self.roamer.enabled = config.roaming_enabled

        # Window flags: frameless, always on top, transparent, no taskbar button, non-activating
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        # Drag vs click state
        self._pressing = False
        self._dragging = False
        self._press_global = QPoint()
        self._drag_offset = QPoint()
        self._last_drag_x = 0
        self._drag_vx = 0.0
        self._hovering = False

        # Idle behavior tracking (waving & sleeping)
        self._last_interaction = time.monotonic()
        self._next_wave_time = time.monotonic() + random.uniform(28.0, 55.0)
        self._transient_until = 0.0
        self._locked_state: Optional[PetState] = None  # Set while listening/thinking/speaking/error

        # Size + initial screen placement
        self.apply_config(config, initial=True)

        # Frame update timer (adapts FPS automatically for low idle CPU)
        self._last_frame = time.monotonic()
        self._frame_timer = QTimer(self)
        self._frame_timer.setInterval(33)
        self._frame_timer.timeout.connect(self._on_tick)
        self._frame_timer.start()

    def apply_config(self, config: AppConfig, initial: bool = False) -> None:
        self.config = config
        self._theme = config.get_theme()
        self.roamer.enabled = config.roaming_enabled
        self.roamer.speed = config.roam_speed

        # Leave comfortable transparent padding around mascot for shadows, wings, sparkles, and badges
        canvas = int(round(config.pet_size * 1.24))
        self.setFixedSize(canvas, canvas)

        if initial:
            if config.last_x is not None and config.last_y is not None:
                pos = clamp_to_monitors(QPoint(config.last_x, config.last_y), canvas, canvas)
            else:
                pos = get_default_home_position(canvas, canvas)
            self.move(pos)
            self.roamer.sync_position(pos)
        else:
            clamped = clamp_to_monitors(self.pos(), canvas, canvas)
            if clamped != self.pos():
                self.move(clamped)
                self.roamer.sync_position(clamped)
        self.update()

    def reset_position(self) -> None:
        pos = get_default_home_position(self.width(), self.height())
        self.move(pos)
        self.roamer.sync_position(pos)
        self.roamer.cancel_walk(3.0)
        self.position_changed.emit(pos.x(), pos.y())

    def mark_interaction(self) -> None:
        self._last_interaction = time.monotonic()
        if self.animator.state == PetState.SLEEPING and self._locked_state is None:
            self.animator.set_state(PetState.IDLE)

    def set_workflow_state(self, state: Optional[PetState], transient_seconds: float = 0.0) -> None:
        """Lock pet into an active workflow state, or pass None to return to idle."""
        self.mark_interaction()
        if state is None:
            self._locked_state = None
            self._transient_until = 0.0
            self.animator.set_state(PetState.HOVER if self._hovering else PetState.IDLE)
            return

        if transient_seconds > 0.0:
            self._locked_state = state
            self._transient_until = time.monotonic() + transient_seconds
        else:
            self._locked_state = state
            self._transient_until = 0.0

        self.animator.set_state(state)
        self.roamer.cancel_walk(4.0)
        self.update()

    def toggle_sleep(self) -> None:
        if self._locked_state == PetState.SLEEPING or self.animator.state == PetState.SLEEPING:
            self._locked_state = None
            self._last_interaction = time.monotonic()
            self.animator.set_state(PetState.WAVING)
            self._locked_state = PetState.WAVING
            self._transient_until = time.monotonic() + 2.0
        else:
            self._locked_state = PetState.SLEEPING
            self._transient_until = 0.0
            self.animator.set_state(PetState.SLEEPING)
            self.roamer.cancel_walk(5.0)

    def set_audio_level(self, level: float) -> None:
        self.animator.set_audio_level(level)

    def wave_hello(self, duration: float = 2.4) -> None:
        if self._locked_state is not None:
            return
        self._locked_state = PetState.WAVING
        self._transient_until = time.monotonic() + duration
        self.animator.set_state(PetState.WAVING)

    def _on_tick(self) -> None:
        now = time.monotonic()
        dt = max(0.004, min(0.1, now - self._last_frame))
        self._last_frame = now

        # Expire transient celebration / wave / error state
        if self._transient_until > 0.0 and now >= self._transient_until:
            self._transient_until = 0.0
            self._locked_state = None
            self.animator.set_state(PetState.HOVER if self._hovering else PetState.IDLE)

        # Gentle cursor-following gaze when pointer is nearby
        if self.config.follow_cursor and self.animator.state not in (PetState.SLEEPING, PetState.THINKING):
            cursor = QCursor.pos()
            center = self.geometry().center()
            dx = cursor.x() - center.x()
            dy = cursor.y() - center.y()
            dist = math.hypot(dx, dy)
            if dist < 340:
                strength = max(0.0, 1.0 - dist / 340.0)
                self.animator.set_cursor_gaze(
                    (dx / max(dist, 1.0)) * min(1.0, strength * 1.4),
                    (dy / max(dist, 1.0)) * min(1.0, strength * 1.1),
                )
            else:
                self.animator.set_cursor_gaze(0.0, 0.0)
        else:
            self.animator.set_cursor_gaze(0.0, 0.0)

        # Idle autonomous roaming, occasional waving, and sleepy naps
        if self._locked_state is None and not self._dragging and not self._hovering:
            idle_for = now - self._last_interaction
            if idle_for >= self.config.sleep_after_seconds:
                self.animator.set_state(PetState.SLEEPING)
            else:
                if self.animator.state == PetState.SLEEPING:
                    self.animator.set_state(PetState.IDLE)

                if now >= self._next_wave_time:
                    self._next_wave_time = now + random.uniform(45.0, 90.0)
                    self._locked_state = PetState.WAVING
                    self._transient_until = now + 2.2
                    self.animator.set_state(PetState.WAVING)
                else:
                    new_pos = self.roamer.step(dt, self.pos(), self.width(), self.height())
                    if new_pos is not None:
                        self.move(new_pos)
                        self.animator.set_facing(self.roamer.facing)
        elif self._dragging:
            self._drag_vx *= 0.82
            self.animator.set_dragging(True, self._drag_vx)
        else:
            self.animator.set_dragging(False, 0.0)

        self.animator.update(dt)

        # Dynamically adapt timer FPS for minimal idle CPU usage
        target_ms = int(round(1000.0 / self.animator.recommended_fps()))
        if abs(self._frame_timer.interval() - target_ms) >= 4:
            self._frame_timer.setInterval(target_ms)

        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        render_pet(
            p,
            QRectF(0, 0, self.width(), self.height()),
            self.config.character,
            self._theme,
            self.animator.snapshot,
        )

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovering = True
        self.mark_interaction()
        if self._locked_state is None:
            self.animator.set_state(PetState.HOVER)
        self.hovered_changed.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovering = False
        if self._locked_state is None and not self._dragging:
            self.animator.set_state(PetState.IDLE)
        self.hovered_changed.emit(False)
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.mark_interaction()
        if event.button() == Qt.MouseButton.RightButton:
            self.context_menu_requested.emit(event.globalPosition().toPoint())
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            self._pressing = True
            self._dragging = False
            self._press_global = event.globalPosition().toPoint()
            self._drag_offset = self._press_global - self.frameGeometry().topLeft()
            self._last_drag_x = self._press_global.x()
            self._drag_vx = 0.0
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._pressing and (event.buttons() & Qt.MouseButton.LeftButton):
            gp = event.globalPosition().toPoint()
            if not self._dragging and (gp - self._press_global).manhattanLength() >= 6:
                self._dragging = True
                self.roamer.cancel_walk(4.5)
            if self._dragging:
                new_pos = clamp_to_monitors(gp - self._drag_offset, self.width(), self.height())
                self._drag_vx = max(-1.0, min(1.0, (gp.x() - self._last_drag_x) / 14.0))
                self._last_drag_x = gp.x()
                self.move(new_pos)
                self.roamer.sync_position(new_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._pressing:
            was_dragging = self._dragging
            self._pressing = False
            self._dragging = False
            self.animator.set_dragging(False, 0.0)
            self.setCursor(Qt.CursorShape.OpenHandCursor)

            if was_dragging:
                pos = self.pos()
                self.roamer.sync_position(pos)
                self.position_changed.emit(pos.x(), pos.y())
            elif self.config.activation_mode == "single":
                self.activated.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.mark_interaction()
            self.activated.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

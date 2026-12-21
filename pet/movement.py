"""Multi-monitor-aware desktop roaming controller for the floating pet."""

from __future__ import annotations

import math
import random
from typing import Optional, Tuple

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QGuiApplication


def get_screen_geometry_for_point(pt: QPoint) -> QRect:
    """Return available desktop geometry of the screen containing `pt` (or primary)."""
    screen = QGuiApplication.screenAt(pt)
    if screen is None:
        screen = QGuiApplication.primaryScreen()
    if screen is None:
        return QRect(0, 0, 1280, 720)
    return screen.availableGeometry()


def get_default_home_position(win_w: int, win_h: int) -> QPoint:
    """Comfortable bottom-right corner spot above the taskbar."""
    screen = QGuiApplication.primaryScreen()
    geo = screen.availableGeometry() if screen else QRect(0, 0, 1280, 720)
    margin = 36
    return QPoint(geo.right() - win_w - margin, geo.bottom() - win_h - margin)


def clamp_to_monitors(pos: QPoint, win_w: int, win_h: int) -> QPoint:
    """Keep the pet visible on a connected monitor even after display layout changes."""
    screens = QGuiApplication.screens()
    if not screens:
        return pos

    center = QPoint(pos.x() + win_w // 2, pos.y() + win_h // 2)
    target_screen = QGuiApplication.screenAt(center)
    if target_screen is None:
        # Snap to nearest screen center
        target_screen = min(
            screens,
            key=lambda sc: (sc.availableGeometry().center() - center).manhattanLength(),
        )
    geo = target_screen.availableGeometry()
    x = max(geo.left(), min(geo.right() - win_w, pos.x()))
    y = max(geo.top(), min(geo.bottom() - win_h, pos.y()))
    return QPoint(x, y)


class DesktopRoamer:
    """Smooth, gentle idle roaming with curious pauses across the active monitor."""

    def __init__(self, speed: float = 1.0) -> None:
        self.enabled = True
        self.speed = speed
        self._fx = 0.0
        self._fy = 0.0
        self._initialized = False
        self._target: Optional[Tuple[float, float]] = None
        self._pause_remaining = random.uniform(2.5, 5.5)
        self.facing = 1.0

    def sync_position(self, pos: QPoint) -> None:
        self._fx = float(pos.x())
        self._fy = float(pos.y())
        self._initialized = True

    def cancel_walk(self, pause_seconds: Optional[float] = None) -> None:
        self._target = None
        self._pause_remaining = pause_seconds if pause_seconds is not None else random.uniform(3.5, 7.0)

    def pick_new_target(self, current_pos: QPoint, win_w: int, win_h: int) -> Tuple[float, float]:
        geo = get_screen_geometry_for_point(
            QPoint(current_pos.x() + win_w // 2, current_pos.y() + win_h // 2)
        )
        margin = 16
        min_x = geo.left() + margin
        max_x = max(min_x, geo.right() - win_w - margin)
        min_y = geo.top() + margin
        max_y = max(min_y, geo.bottom() - win_h - margin)

        # Prefer gentle nearby hops rather than teleporting across a 4K display
        hop_x = random.uniform(-240, 240)
        hop_y = random.uniform(-130, 130)
        tx = max(min_x, min(max_x, current_pos.x() + hop_x))
        ty = max(min_y, min(max_y, current_pos.y() + hop_y))

        # If barely moved, pick a fresh spot on the monitor
        if math.hypot(tx - current_pos.x(), ty - current_pos.y()) < 45:
            tx = random.uniform(min_x, max_x)
            ty = random.uniform(min_y, max_y)
        return tx, ty

    def step(self, dt: float, current_pos: QPoint, win_w: int, win_h: int) -> Optional[QPoint]:
        """Advance roaming by `dt` seconds. Returns new QPoint when moved, else None."""
        if not self.enabled:
            return None

        if not self._initialized:
            self.sync_position(current_pos)

        if self._pause_remaining > 0.0:
            self._pause_remaining -= dt
            return None

        if self._target is None:
            self._target = self.pick_new_target(current_pos, win_w, win_h)

        tx, ty = self._target
        dx = tx - self._fx
        dy = ty - self._fy
        dist = math.hypot(dx, dy)
        if dist < 4.0:
            self._target = None
            self._pause_remaining = random.uniform(4.0, 9.5)
            return None

        px_per_sec = 42.0 * max(0.3, min(2.5, self.speed))
        move = min(dist, px_per_sec * dt)
        self._fx += (dx / dist) * move
        self._fy += (dy / dist) * move
        if abs(dx) > 1.0:
            self.facing = 1.0 if dx > 0 else -1.0

        return clamp_to_monitors(QPoint(int(round(self._fx)), int(round(self._fy))), win_w, win_h)

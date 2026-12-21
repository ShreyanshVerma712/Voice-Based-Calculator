"""Material UI Soft Touch (Material 3 / Tonal Elevation) design tokens & reusable QSS/widgets."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QGraphicsDropShadowEffect, QWidget

from config import COLOR_THEMES, get_assets_dir


def ensure_check_icon_path() -> str:
    """Create a crisp Material white checkmark PNG once and return its QSS-safe forward-slash path."""
    icons_dir = get_assets_dir() / "icons"
    icons_dir.mkdir(parents=True, exist_ok=True)
    icon_path = icons_dir / "check_white.png"
    if not icon_path.exists():
        img = QImage(16, 16, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor("#FFFFFF"), 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        path = QPainterPath()
        path.moveTo(QPointF(3.5, 8.2))
        path.lineTo(QPointF(6.8, 11.5))
        path.lineTo(QPointF(12.6, 4.6))
        p.drawPath(path)
        p.end()
        img.save(str(icon_path))
    return str(icon_path).replace("\\", "/")


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    c = QColor(hex_color)
    return c.red(), c.green(), c.blue()


def _blend(hex_a: str, hex_b: str, t: float) -> str:
    ra, ga, ba = _hex_to_rgb(hex_a)
    rb, gb, bb = _hex_to_rgb(hex_b)
    t = max(0.0, min(1.0, t))
    r = int(round(ra + (rb - ra) * t))
    g = int(round(ga + (gb - ga) * t))
    b = int(round(ba + (bb - ba) * t))
    return f"#{r:02X}{g:02X}{b:02X}"


def _rgba(hex_color: str, alpha: float) -> str:
    r, g, b = _hex_to_rgb(hex_color)
    a = max(0.0, min(1.0, alpha))
    return f"rgba({r}, {g}, {b}, {a:.2f})"


@dataclass(frozen=True)
class MaterialTokens:
    is_dark: bool
    primary: str
    on_primary: str
    primary_hover: str
    primary_pressed: str
    primary_container: str
    on_primary_container: str
    surface: str
    surface_container: str
    surface_container_low: str
    surface_container_high: str
    on_surface: str
    on_surface_variant: str
    outline: str
    outline_variant: str
    error: str
    error_container: str
    success: str
    success_container: str


def build_material_tokens(theme: Dict[str, str]) -> MaterialTokens:
    """Derive a complete Material 3 soft-touch tonal palette from any pet color theme."""
    bg = theme.get("bubble_bg", "#FFF9FB")
    accent = theme.get("accent", "#FF6B9E")
    text = theme.get("text", "#35222B")
    border = theme.get("bubble_border", "#F5BFD1")
    is_dark = QColor(bg).lightness() < 128

    if is_dark:
        surface = _blend(bg, "#141220", 0.35)
        surface_low = _blend(surface, "#FFFFFF", 0.04)
        surface_container = _blend(surface, "#FFFFFF", 0.08)
        surface_high = _blend(surface, "#FFFFFF", 0.14)
        primary_container = _blend(surface, accent, 0.28)
        on_primary_container = "#F4F0FF"
        on_surface_variant = _blend(text, surface, 0.35)
        outline_variant = _blend(border, surface, 0.45)
        primary_hover = _blend(accent, "#FFFFFF", 0.14)
        primary_pressed = _blend(accent, "#000000", 0.12)
        error = "#FF899B"
        error_container = "#4A222B"
        success = "#6EE7B7"
        success_container = "#163B2E"
    else:
        surface = _blend(bg, "#FFFFFF", 0.22)
        surface_low = _blend(bg, accent, 0.045)
        surface_container = "#FFFFFF"
        surface_high = _blend(bg, accent, 0.10)
        primary_container = _blend("#FFFFFF", accent, 0.14)
        on_primary_container = _blend(text, accent, 0.35)
        on_surface_variant = _blend(text, "#FFFFFF", 0.42)
        outline_variant = _blend(border, "#FFFFFF", 0.30)
        primary_hover = _blend(accent, "#000000", 0.08)
        primary_pressed = _blend(accent, "#000000", 0.16)
        error = "#B3263E"
        error_container = "#FFE6EA"
        success = "#146C43"
        success_container = "#DCFCE7"

    return MaterialTokens(
        is_dark=is_dark,
        primary=accent,
        on_primary="#FFFFFF",
        primary_hover=primary_hover,
        primary_pressed=primary_pressed,
        primary_container=primary_container,
        on_primary_container=on_primary_container,
        surface=surface,
        surface_container=surface_container,
        surface_container_low=surface_low,
        surface_container_high=surface_high,
        on_surface=text,
        on_surface_variant=on_surface_variant,
        outline=border,
        outline_variant=outline_variant,
        error=error,
        error_container=error_container,
        success=success,
        success_container=success_container,
    )


def tokens_for_theme_id(theme_id: str) -> MaterialTokens:
    return build_material_tokens(COLOR_THEMES.get(theme_id, COLOR_THEMES["sakura"]))


def apply_soft_shadow(widget: QWidget, blur: float = 22.0, offset_y: float = 5.0, alpha: int = 38) -> None:
    """Attach a diffused Material-style elevation shadow to a card or container."""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0.0, offset_y)
    effect.setColor(QColor(22, 16, 32, alpha))
    widget.setGraphicsEffect(effect)


class SoftCard(QFrame):
    """Elevated Material 3 surface card with generous rounding and subtle tonal border."""

    def __init__(self, tokens: Optional[MaterialTokens] = None, radius: int = 16, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._radius = radius
        self.setObjectName("SoftCard")
        if tokens is not None:
            self.apply_tokens(tokens)
        apply_soft_shadow(self, blur=18.0, offset_y=3.0, alpha=24)

    def apply_tokens(self, t: MaterialTokens) -> None:
        self.setStyleSheet(
            f"#SoftCard {{ "
            f"background-color: {t.surface_container}; "
            f"border: 1px solid {t.outline_variant}; "
            f"border-radius: {self._radius}px; "
            f"}}"
        )


def build_dialog_stylesheet(t: MaterialTokens) -> str:
    """Material UI Soft Touch QSS for dialogs, inputs, segmented tabs, sliders, and pills."""
    hover_tonal = _rgba(t.primary, 0.12)
    pressed_tonal = _rgba(t.primary, 0.20)
    disabled_bg = _rgba(t.on_surface, 0.06)
    disabled_fg = _rgba(t.on_surface, 0.38)
    check_icon = ensure_check_icon_path()

    return f"""
        QDialog {{
            background-color: {t.surface};
            color: {t.on_surface};
            font-family: 'Segoe UI', 'Inter', sans-serif;
            font-size: 12.5px;
        }}
        QLabel {{
            color: {t.on_surface};
            background: transparent;
        }}
        QTabWidget::pane {{
            background-color: {t.surface_container};
            border: 1px solid {t.outline_variant};
            border-radius: 16px;
            margin-top: 8px;
            padding: 4px;
        }}
        QTabBar {{
            background: transparent;
        }}
        QTabBar::tab {{
            background-color: {t.surface_container_low};
            color: {t.on_surface_variant};
            border: 1px solid transparent;
            border-radius: 14px;
            padding: 7px 14px;
            margin-right: 6px;
            font-weight: 600;
            font-size: 12px;
        }}
        QTabBar::tab:hover {{
            background-color: {t.surface_container_high};
            color: {t.on_surface};
        }}
        QTabBar::tab:selected {{
            background-color: {t.primary_container};
            color: {t.on_primary_container};
            border: 1px solid {_rgba(t.primary, 0.35)};
        }}
        QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox {{
            background-color: {t.surface_container_low};
            color: {t.on_surface};
            border: 1.5px solid {t.outline_variant};
            border-radius: 12px;
            padding: 6px 12px;
            min-height: 20px;
            selection-background-color: {t.primary_container};
            selection-color: {t.on_primary_container};
        }}
        QDoubleSpinBox::up-button, QSpinBox::up-button,
        QDoubleSpinBox::down-button, QSpinBox::down-button {{
            background: transparent;
            border: none;
            width: 18px;
            margin-right: 4px;
            border-radius: 6px;
        }}
        QDoubleSpinBox::up-button:hover, QSpinBox::up-button:hover,
        QDoubleSpinBox::down-button:hover, QSpinBox::down-button:hover {{
            background: {hover_tonal};
        }}
        QLineEdit:hover, QDoubleSpinBox:hover, QSpinBox:hover, QComboBox:hover {{
            background-color: {t.surface_container_high};
            border-color: {t.outline};
        }}
        QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus {{
            background-color: {t.surface_container};
            border: 2px solid {t.primary};
        }}
        QComboBox::drop-down {{
            border: none;
            width: 26px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {t.surface_container};
            color: {t.on_surface};
            border: 1px solid {t.outline_variant};
            border-radius: 12px;
            padding: 4px;
            outline: none;
            selection-background-color: {t.primary_container};
            selection-color: {t.on_primary_container};
        }}
        QPushButton {{
            background-color: {t.surface_container_high};
            color: {t.on_surface};
            border: 1px solid {t.outline_variant};
            border-radius: 14px;
            padding: 8px 16px;
            font-weight: 600;
            font-size: 12px;
        }}
        QPushButton:hover {{
            background-color: {hover_tonal};
            border-color: {t.primary};
        }}
        QPushButton:pressed {{
            background-color: {pressed_tonal};
        }}
        QPushButton:disabled {{
            background-color: {disabled_bg};
            color: {disabled_fg};
            border-color: transparent;
        }}
        QPushButton[variant="filled"], QPushButton:default {{
            background-color: {t.primary};
            color: {t.on_primary};
            border: none;
            border-radius: 14px;
            padding: 9px 20px;
            font-weight: 700;
        }}
        QPushButton[variant="filled"]:hover, QPushButton:default:hover {{
            background-color: {t.primary_hover};
        }}
        QPushButton[variant="filled"]:pressed, QPushButton:default:pressed {{
            background-color: {t.primary_pressed};
        }}
        QPushButton[variant="text"] {{
            background-color: transparent;
            color: {t.on_surface_variant};
            border: none;
            padding: 8px 12px;
        }}
        QPushButton[variant="text"]:hover {{
            background-color: {hover_tonal};
            color: {t.on_surface};
        }}
        QCheckBox {{
            spacing: 9px;
            color: {t.on_surface};
            font-size: 12.5px;
        }}
        QCheckBox::indicator {{
            width: 18px;
            height: 18px;
            border-radius: 6px;
            border: 1.8px solid {t.outline};
            background-color: {t.surface_container_low};
        }}
        QCheckBox::indicator:hover {{
            border-color: {t.primary};
            background-color: {hover_tonal};
        }}
        QCheckBox::indicator:checked {{
            background-color: {t.primary};
            border-color: {t.primary};
            image: url("{check_icon}");
        }}
        QSlider::groove:horizontal {{
            height: 6px;
            border-radius: 3px;
            background: {t.surface_container_high};
        }}
        QSlider::sub-page:horizontal {{
            height: 6px;
            border-radius: 3px;
            background: {t.primary};
        }}
        QSlider::handle:horizontal {{
            width: 16px;
            height: 16px;
            margin: -5px 0;
            border-radius: 8px;
            background: {t.primary};
            border: 2px solid {t.surface_container};
        }}
        QSlider::handle:horizontal:hover {{
            width: 18px;
            height: 18px;
            margin: -6px 0;
            border-radius: 9px;
            background: {t.primary_hover};
        }}
    """

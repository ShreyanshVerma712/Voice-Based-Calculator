"""Material UI Soft Touch floating calculation history popup with card items & copy feedback."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config import HistoryEntry
from pet.movement import get_screen_geometry_for_point
from ui.material_theme import build_material_tokens


class HistoryPopup(QWidget):
    """Compact Material 3 elevated floating history popup with copy & replay support."""

    replay_entry = Signal(str)
    clear_requested = Signal()

    def __init__(self, theme: Dict[str, str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._theme = theme
        self._tokens = build_material_tokens(theme)
        self._entries: List[HistoryEntry] = []
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(lambda: self.copy_btn.setText("Copy Answer"))

        self.setFixedSize(316, 286)
        self._build_ui()
        self.apply_theme(theme)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(6)
        self.title_label = QLabel("Recent Calculations")
        header.addWidget(self.title_label, 1)

        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self.clear_requested.emit)
        header.addWidget(self.clear_btn)

        self.close_btn = QPushButton("×")
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.hide)
        header.addWidget(self.close_btn)
        root.addLayout(header)

        self.list_widget = QListWidget()
        self.list_widget.setSpacing(5)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        root.addWidget(self.list_widget, 1)

        self.empty_label = QLabel("No calculations yet.\nClick the pet and ask something!")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        root.addWidget(self.empty_label)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.copy_btn = QPushButton("Copy Answer")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.clicked.connect(self._copy_selected)
        footer.addWidget(self.copy_btn, 1)

        self.speak_btn = QPushButton("🔊 Speak")
        self.speak_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speak_btn.clicked.connect(self._speak_selected)
        footer.addWidget(self.speak_btn, 1)
        root.addLayout(footer)

    def apply_theme(self, theme: Dict[str, str]) -> None:
        self._theme = theme
        t = build_material_tokens(theme)
        self._tokens = t

        self.title_label.setStyleSheet(
            f"color: {t.on_surface}; font-family: 'Segoe UI'; font-size: 13px; "
            f"font-weight: 700; background: transparent;"
        )
        self.empty_label.setStyleSheet(
            f"color: {t.on_surface_variant}; font-family: 'Segoe UI'; font-size: 12px; background: transparent;"
        )
        self.list_widget.setStyleSheet(
            f"QListWidget {{ background: transparent; border: none; color: {t.on_surface}; "
            f"font-family: 'Segoe UI'; font-size: 12px; outline: none; }}"
            f"QListWidget::item {{ background: {t.surface_container_low}; border: 1px solid {t.outline_variant}; "
            f"border-radius: 12px; padding: 8px 10px; }}"
            f"QListWidget::item:hover {{ background: {t.surface_container_high}; }}"
            f"QListWidget::item:selected {{ background: {t.primary_container}; color: {t.on_primary_container}; "
            f"border-color: {t.primary}; font-weight: 600; }}"
        )
        subtle_pill = (
            f"QPushButton {{ color: {t.on_surface}; background: {t.surface_container_low}; "
            f"border: 1px solid {t.outline_variant}; border-radius: 12px; padding: 6px 12px; "
            f"font-family: 'Segoe UI'; font-size: 11.5px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {t.surface_container_high}; border-color: {t.primary}; }}"
            f"QPushButton:disabled {{ color: {t.on_surface_variant}; background: transparent; }}"
        )
        tonal_pill = (
            f"QPushButton {{ color: {t.on_primary_container}; background: {t.primary_container}; "
            f"border: none; border-radius: 12px; padding: 6px 12px; "
            f"font-family: 'Segoe UI'; font-size: 11.5px; font-weight: 700; }}"
            f"QPushButton:hover {{ background: {t.surface_container_high}; }}"
            f"QPushButton:disabled {{ color: {t.on_surface_variant}; background: {t.surface_container_low}; }}"
        )
        self.clear_btn.setStyleSheet(subtle_pill)
        self.copy_btn.setStyleSheet(subtle_pill)
        self.speak_btn.setStyleSheet(tonal_pill)
        self.close_btn.setStyleSheet(
            f"QPushButton {{ color: {t.on_surface_variant}; background: transparent; border: none; "
            f"border-radius: 12px; font-size: 15px; font-weight: bold; }}"
            f"QPushButton:hover {{ color: {t.on_surface}; background: {t.surface_container_high}; }}"
        )
        self.update()

    def set_entries(self, raw_history: List[Dict]) -> None:
        self._entries = [HistoryEntry.from_dict(x) for x in reversed(raw_history)]
        self.list_widget.clear()
        has_items = len(self._entries) > 0
        self.list_widget.setVisible(has_items)
        self.empty_label.setVisible(not has_items)
        self.copy_btn.setEnabled(has_items)
        self.speak_btn.setEnabled(has_items)
        self.clear_btn.setEnabled(has_items)

        for entry in self._entries:
            badge = "  ✓" if entry.verified else ""
            top = f"{entry.answer}{badge}" if entry.answer else "—"
            sub = entry.query or entry.expression
            item = QListWidgetItem(f"{top}   ·   {sub}")
            item.setToolTip(f"{entry.timestamp}\n{entry.expression}\n{entry.spoken_response}")
            self.list_widget.addItem(item)
        if has_items:
            self.list_widget.setCurrentRow(0)

    def show_near(self, pet_rect: QRect) -> None:
        geo = get_screen_geometry_for_point(pet_rect.center())
        x = pet_rect.left() - self.width() - 10
        if x < geo.left() + 8:
            x = pet_rect.right() + 10
        x = max(geo.left() + 8, min(geo.right() - self.width() - 8, x))
        y = max(geo.top() + 8, min(geo.bottom() - self.height() - 8, pet_rect.center().y() - self.height() // 2))
        self.move(QPoint(x, y))
        self.show()
        self.raise_()

    def _selected_entry(self) -> Optional[HistoryEntry]:
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def _copy_selected(self) -> None:
        entry = self._selected_entry()
        if entry:
            cb = QGuiApplication.clipboard()
            if cb is not None:
                cb.setText(entry.answer or entry.spoken_response)
                self.copy_btn.setText("✓ Copied!")
                self._copy_reset_timer.start(1600)

    def _speak_selected(self) -> None:
        entry = self._selected_entry()
        if entry and entry.spoken_response:
            self.replay_entry.emit(entry.spoken_response)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        self._speak_selected()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bg = QColor(self._tokens.surface_container)
        bg.setAlpha(250)
        border = QColor(self._tokens.outline_variant)
        rect = QRectF(5, 5, self.width() - 10, self.height() - 10)

        p.setPen(Qt.PenStyle.NoPen)
        for dy, alpha in ((4.0, 16), (2.0, 26)):
            p.setBrush(QColor(22, 16, 32, alpha))
            p.drawRoundedRect(rect.translated(0, dy), 20, 20)

        p.setPen(QPen(border, 1.3))
        p.setBrush(bg)
        p.drawRoundedRect(rect, 20, 20)

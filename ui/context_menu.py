"""Material UI Soft Touch right-click context menu with clean rounded translucent corners."""

from __future__ import annotations

from typing import Callable, Dict

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu, QWidget

from config import AppConfig, CHARACTERS, COLOR_THEMES
from ui.material_theme import build_material_tokens


def _menu_stylesheet(theme: Dict[str, str]) -> str:
    t = build_material_tokens(theme)
    return f"""
        QMenu {{
            background-color: {t.surface_container};
            border: 1.5px solid {t.outline_variant};
            border-radius: 16px;
            padding: 7px;
            color: {t.on_surface};
            font-family: 'Segoe UI', 'Inter', sans-serif;
            font-size: 12.5px;
        }}
        QMenu::item {{
            padding: 7px 22px 7px 14px;
            border-radius: 10px;
            margin: 1px 0px;
        }}
        QMenu::item:selected {{
            background-color: {t.primary_container};
            color: {t.on_primary_container};
            font-weight: 600;
        }}
        QMenu::separator {{
            height: 1px;
            background: {t.outline_variant};
            margin: 5px 10px;
        }}
        QMenu::indicator {{
            width: 14px;
            height: 14px;
            margin-left: 6px;
        }}
    """


def _configure_rounded_menu(menu: QMenu, theme: Dict[str, str]) -> None:
    """Fix Windows square-corner artifacts around rounded QMenu popups."""
    menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    menu.setStyleSheet(_menu_stylesheet(theme))


def build_pet_context_menu(
    config: AppConfig,
    is_sleeping: bool,
    on_listen: Callable[[], None],
    on_toggle_history: Callable[[], None],
    on_toggle_roaming: Callable[[bool], None],
    on_set_size: Callable[[int], None],
    on_set_character: Callable[[str], None],
    on_set_theme: Callable[[str], None],
    on_toggle_sounds: Callable[[bool], None],
    on_open_settings: Callable[[], None],
    on_toggle_startup: Callable[[bool], None],
    on_toggle_sleep: Callable[[], None],
    on_reset_position: Callable[[], None],
    on_exit: Callable[[], None],
    parent: QWidget | None = None,
) -> QMenu:
    theme = config.get_theme()
    menu = QMenu(parent)
    _configure_rounded_menu(menu, theme)

    act_listen = QAction(f"🎤  Ask by Voice  ({config.hotkey})", menu)
    act_listen.triggered.connect(on_listen)
    menu.addAction(act_listen)

    act_history = QAction("🧾  Calculation History", menu)
    act_history.triggered.connect(on_toggle_history)
    menu.addAction(act_history)

    menu.addSeparator()

    act_roam = QAction("Roam Desktop", menu)
    act_roam.setCheckable(True)
    act_roam.setChecked(config.roaming_enabled)
    act_roam.triggered.connect(on_toggle_roaming)
    menu.addAction(act_roam)

    size_menu = menu.addMenu("Pet Size")
    _configure_rounded_menu(size_menu, theme)
    size_group = QActionGroup(size_menu)
    size_group.setExclusive(True)
    for label, px in (("Tiny (108 px)", 108), ("Cozy (140 px)", 140), ("Big (176 px)", 176), ("Jumbo (210 px)", 210)):
        act = QAction(label, size_menu)
        act.setCheckable(True)
        act.setChecked(abs(config.pet_size - px) <= 14)
        act.triggered.connect(lambda checked=False, v=px: on_set_size(v))
        size_group.addAction(act)
        size_menu.addAction(act)

    char_menu = menu.addMenu("Character")
    _configure_rounded_menu(char_menu, theme)
    char_group = QActionGroup(char_menu)
    char_group.setExclusive(True)
    for char_id, meta in CHARACTERS.items():
        act = QAction(f"{meta['name']}  —  {meta['species']}", char_menu)
        act.setCheckable(True)
        act.setChecked(config.character == char_id)
        act.triggered.connect(lambda checked=False, cid=char_id: on_set_character(cid))
        char_group.addAction(act)
        char_menu.addAction(act)

    theme_menu = menu.addMenu("Color Theme")
    _configure_rounded_menu(theme_menu, theme)
    theme_group = QActionGroup(theme_menu)
    theme_group.setExclusive(True)
    for theme_id, meta in COLOR_THEMES.items():
        act = QAction(meta["name"], theme_menu)
        act.setCheckable(True)
        act.setChecked(config.color_theme == theme_id)
        act.triggered.connect(lambda checked=False, tid=theme_id: on_set_theme(tid))
        theme_group.addAction(act)
        theme_menu.addAction(act)

    act_sounds = QAction("Enable Sounds", menu)
    act_sounds.setCheckable(True)
    act_sounds.setChecked(config.sounds_enabled)
    act_sounds.triggered.connect(on_toggle_sounds)
    menu.addAction(act_sounds)

    menu.addSeparator()

    act_settings = QAction("⚙️  Voice, API Key & Settings…", menu)
    act_settings.triggered.connect(on_open_settings)
    menu.addAction(act_settings)

    act_startup = QAction("Launch at Windows Startup", menu)
    act_startup.setCheckable(True)
    act_startup.setChecked(config.launch_at_startup)
    act_startup.triggered.connect(on_toggle_startup)
    menu.addAction(act_startup)

    act_sleep = QAction("Wake Up" if is_sleeping else "Take a Nap", menu)
    act_sleep.triggered.connect(on_toggle_sleep)
    menu.addAction(act_sleep)

    act_reset = QAction("Reset Position", menu)
    act_reset.triggered.connect(on_reset_position)
    menu.addAction(act_reset)

    menu.addSeparator()

    act_exit = QAction("Exit Pet", menu)
    act_exit.triggered.connect(on_exit)
    menu.addAction(act_exit)

    return menu

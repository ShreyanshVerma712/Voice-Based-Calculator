"""Material UI Soft Touch first-launch setup wizard with live animated mascot preview."""

from __future__ import annotations

import threading
import time
from typing import Optional

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ai.gemini_client import GeminiCalculatorClient
from config import (
    APP_DISPLAY_NAME,
    AppConfig,
    CHARACTERS,
    COLOR_THEMES,
    DEFAULT_GEMINI_MODELS,
)
from pet.animations import PetAnimator, PetState
from pet.character import render_pet
from ui.material_theme import (
    MaterialTokens,
    SoftCard,
    build_dialog_stylesheet,
    tokens_for_theme_id,
)
from utils.secure_storage import load_api_key, save_api_key, storage_backend_name
from voice.text_to_speech import TextToSpeechService, list_system_voices


class PetPreviewWidget(QWidget):
    """Live mini animated mascot preview inside a soft Material surface chip."""

    def __init__(self, character: str = "mochi", theme_id: str = "sakura", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.character = character
        self.theme_id = theme_id
        self.animator = PetAnimator()
        self.animator.set_state(PetState.WAVING)
        self._last = time.monotonic()
        self.setFixedSize(124, 124)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_appearance(self, character: str, theme_id: str, celebrate: bool = False) -> None:
        self.character = character
        self.theme_id = theme_id
        if celebrate:
            self.animator.set_state(PetState.HAPPY)
            QTimer.singleShot(1400, lambda: self.animator.set_state(PetState.IDLE))
        self.update()

    def _tick(self) -> None:
        now = time.monotonic()
        dt = max(0.005, min(0.1, now - self._last))
        self._last = now
        self.animator.update(dt)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        theme = COLOR_THEMES.get(self.theme_id, COLOR_THEMES["sakura"])
        render_pet(p, QRectF(0, 0, self.width(), self.height()), self.character, theme, self.animator.snapshot)


class _ValidationSignals(QObject):
    finished = Signal(bool, str)


class SetupWizard(QDialog):
    """Material 3 soft-touch onboarding: API key validation, mascot, theme & voice."""

    def __init__(self, config: AppConfig, tts: Optional[TextToSpeechService] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.config = config
        self._tts = tts or TextToSpeechService()
        self._signals = _ValidationSignals()
        self._signals.finished.connect(self._on_validation_done)
        self._tokens: MaterialTokens = tokens_for_theme_id(config.color_theme)
        self._status_state = "info"  # "info", "ok", "err"

        self.setWindowTitle(f"Welcome to {APP_DISPLAY_NAME}")
        self.setModal(True)
        self.setFixedWidth(480)
        self._build_ui()
        self._apply_material_theme(self.config.color_theme)
        self._populate_voices()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(14)

        # Elevated Hero Card
        self.hero_card = SoftCard(self._tokens, radius=20, parent=self)
        hero_layout = QHBoxLayout(self.hero_card)
        hero_layout.setContentsMargins(16, 12, 18, 12)
        hero_layout.setSpacing(14)

        self.preview = PetPreviewWidget(self.config.character, self.config.color_theme, self.hero_card)
        hero_layout.addWidget(self.preview)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        self.title_lbl = QLabel(f"Meet {APP_DISPLAY_NAME}")
        self.subtitle_lbl = QLabel(
            "A tiny floating AI buddy on your desktop.\n"
            "Click anytime to ask math in English or Hinglish."
        )
        self.subtitle_lbl.setWordWrap(True)
        title_col.addStretch(1)
        title_col.addWidget(self.title_lbl)
        title_col.addWidget(self.subtitle_lbl)
        title_col.addStretch(1)
        hero_layout.addLayout(title_col, 1)
        root.addWidget(self.hero_card)

        # Elevated Configuration Card
        self.form_card = SoftCard(self._tokens, radius=18, parent=self)
        form = QFormLayout(self.form_card)
        form.setContentsMargins(18, 16, 18, 16)
        form.setSpacing(11)

        # Gemini API key + show/hide + Test Key
        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("Paste Gemini API key (AIza...)")
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        existing = load_api_key() or ""
        if existing:
            self.key_input.setText(existing)
        key_row.addWidget(self.key_input, 1)

        self.reveal_btn = QPushButton("Show")
        self.reveal_btn.setCheckable(True)
        self.reveal_btn.setFixedWidth(58)
        self.reveal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reveal_btn.toggled.connect(self._toggle_key_visibility)
        key_row.addWidget(self.reveal_btn)

        self.test_btn = QPushButton("Test")
        self.test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_btn.clicked.connect(self._test_key)
        key_row.addWidget(self.test_btn)
        form.addRow("Gemini Key:", key_row)

        self.status_label = QLabel(
            f"✓ Key loaded ({storage_backend_name()})."
            if existing
            else f"Stored securely via {storage_backend_name()}."
        )
        self.status_label.setWordWrap(True)
        self._status_state = "ok" if existing else "info"
        form.addRow("", self.status_label)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.addItems(DEFAULT_GEMINI_MODELS)
        self.model_combo.setCurrentText(self.config.gemini_model)
        form.addRow("AI Model:", self.model_combo)

        self.char_combo = QComboBox()
        for cid, meta in CHARACTERS.items():
            self.char_combo.addItem(f"{meta['name']} — {meta['species']}", cid)
        idx = self.char_combo.findData(self.config.character)
        if idx >= 0:
            self.char_combo.setCurrentIndex(idx)
        self.char_combo.currentIndexChanged.connect(self._on_appearance_changed)
        form.addRow("Character:", self.char_combo)

        self.theme_combo = QComboBox()
        for tid, meta in COLOR_THEMES.items():
            self.theme_combo.addItem(meta["name"], tid)
        idx = self.theme_combo.findData(self.config.color_theme)
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)
        self.theme_combo.currentIndexChanged.connect(self._on_appearance_changed)
        form.addRow("Theme:", self.theme_combo)

        voice_row = QHBoxLayout()
        voice_row.setSpacing(6)
        self.voice_combo = QComboBox()
        voice_row.addWidget(self.voice_combo, 1)
        self.voice_test_btn = QPushButton("▶ Test")
        self.voice_test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.voice_test_btn.clicked.connect(self._test_voice)
        voice_row.addWidget(self.voice_test_btn)
        form.addRow("Pet Voice:", voice_row)

        root.addWidget(self.form_card)

        self.hint_label = QLabel("Tip: Get a free API key at Google AI Studio (aistudio.google.com).")
        root.addWidget(self.hint_label)

        # Footer action pills
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.skip_btn = QPushButton("Use Offline for Now")
        self.skip_btn.setProperty("variant", "text")
        self.skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_btn.clicked.connect(self._launch_without_key)
        btn_row.addWidget(self.skip_btn)
        btn_row.addStretch(1)

        self.launch_btn = QPushButton("Launch Desktop Pet ✨")
        self.launch_btn.setProperty("variant", "filled")
        self.launch_btn.setDefault(True)
        self.launch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.launch_btn.clicked.connect(self._save_and_launch)
        btn_row.addWidget(self.launch_btn)
        root.addLayout(btn_row)

    def _apply_material_theme(self, theme_id: str) -> None:
        t = tokens_for_theme_id(theme_id)
        self._tokens = t
        self.setStyleSheet(build_dialog_stylesheet(t))
        self.hero_card.apply_tokens(t)
        self.form_card.apply_tokens(t)
        self.title_lbl.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {t.on_surface};")
        self.subtitle_lbl.setStyleSheet(f"font-size: 12px; color: {t.on_surface_variant};")
        self.hint_label.setStyleSheet(f"font-size: 11px; color: {t.on_surface_variant}; padding-left: 4px;")
        self._refresh_status_style()

    def _refresh_status_style(self) -> None:
        t = self._tokens
        if self._status_state == "ok":
            color, weight = t.success, "600"
        elif self._status_state == "err":
            color, weight = t.error, "600"
        else:
            color, weight = t.on_surface_variant, "400"
        self.status_label.setStyleSheet(f"font-size: 11px; color: {color}; font-weight: {weight};")

    def _toggle_key_visibility(self, checked: bool) -> None:
        self.key_input.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        self.reveal_btn.setText("Hide" if checked else "Show")

    def _populate_voices(self) -> None:
        self.voice_combo.clear()
        self.voice_combo.addItem("System Default", "")
        for v in list_system_voices():
            self.voice_combo.addItem(v.name, v.id)
        if self.config.tts_voice:
            idx = self.voice_combo.findData(self.config.tts_voice)
            if idx >= 0:
                self.voice_combo.setCurrentIndex(idx)

    def _on_appearance_changed(self) -> None:
        cid = self.char_combo.currentData() or "mochi"
        tid = self.theme_combo.currentData() or "sakura"
        self.preview.set_appearance(cid, tid, celebrate=True)
        self._apply_material_theme(tid)

    def _test_key(self) -> None:
        key = self.key_input.text().strip()
        model = self.model_combo.currentText().strip() or "gemini-2.5-flash"
        if not key:
            self._status_state = "err"
            self.status_label.setText("Please paste a Gemini API key first.")
            self._refresh_status_style()
            return
        self.test_btn.setEnabled(False)
        self._status_state = "info"
        self.status_label.setText("Testing connection to Gemini...")
        self._refresh_status_style()
        self.preview.animator.set_state(PetState.THINKING)

        def _run() -> None:
            client = GeminiCalculatorClient(api_key=key, model=model)
            ok, msg = client.test_api_key()
            self._signals.finished.emit(ok, msg)

        threading.Thread(target=_run, daemon=True, name="setup-key-test").start()

    def _on_validation_done(self, ok: bool, message: str) -> None:
        self.test_btn.setEnabled(True)
        if ok:
            self._status_state = "ok"
            self.status_label.setText(f"✓ {message}")
            self.preview.animator.set_state(PetState.HAPPY)
        else:
            self._status_state = "err"
            self.status_label.setText(f"⚠ {message}")
            self.preview.animator.set_state(PetState.ERROR)
        self._refresh_status_style()

    def _test_voice(self) -> None:
        voice_id = self.voice_combo.currentData() or ""
        name = CHARACTERS.get(self.char_combo.currentData() or "mochi", {}).get("name", "Mochi")
        self.preview.animator.set_state(PetState.SPEAKING)
        self._tts.speak(
            f"Hi! I am {name}, your calculator pet! 250 times 35 is 8,750!",
            voice_id=voice_id,
            rate=self.config.tts_rate,
            on_done=lambda: QTimer.singleShot(0, lambda: self.preview.animator.set_state(PetState.IDLE)),
        )

    def _apply_selections(self) -> None:
        self.config.character = self.char_combo.currentData() or "mochi"
        self.config.color_theme = self.theme_combo.currentData() or "sakura"
        self.config.gemini_model = self.model_combo.currentText().strip() or "gemini-2.5-flash"
        self.config.tts_voice = self.voice_combo.currentData() or ""
        self.config.setup_complete = True

    def _launch_without_key(self) -> None:
        self._apply_selections()
        self.accept()

    def _save_and_launch(self) -> None:
        key = self.key_input.text().strip()
        if key and not save_api_key(key):
            self._status_state = "err"
            self.status_label.setText("⚠ Could not save API key to secure storage.")
            self._refresh_status_style()
            return
        self._apply_selections()
        self.accept()

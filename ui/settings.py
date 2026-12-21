"""Material UI Soft Touch tabbed Settings dialog with live theme adaptation."""

from __future__ import annotations

import threading
from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ai.gemini_client import GeminiCalculatorClient
from config import (
    AppConfig,
    CHARACTERS,
    COLOR_THEMES,
    DEFAULT_GEMINI_MODELS,
)
from ui.hotkey import parse_hotkey
from ui.material_theme import (
    MaterialTokens,
    SoftCard,
    build_dialog_stylesheet,
    tokens_for_theme_id,
)
from ui.setup_wizard import PetPreviewWidget
from utils.secure_storage import delete_api_key, load_api_key, save_api_key, storage_backend_name
from voice.speech_recognition import (
    is_faster_whisper_available,
    is_speech_recognition_available,
)
from voice.text_to_speech import TextToSpeechService, list_system_voices


class _KeyCheckSignals(QObject):
    done = Signal(bool, str)


class SettingsDialog(QDialog):
    """Unified Material 3 soft-touch settings window."""

    settings_saved = Signal()

    def __init__(self, config: AppConfig, tts: TextToSpeechService, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.config = config
        self._tts = tts
        self._signals = _KeyCheckSignals()
        self._signals.done.connect(self._on_key_test_done)
        self._tokens: MaterialTokens = tokens_for_theme_id(config.color_theme)
        self._key_state = "ok" if load_api_key() else "err"

        self.setWindowTitle("Pebble Calc Pet — Settings")
        self.setModal(True)
        self.setFixedWidth(520)
        self._build_ui()
        self._apply_material_theme(self.config.color_theme)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        tabs = QTabWidget()
        tabs.tabBar().setUsesScrollButtons(False)
        tabs.tabBar().setExpanding(True)
        tabs.addTab(self._build_pet_tab(), "Pet")
        tabs.addTab(self._build_voice_tab(), "Voice & Mic")
        tabs.addTab(self._build_ai_tab(), "Gemini AI")
        root.addWidget(tabs)
        self.setMinimumHeight(540)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setProperty("variant", "text")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        save_btn = QPushButton("Save Changes")
        save_btn.setProperty("variant", "filled")
        save_btn.setDefault(True)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save)
        btn_row.addWidget(save_btn)
        root.addLayout(btn_row)

    def _build_pet_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        self.appearance_card = SoftCard(self._tokens, radius=14, parent=w)
        top = QHBoxLayout(self.appearance_card)
        top.setContentsMargins(12, 10, 14, 10)
        top.setSpacing(12)
        self.preview = PetPreviewWidget(self.config.character, self.config.color_theme, self.appearance_card)
        top.addWidget(self.preview)

        form = QFormLayout()
        form.setSpacing(9)
        self.char_combo = QComboBox()
        for cid, meta in CHARACTERS.items():
            self.char_combo.addItem(f"{meta['name']} ({meta['species']})", cid)
        self.char_combo.setCurrentIndex(max(0, self.char_combo.findData(self.config.character)))
        self.char_combo.currentIndexChanged.connect(self._refresh_preview)
        form.addRow("Character:", self.char_combo)

        self.theme_combo = QComboBox()
        for tid, meta in COLOR_THEMES.items():
            self.theme_combo.addItem(meta["name"], tid)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(self.config.color_theme)))
        self.theme_combo.currentIndexChanged.connect(self._refresh_preview)
        form.addRow("Theme:", self.theme_combo)

        size_row = QHBoxLayout()
        size_row.setSpacing(8)
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(96, 220)
        self.size_slider.setValue(self.config.pet_size)
        self.size_val = QLabel(f"{self.config.pet_size} px")
        self.size_val.setFixedWidth(48)
        self.size_slider.valueChanged.connect(lambda v: self.size_val.setText(f"{v} px"))
        size_row.addWidget(self.size_slider, 1)
        size_row.addWidget(self.size_val)
        form.addRow("Size:", size_row)
        top.addLayout(form, 1)
        layout.addWidget(self.appearance_card)

        bform = QFormLayout()
        bform.setContentsMargins(4, 2, 4, 2)
        bform.setSpacing(9)
        self.roam_chk = QCheckBox("Roam around desktop when idle")
        self.roam_chk.setChecked(self.config.roaming_enabled)
        bform.addRow(self.roam_chk)

        self.cursor_chk = QCheckBox("Follow mouse cursor subtly when nearby")
        self.cursor_chk.setChecked(self.config.follow_cursor)
        bform.addRow(self.cursor_chk)

        self.sounds_chk = QCheckBox("Play cute activation & calculation sound effects")
        self.sounds_chk.setChecked(self.config.sounds_enabled)
        bform.addRow(self.sounds_chk)

        self.startup_chk = QCheckBox("Launch automatically at Windows startup")
        self.startup_chk.setChecked(self.config.launch_at_startup)
        bform.addRow(self.startup_chk)

        self.act_combo = QComboBox()
        self.act_combo.addItem("Single click on pet", "single")
        self.act_combo.addItem("Double click on pet", "double")
        self.act_combo.setCurrentIndex(max(0, self.act_combo.findData(self.config.activation_mode)))
        bform.addRow("Activation:", self.act_combo)

        hk_row = QHBoxLayout()
        hk_row.setSpacing(8)
        self.hotkey_input = QLineEdit(self.config.hotkey)
        self.hotkey_input.setPlaceholderText("e.g. Ctrl+Alt+C")
        self.hotkey_input.textChanged.connect(self._validate_hotkey_input)
        hk_row.addWidget(self.hotkey_input, 1)
        self.hotkey_badge = QLabel("Valid")
        hk_row.addWidget(self.hotkey_badge)
        bform.addRow("Global Shortcut:", hk_row)

        self.bubble_spin = QDoubleSpinBox()
        self.bubble_spin.setRange(3.0, 20.0)
        self.bubble_spin.setSingleStep(0.5)
        self.bubble_spin.setSuffix(" s")
        self.bubble_spin.setValue(self.config.bubble_duration_seconds)
        bform.addRow("Bubble Duration:", self.bubble_spin)

        layout.addLayout(bform)
        layout.addStretch(1)
        return w

    def _build_voice_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(11)

        self.tts_chk = QCheckBox("Speak answers aloud")
        self.tts_chk.setChecked(self.config.tts_enabled)
        form.addRow(self.tts_chk)

        vrow = QHBoxLayout()
        vrow.setSpacing(8)
        self.voice_combo = QComboBox()
        self.voice_combo.addItem("System Default", "")
        for v in list_system_voices():
            self.voice_combo.addItem(v.name, v.id)
        if self.config.tts_voice:
            idx = self.voice_combo.findData(self.config.tts_voice)
            if idx >= 0:
                self.voice_combo.setCurrentIndex(idx)
        vrow.addWidget(self.voice_combo, 1)
        test_v = QPushButton("▶ Test")
        test_v.setCursor(Qt.CursorShape.PointingHandCursor)
        test_v.clicked.connect(self._test_voice)
        vrow.addWidget(test_v)
        form.addRow("TTS Voice:", vrow)

        rate_row = QHBoxLayout()
        rate_row.setSpacing(8)
        self.rate_slider = QSlider(Qt.Orientation.Horizontal)
        self.rate_slider.setRange(100, 280)
        self.rate_slider.setValue(self.config.tts_rate)
        self.rate_label = QLabel(f"{self.config.tts_rate} wpm")
        self.rate_label.setFixedWidth(56)
        self.rate_slider.valueChanged.connect(lambda v: self.rate_label.setText(f"{v} wpm"))
        rate_row.addWidget(self.rate_slider, 1)
        rate_row.addWidget(self.rate_label)
        form.addRow("Speaking Speed:", rate_row)

        self.stt_combo = QComboBox()
        fw_status = "ready" if is_faster_whisper_available() else "not installed"
        sr_status = "ready" if is_speech_recognition_available() else "not installed"
        self.stt_combo.addItem(f"Faster-Whisper (offline — {fw_status})", "faster-whisper")
        self.stt_combo.addItem(f"Google Web Speech ({sr_status})", "google-web")
        self.stt_combo.addItem("Gemini Audio (direct English + Hinglish)", "gemini-audio")
        self.stt_combo.setCurrentIndex(max(0, self.stt_combo.findData(self.config.stt_engine)))
        form.addRow("Speech Engine:", self.stt_combo)

        self.whisper_combo = QComboBox()
        self.whisper_combo.addItems(["tiny", "base", "small"])
        self.whisper_combo.setCurrentText(self.config.whisper_model)
        form.addRow("Whisper Model:", self.whisper_combo)

        self.lang_combo = QComboBox()
        self.lang_combo.addItem("Auto (English & Hinglish)", "auto")
        self.lang_combo.addItem("English", "en")
        self.lang_combo.addItem("Hindi / Hinglish", "hi")
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(self.config.stt_language)))
        form.addRow("Language:", self.lang_combo)

        self.timeout_spin = QDoubleSpinBox()
        self.timeout_spin.setRange(4.0, 30.0)
        self.timeout_spin.setSuffix(" s")
        self.timeout_spin.setValue(self.config.listen_timeout_seconds)
        form.addRow("Listen Timeout:", self.timeout_spin)

        self.silence_spin = QDoubleSpinBox()
        self.silence_spin.setRange(0.7, 5.0)
        self.silence_spin.setSingleStep(0.1)
        self.silence_spin.setSuffix(" s")
        self.silence_spin.setValue(self.config.silence_duration_seconds)
        form.addRow("Silence Stop Delay:", self.silence_spin)

        self.noise_chk = QCheckBox("Auto-calibrate background room noise")
        self.noise_chk.setChecked(self.config.auto_noise_calibration)
        form.addRow(self.noise_chk)

        return w

    def _build_ai_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(11)

        existing = load_api_key() or ""
        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText(
            "Stored securely — leave blank to keep current" if existing else "Enter Gemini API key (AIza...)"
        )
        key_row.addWidget(self.key_input, 1)

        self.reveal_btn = QPushButton("Show")
        self.reveal_btn.setCheckable(True)
        self.reveal_btn.setFixedWidth(58)
        self.reveal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reveal_btn.toggled.connect(self._toggle_key_visibility)
        key_row.addWidget(self.reveal_btn)

        self.test_key_btn = QPushButton("Test")
        self.test_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_key_btn.clicked.connect(self._test_key)
        key_row.addWidget(self.test_key_btn)
        form.addRow("Gemini API Key:", key_row)

        self.key_status = QLabel(
            f"{'✓ API key saved' if existing else '⚠ No API key configured yet'} ({storage_backend_name()})"
        )
        self.key_status.setWordWrap(True)
        form.addRow("", self.key_status)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.addItems(DEFAULT_GEMINI_MODELS)
        self.model_combo.setCurrentText(self.config.gemini_model)
        form.addRow("Gemini Model:", self.model_combo)

        clear_btn = QPushButton("Remove Saved API Key")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._remove_key)
        form.addRow("", clear_btn)

        self.ai_note_label = QLabel(
            "Calculations are sent to Gemini with a strict math prompt, then independently "
            "verified using Python's Decimal / SymPy whenever possible (never using eval())."
        )
        self.ai_note_label.setWordWrap(True)
        form.addRow(self.ai_note_label)
        return w

    def _apply_material_theme(self, theme_id: str) -> None:
        t = tokens_for_theme_id(theme_id)
        self._tokens = t
        self.setStyleSheet(build_dialog_stylesheet(t))
        self.appearance_card.apply_tokens(t)
        self.ai_note_label.setStyleSheet(f"font-size: 11px; color: {t.on_surface_variant}; margin-top: 6px;")
        self._refresh_key_status_style()
        self._validate_hotkey_input(self.hotkey_input.text())

    def _refresh_key_status_style(self) -> None:
        t = self._tokens
        if self._key_state == "ok":
            color = t.success
        elif self._key_state == "err":
            color = t.error
        else:
            color = t.on_surface_variant
        self.key_status.setStyleSheet(f"font-size: 11px; color: {color}; font-weight: 600;")

    def _validate_hotkey_input(self, text: str) -> None:
        t = self._tokens
        if parse_hotkey(text.strip()):
            self.hotkey_badge.setText("✓ Ready")
            self.hotkey_badge.setStyleSheet(
                f"color: {t.success}; background: {t.success_container}; border-radius: 10px; "
                f"padding: 3px 9px; font-size: 10.5px; font-weight: 700;"
            )
        else:
            self.hotkey_badge.setText("Invalid")
            self.hotkey_badge.setStyleSheet(
                f"color: {t.error}; background: {t.error_container}; border-radius: 10px; "
                f"padding: 3px 9px; font-size: 10.5px; font-weight: 700;"
            )

    def _toggle_key_visibility(self, checked: bool) -> None:
        self.key_input.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        self.reveal_btn.setText("Hide" if checked else "Show")

    def _refresh_preview(self) -> None:
        cid = self.char_combo.currentData() or "mochi"
        tid = self.theme_combo.currentData() or "sakura"
        self.preview.set_appearance(cid, tid, celebrate=True)
        self._apply_material_theme(tid)

    def _test_voice(self) -> None:
        self._tts.speak(
            "250 multiplied by 35 is 8,750!",
            voice_id=self.voice_combo.currentData() or "",
            rate=self.rate_slider.value(),
        )

    def _test_key(self) -> None:
        key = self.key_input.text().strip() or (load_api_key() or "")
        model = self.model_combo.currentText().strip() or "gemini-2.5-flash"
        self.test_key_btn.setEnabled(False)
        self._key_state = "info"
        self.key_status.setText("Testing Gemini API key...")
        self._refresh_key_status_style()

        def _run() -> None:
            ok, msg = GeminiCalculatorClient(api_key=key, model=model).test_api_key()
            self._signals.done.emit(ok, msg)

        threading.Thread(target=_run, daemon=True, name="settings-key-test").start()

    def _on_key_test_done(self, ok: bool, msg: str) -> None:
        self.test_key_btn.setEnabled(True)
        self._key_state = "ok" if ok else "err"
        self.key_status.setText(("✓ " if ok else "⚠ ") + msg)
        self._refresh_key_status_style()

    def _remove_key(self) -> None:
        delete_api_key()
        self.key_input.clear()
        self._key_state = "err"
        self.key_status.setText("Removed saved API key.")
        self._refresh_key_status_style()

    def _save(self) -> None:
        new_key = self.key_input.text().strip()
        if new_key:
            save_api_key(new_key)

        self.config.character = self.char_combo.currentData() or "mochi"
        self.config.color_theme = self.theme_combo.currentData() or "sakura"
        self.config.pet_size = self.size_slider.value()
        self.config.roaming_enabled = self.roam_chk.isChecked()
        self.config.follow_cursor = self.cursor_chk.isChecked()
        self.config.sounds_enabled = self.sounds_chk.isChecked()
        self.config.launch_at_startup = self.startup_chk.isChecked()
        self.config.activation_mode = self.act_combo.currentData() or "single"

        candidate_hk = self.hotkey_input.text().strip()
        if parse_hotkey(candidate_hk):
            self.config.hotkey = candidate_hk

        self.config.bubble_duration_seconds = float(self.bubble_spin.value())

        self.config.tts_enabled = self.tts_chk.isChecked()
        self.config.tts_voice = self.voice_combo.currentData() or ""
        self.config.tts_rate = self.rate_slider.value()
        self.config.stt_engine = self.stt_combo.currentData() or "faster-whisper"
        self.config.whisper_model = self.whisper_combo.currentText()
        self.config.stt_language = self.lang_combo.currentData() or "auto"
        self.config.listen_timeout_seconds = float(self.timeout_spin.value())
        self.config.silence_duration_seconds = float(self.silence_spin.value())
        self.config.auto_noise_calibration = self.noise_chk.isChecked()

        self.config.gemini_model = self.model_combo.currentText().strip() or "gemini-2.5-flash"
        self.config.sanitize()
        self.settings_saved.emit()
        self.accept()

"""Entry point and async orchestrator for Pebble Calc Pet — Cute AI Voice Calculator."""

from __future__ import annotations

import sys
import threading
from datetime import datetime
from typing import Optional

from PySide6.QtCore import QObject, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from ai.gemini_client import CalculationResponse, GeminiCalculatorClient
from config import (
    APP_DISPLAY_NAME,
    COLOR_THEMES,
    ConfigManager,
    HistoryEntry,
)
from pet.animations import AnimationSnapshot, PetState
from pet.character import render_pet
from pet.speech_bubble import SpeechBubble
from pet.window import PetWindow
from ui.context_menu import build_pet_context_menu
from ui.history_popup import HistoryPopup
from ui.hotkey import GlobalHotkeyManager
from ui.settings import SettingsDialog
from ui.setup_wizard import SetupWizard
from utils.logger import get_logger, setup_logging
from utils.secure_storage import load_api_key
from utils.startup import set_startup_enabled
from voice.microphone import MicrophoneRecorder
from voice.sound_fx import ensure_sound_assets, play_sound
from voice.speech_recognition import SpeechToTextEngine
from voice.text_to_speech import TextToSpeechService

log = get_logger("main")


def _make_tray_icon(character: str, theme_id: str) -> QIcon:
    """Render a crisp 64×64 tray icon directly from the selected mascot character."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    theme = COLOR_THEMES.get(theme_id, COLOR_THEMES["sakura"])
    snap = AnimationSnapshot(state=PetState.IDLE, mouth_smile=0.75)
    render_pet(painter, QRectF(0, 0, 64, 64), character, theme, snap)
    painter.end()
    return QIcon(pm)


class _WorkerSignals(QObject):
    audio_level = Signal(int, float)
    transcribed = Signal(int, str)
    calculation_ready = Signal(int, object)  # CalculationResponse
    workflow_error = Signal(int, str, bool)  # session_id, message, show_retry
    cancelled = Signal(int)
    tts_started = Signal(int)
    tts_finished = Signal(int, bool)  # session_id, was_success


class PetAppController(QObject):
    """Wires pet window, speech bubble, voice pipeline, Gemini AI, settings, and tray icon."""

    def __init__(self, app: QApplication) -> None:
        super().__init__()
        self.app = app
        self.config_mgr = ConfigManager()
        self.config = self.config_mgr.config

        # Ensure cute .wav cue files exist in assets/sounds/
        ensure_sound_assets()

        # Core services
        self.recorder = MicrophoneRecorder()
        self.stt = SpeechToTextEngine()
        self.tts = TextToSpeechService()
        self.gemini = GeminiCalculatorClient(
            api_key=load_api_key(),
            model=self.config.gemini_model,
        )

        # Async worker coordination
        self._session_id = 0
        self._busy = False
        self._last_spoken = ""
        self._signals = _WorkerSignals()
        self._signals.audio_level.connect(self._on_audio_level)
        self._signals.transcribed.connect(self._on_transcribed)
        self._signals.calculation_ready.connect(self._on_calculation_ready)
        self._signals.workflow_error.connect(self._on_workflow_error)
        self._signals.cancelled.connect(self._on_cancelled)
        self._signals.tts_started.connect(self._on_tts_started)
        self._signals.tts_finished.connect(self._on_tts_finished)

        # Floating UI components
        self.pet = PetWindow(self.config)
        self.bubble = SpeechBubble(self.config.get_theme())
        self.bubble.set_auto_hide_seconds(self.config.bubble_duration_seconds)
        self.history_popup = HistoryPopup(self.config.get_theme())

        # Wire UI signals
        self.pet.activated.connect(self.start_voice_interaction)
        self.pet.context_menu_requested.connect(self.show_context_menu)
        self.pet.position_changed.connect(self._save_position)

        self.bubble.cancel_requested.connect(self.cancel_interaction)
        self.bubble.retry_requested.connect(self.start_voice_interaction)
        self.bubble.replay_requested.connect(self._replay_last_answer)
        self.bubble.dismissed.connect(self._on_bubble_dismissed)

        self.history_popup.replay_entry.connect(self._speak_text_only)
        self.history_popup.clear_requested.connect(self._clear_history)

        # Keep speech bubble anchored smoothly when pet roams or is dragged
        self._anchor_timer = QTimer(self)
        self._anchor_timer.setInterval(33)
        self._anchor_timer.timeout.connect(self._sync_bubble_anchor)
        self._anchor_timer.start()

        # Global hotkey (zero polling CPU on Windows)
        self.hotkey = GlobalHotkeyManager(self.app, self)
        self.hotkey.triggered.connect(self.start_voice_interaction)
        self.hotkey.register(self.config.hotkey)

        # System tray icon
        self.tray: Optional[QSystemTrayIcon] = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(_make_tray_icon(self.config.character, self.config.color_theme), self)
            self.tray.setToolTip(f"{APP_DISPLAY_NAME} — Click pet to calculate!")
            self.tray.activated.connect(self._on_tray_activated)
            self._rebuild_tray_menu()
            self.tray.show()

        self._settings_dialog: Optional[SettingsDialog] = None

    def start(self) -> None:
        if not self.config.setup_complete:
            wizard = SetupWizard(self.config, tts=self.tts)
            if wizard.exec() != SetupWizard.DialogCode.Accepted:
                # Even if closed early, persist defaults cleanly and exit
                log.info("Setup wizard dismissed before launch.")
                QTimer.singleShot(0, self.quit_app)
                return
            self.config_mgr.save()
            self._reload_runtime_config()

        self.pet.show()
        self.pet.wave_hello(2.5)
        play_sound("hello", self.config.sounds_enabled)

        greeting = (
            f"Click me or press {self.config.hotkey} to ask a math question!"
            if self.gemini.has_key()
            else "Running offline! Right-click → Settings to add your Gemini API key."
        )
        self.bubble.show_info(self.pet.geometry(), "Hi there!", greeting, duration_ms=5200)
        log.info("%s started (character=%s, theme=%s).", APP_DISPLAY_NAME, self.config.character, self.config.color_theme)

    def _sync_bubble_anchor(self) -> None:
        if self.bubble.isVisible():
            self.bubble.reposition(self.pet.geometry())
        if self.history_popup.isVisible():
            self.history_popup.show_near(self.pet.geometry())

    def _save_position(self, x: int, y: int) -> None:
        self.config.last_x = x
        self.config.last_y = y
        self.config_mgr.save()

    def _reload_runtime_config(self) -> None:
        self.gemini.configure(load_api_key(), self.config.gemini_model)
        self.pet.apply_config(self.config)
        self.bubble.apply_theme(self.config.get_theme())
        self.bubble.set_auto_hide_seconds(self.config.bubble_duration_seconds)
        self.history_popup.apply_theme(self.config.get_theme())
        self.hotkey.register(self.config.hotkey)
        set_startup_enabled(self.config.launch_at_startup)
        if self.tray is not None:
            self.tray.setIcon(_make_tray_icon(self.config.character, self.config.color_theme))
            self._rebuild_tray_menu()

    # --- Voice -> STT -> Gemini -> Verify -> Speak Workflow ---

    def start_voice_interaction(self) -> None:
        if self._busy:
            # Clicking again while listening gracefully cancels
            if self.recorder.is_recording:
                self.cancel_interaction()
            return

        self._session_id += 1
        sid = self._session_id
        self._busy = True
        self.tts.stop()
        self.history_popup.hide()

        self.pet.set_workflow_state(PetState.LISTENING)
        play_sound("activate", self.config.sounds_enabled)
        self.bubble.show_listening(self.pet.geometry(), "Listening... speak now")

        # Snapshot config for thread safety
        timeout_s = self.config.listen_timeout_seconds
        silence_s = self.config.silence_duration_seconds
        silence_thr = self.config.silence_threshold
        auto_cal = self.config.auto_noise_calibration
        stt_engine = self.config.stt_engine
        whisper_model = self.config.whisper_model
        stt_lang = self.config.stt_language

        def _pipeline() -> None:
            # 1. Capture utterance on demand
            rec = self.recorder.record_utterance(
                timeout_seconds=timeout_s,
                silence_duration=silence_s,
                silence_threshold=silence_thr,
                auto_calibrate=auto_cal,
                on_level=lambda lvl: self._signals.audio_level.emit(sid, lvl),
            )
            if sid != self._session_id:
                return
            if rec.cancelled:
                self._signals.cancelled.emit(sid)
                return
            if not rec.ok or rec.audio is None:
                self._signals.workflow_error.emit(sid, rec.error_message or "I didn't hear anything.", True)
                return

            # 2. Speech-to-text (English & Hinglish)
            self._signals.transcribed.emit(sid, "")
            stt_res = self.stt.transcribe(
                rec.audio,
                sample_rate=rec.sample_rate,
                engine=stt_engine,
                whisper_model=whisper_model,
                language=stt_lang,
                gemini_client=self.gemini,
            )
            if sid != self._session_id:
                return
            if not stt_res.ok or not stt_res.text:
                self._signals.workflow_error.emit(
                    sid, stt_res.error_message or "Speech recognition failed. Tap Retry!", True
                )
                return

            # Show recognized query immediately in the speech bubble
            self._signals.transcribed.emit(sid, stt_res.text)

            # 3. Gemini API calculation + independent Decimal/SymPy validation
            calc = self.gemini.calculate(stt_res.text)
            if sid != self._session_id:
                return
            self._signals.calculation_ready.emit(sid, calc)

        threading.Thread(target=_pipeline, daemon=True, name=f"voice-pipe-{sid}").start()

    def cancel_interaction(self) -> None:
        self._session_id += 1
        self._busy = False
        self.recorder.cancel()
        self.tts.stop()
        play_sound("cancel", self.config.sounds_enabled)
        self.pet.set_workflow_state(None)
        self.bubble.fade_out()

    def _on_audio_level(self, sid: int, level: float) -> None:
        if sid != self._session_id:
            return
        self.pet.set_audio_level(level)
        self.bubble.set_audio_level(level)

    def _on_transcribed(self, sid: int, text: str) -> None:
        if sid != self._session_id:
            return
        if not text:
            play_sound("thinking", self.config.sounds_enabled)
            self.pet.set_workflow_state(PetState.THINKING)
            self.bubble.show_thinking(self.pet.geometry(), "Understanding your voice...")
        else:
            self.pet.set_workflow_state(PetState.THINKING)
            self.bubble.show_thinking(self.pet.geometry(), text)

    def _on_calculation_ready(self, sid: int, calc: CalculationResponse) -> None:
        if sid != self._session_id:
            return
        self._busy = False

        if not calc.ok:
            play_sound("error", self.config.sounds_enabled)
            self.pet.set_workflow_state(PetState.ERROR, transient_seconds=3.2)
            self.bubble.show_error(self.pet.geometry(), calc.error_message or calc.spoken_response, show_retry=True)
            return

        # Save to floating history
        if calc.is_math:
            entry = HistoryEntry(
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M"),
                query=calc.query,
                expression=calc.expression,
                answer=calc.display_answer or calc.answer,
                spoken_response=calc.spoken_response,
                verified=calc.verified,
                source=calc.source,
            )
            self.config.add_history(entry)
            self.config_mgr.save()
            if self.history_popup.isVisible():
                self.history_popup.set_entries(self.config.history)

        self._last_spoken = calc.spoken_response
        play_sound("success", self.config.sounds_enabled)
        self.bubble.show_result(
            self.pet.geometry(),
            query=calc.query,
            display_answer=calc.display_answer if calc.is_math else "",
            spoken_text=calc.spoken_response,
            verified=calc.verified and calc.source == "gemini",
            offline=(calc.source == "local"),
        )

        if self.config.tts_enabled and calc.spoken_response:
            self.pet.set_workflow_state(PetState.SPEAKING)
            self.tts.speak(
                calc.spoken_response,
                voice_id=self.config.tts_voice,
                rate=self.config.tts_rate,
                on_start=lambda: self._signals.tts_started.emit(sid),
                on_done=lambda: self._signals.tts_finished.emit(sid, calc.is_math),
            )
        elif calc.is_math:
            self.pet.set_workflow_state(PetState.HAPPY, transient_seconds=2.8)
        else:
            self.pet.set_workflow_state(PetState.IDLE)

    def _on_workflow_error(self, sid: int, message: str, show_retry: bool) -> None:
        if sid != self._session_id:
            return
        self._busy = False
        play_sound("error", self.config.sounds_enabled)
        self.pet.set_workflow_state(PetState.ERROR, transient_seconds=3.2)
        self.bubble.show_error(self.pet.geometry(), message, show_retry=show_retry)

    def _on_cancelled(self, sid: int) -> None:
        if sid != self._session_id:
            return
        self._busy = False
        self.pet.set_workflow_state(None)
        self.bubble.fade_out()

    def _on_tts_started(self, sid: int) -> None:
        if sid != self._session_id:
            return
        self.pet.set_workflow_state(PetState.SPEAKING)

    def _on_tts_finished(self, sid: int, was_success: bool) -> None:
        if sid != self._session_id:
            return
        if was_success:
            self.pet.set_workflow_state(PetState.HAPPY, transient_seconds=2.2)
        else:
            self.pet.set_workflow_state(None)
        self.bubble.schedule_hide_after_speech(3200)

    def _on_bubble_dismissed(self) -> None:
        if not self._busy:
            self.pet.set_workflow_state(None)

    def _replay_last_answer(self) -> None:
        if self._last_spoken:
            self._speak_text_only(self._last_spoken)

    def _speak_text_only(self, text: str) -> None:
        sid = self._session_id
        self.pet.set_workflow_state(PetState.SPEAKING)
        self.tts.speak(
            text,
            voice_id=self.config.tts_voice,
            rate=self.config.tts_rate,
            on_done=lambda: self._signals.tts_finished.emit(sid, False),
        )

    # --- Context Menu, Tray, History & Settings ---

    def _make_context_menu(self):
        return build_pet_context_menu(
            config=self.config,
            is_sleeping=(self.pet.animator.state == PetState.SLEEPING),
            on_listen=self.start_voice_interaction,
            on_toggle_history=self.toggle_history,
            on_toggle_roaming=self._set_roaming,
            on_set_size=self._set_size,
            on_set_character=self._set_character,
            on_set_theme=self._set_theme,
            on_toggle_sounds=self._set_sounds,
            on_open_settings=self.open_settings,
            on_toggle_startup=self._set_startup,
            on_toggle_sleep=self.pet.toggle_sleep,
            on_reset_position=self.pet.reset_position,
            on_exit=self.quit_app,
            parent=None,
        )

    def _rebuild_tray_menu(self) -> None:
        if self.tray is not None:
            self.tray.setContextMenu(self._make_context_menu())

    def show_context_menu(self, global_pos: QPoint) -> None:
        menu = self._make_context_menu()
        menu.exec(global_pos)

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.pet.show()
            self.pet.raise_()
            self.start_voice_interaction()

    def toggle_history(self) -> None:
        if self.history_popup.isVisible():
            self.history_popup.hide()
        else:
            self.history_popup.set_entries(self.config.history)
            self.history_popup.show_near(self.pet.geometry())

    def _clear_history(self) -> None:
        self.config.history.clear()
        self.config_mgr.save()
        self.history_popup.set_entries([])

    def _set_roaming(self, enabled: bool) -> None:
        self.config.roaming_enabled = enabled
        self.config_mgr.save()
        self.pet.roamer.enabled = enabled
        if self.tray:
            self._rebuild_tray_menu()

    def _set_size(self, px: int) -> None:
        self.config.pet_size = px
        self.config_mgr.save()
        self.pet.apply_config(self.config)
        if self.tray:
            self._rebuild_tray_menu()

    def _set_character(self, char_id: str) -> None:
        self.config.character = char_id
        self.config_mgr.save()
        self._reload_runtime_config()
        self.pet.set_workflow_state(PetState.HAPPY, transient_seconds=1.6)

    def _set_theme(self, theme_id: str) -> None:
        self.config.color_theme = theme_id
        self.config_mgr.save()
        self._reload_runtime_config()

    def _set_sounds(self, enabled: bool) -> None:
        self.config.sounds_enabled = enabled
        self.config_mgr.save()
        if self.tray:
            self._rebuild_tray_menu()

    def _set_startup(self, enabled: bool) -> None:
        self.config.launch_at_startup = enabled
        set_startup_enabled(enabled)
        self.config_mgr.save()
        if self.tray:
            self._rebuild_tray_menu()

    def open_settings(self) -> None:
        if self._settings_dialog is not None and self._settings_dialog.isVisible():
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        dlg = SettingsDialog(self.config, self.tts)
        dlg.settings_saved.connect(self._on_settings_saved)
        self._settings_dialog = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_settings_saved(self) -> None:
        self.config_mgr.save()
        self._reload_runtime_config()
        self.pet.set_workflow_state(PetState.HAPPY, transient_seconds=1.4)

    def quit_app(self) -> None:
        log.info("Shutting down %s...", APP_DISPLAY_NAME)
        self._session_id += 1
        self._anchor_timer.stop()
        self.recorder.cancel()
        self.tts.shutdown()
        self.hotkey.cleanup()
        self.config_mgr.save()
        self.bubble.hide()
        self.history_popup.hide()
        self.pet.hide()
        if self.tray is not None:
            self.tray.hide()
        self.app.quit()


def main() -> int:
    setup_logging()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_DISPLAY_NAME)
    app.setQuitOnLastWindowClosed(False)  # Keep running cleanly as a windowless desktop pet

    controller = PetAppController(app)
    QTimer.singleShot(50, controller.start)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

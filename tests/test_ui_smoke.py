"""Offscreen PySide6 smoke tests & visual preview sheet generator for all mascots/states."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from config import AppConfig, COLOR_THEMES
from pet.animations import PetAnimator, PetState
from pet.character import render_pet
from pet.speech_bubble import SpeechBubble
from pet.window import PetWindow
from ui.context_menu import build_pet_context_menu
from ui.history_popup import HistoryPopup
from ui.settings import SettingsDialog
from ui.setup_wizard import SetupWizard
from voice.text_to_speech import TextToSpeechService


def _get_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
    return app


class UISmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = _get_app()

    def test_render_all_characters_and_states_to_preview(self):
        """Render 3 characters × 8 states onto a crisp PNG sprite sheet for visual inspection."""
        chars = [("mochi", "sakura"), ("pip", "sky"), ("nova", "peach")]
        states = [
            PetState.IDLE,
            PetState.LISTENING,
            PetState.THINKING,
            PetState.SPEAKING,
            PetState.HAPPY,
            PetState.ERROR,
            PetState.SLEEPING,
            PetState.WAVING,
        ]
        cell = 148
        label_h = 26
        img = QImage(len(states) * cell, len(chars) * (cell + label_h), QImage.Format.Format_ARGB32)
        img.fill(QColor("#F7F4F9"))

        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
        p.setFont(font)

        for r, (cid, tid) in enumerate(chars):
            theme = COLOR_THEMES[tid]
            for c, st in enumerate(states):
                anim = PetAnimator()
                anim.set_state(st)
                if st == PetState.LISTENING:
                    anim.set_audio_level(0.75)
                # Advance animation to representative pose
                steps = 28 if st != PetState.HAPPY else 18
                for _ in range(steps):
                    snap = anim.update(0.03)
                x = c * cell
                y = r * (cell + label_h)
                # Subtle card backdrop
                p.setPen(QColor("#E6DFE9"))
                p.setBrush(QColor("#FFFFFF"))
                p.drawRoundedRect(QRectF(x + 6, y + 6, cell - 12, cell - 12), 14, 14)

                render_pet(p, QRectF(x + 6, y + 6, cell - 12, cell - 12), cid, theme, snap)
                p.setPen(QColor("#4A3D52"))
                p.drawText(
                    QRect(x, y + cell - 2, cell, label_h),
                    Qt.AlignmentFlag.AlignCenter,
                    f"{cid.title()} · {st.value}",
                )
        p.end()

        out_path = Path(__file__).resolve().parent / "_mascot_preview.png"
        self.assertTrue(img.save(str(out_path)))
        self.assertTrue(out_path.exists())

    def test_pet_window_and_speech_bubble_modes(self):
        cfg = AppConfig()
        win = PetWindow(cfg)
        win.show()
        win.set_workflow_state(PetState.LISTENING)
        win.set_audio_level(0.6)
        win._on_tick()

        bubble = SpeechBubble(cfg.get_theme())
        rect = win.geometry()
        bubble.show_listening(rect)
        self.assertTrue(bubble.isVisible())
        bubble.show_thinking(rect, "250 multiplied by 35")
        bubble.show_result(rect, "250 * 35", "8,750", "250 multiplied by 35 is 8,750!", verified=True)
        bubble.show_error(rect, "No microphone found.")
        bubble.hide()

        hist = HistoryPopup(cfg.get_theme())
        hist.set_entries([
            {
                "timestamp": "2026-12-21 15:00",
                "query": "250 multiplied by 35",
                "expression": "250 * 35",
                "answer": "8,750",
                "spoken_response": "250 multiplied by 35 is 8,750!",
                "verified": True,
                "source": "gemini",
            }
        ])
        hist.show_near(rect)
        self.assertTrue(hist.isVisible())
        hist.hide()

        tts = TextToSpeechService()
        wiz = SetupWizard(cfg, tts)
        wiz._on_appearance_changed()
        wiz.grab().save(str(Path(__file__).resolve().parent / "_wizard_preview.png"))
        wiz.close()

        dlg = SettingsDialog(cfg, tts)
        dlg.grab().save(str(Path(__file__).resolve().parent / "_settings_preview.png"))
        dlg.close()

        bubble.show_result(rect, "250 multiplied by 35", "8,750", "250 multiplied by 35 is 8,750!", verified=True)
        bubble.grab().save(str(Path(__file__).resolve().parent / "_bubble_preview.png"))
        bubble.hide()

        menu = build_pet_context_menu(cfg, False, *([lambda *a: None] * 12))
        self.assertGreater(len(menu.actions()), 5)
        win.close()


if __name__ == "__main__":
    unittest.main()

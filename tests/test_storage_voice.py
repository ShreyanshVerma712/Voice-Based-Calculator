"""Tests for config persistence, redaction, hotkey parsing, and voice utilities."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from config import ConfigManager, HistoryEntry
from ui.hotkey import parse_hotkey
from voice.microphone import SilenceDetector
from voice.sound_fx import ensure_sound_assets
from voice.text_to_speech import sanitize_for_speech


class StorageAndVoiceTests(unittest.TestCase):
    def test_config_roundtrip_and_no_api_key_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            mgr = ConfigManager(cfg_path)
            mgr.config.character = "nova"
            mgr.config.pet_size = 175
            mgr.config.add_history(
                HistoryEntry(
                    timestamp="2026-12-21 14:00",
                    query="250 * 35",
                    expression="250 * 35",
                    answer="8,750",
                    spoken_response="8,750!",
                    verified=True,
                )
            )
            mgr.save()

            reloaded = ConfigManager(cfg_path).config
            self.assertEqual(reloaded.character, "nova")
            self.assertEqual(reloaded.pet_size, 175)
            self.assertEqual(len(reloaded.history), 1)
            self.assertNotIn("api_key", cfg_path.read_text(encoding="utf-8"))

    def test_hotkey_parser(self):
        self.assertIsNotNone(parse_hotkey("Ctrl+Alt+C"))
        self.assertIsNotNone(parse_hotkey("Ctrl+Shift+Space"))
        self.assertIsNone(parse_hotkey("JustAKey"))
        self.assertIsNone(parse_hotkey(""))

    def test_silence_detector(self):
        det = SilenceDetector(base_threshold=0.02, silence_duration=1.0, auto_calibrate=True, calibration_chunks=2)
        det.process(0.005, 0.0)
        det.process(0.005, 0.1)
        # Voice starts
        is_voice, stop = det.process(0.08, 0.2)
        self.assertTrue(is_voice)
        self.assertFalse(stop)
        # Short pause shouldn't stop yet
        is_voice, stop = det.process(0.004, 0.8)
        self.assertFalse(is_voice)
        self.assertFalse(stop)
        # Silence > 1.0s stops recording
        is_voice, stop = det.process(0.004, 1.3)
        self.assertFalse(is_voice)
        self.assertTrue(stop)

    def test_sound_assets_generation(self):
        sdir = ensure_sound_assets()
        self.assertTrue((sdir / "activate.wav").exists())
        self.assertTrue((sdir / "success.wav").exists())
        self.assertTrue((sdir / "error.wav").exists())

    def test_tts_sanitizer(self):
        cleaned = sanitize_for_speech("**250 × 35 = 8,750!**")
        self.assertNotIn("*", cleaned)
        self.assertIn("times", cleaned)
        self.assertIn("equals", cleaned)

    def test_rms(self):
        zeros = np.zeros(160, dtype=np.float32)
        self.assertEqual(SilenceDetector.compute_rms(zeros), 0.0)


if __name__ == "__main__":
    unittest.main()

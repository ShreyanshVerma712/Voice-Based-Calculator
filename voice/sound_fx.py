"""Procedural soft chime sound effects synthesized with NumPy (no external files needed)."""

from __future__ import annotations

import io
import threading
import wave
from pathlib import Path
from typing import Dict, Optional

import numpy as np

from config import get_assets_dir
from utils.logger import get_logger

log = get_logger("sound_fx")

SAMPLE_RATE = 44100


def _synth_tone(freq: float, duration: float, volume: float = 0.18, start_freq: Optional[float] = None) -> np.ndarray:
    n = int(SAMPLE_RATE * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    if start_freq is not None and start_freq != freq:
        freqs = np.linspace(start_freq, freq, n)
        phase = 2.0 * np.pi * np.cumsum(freqs) / SAMPLE_RATE
    else:
        phase = 2.0 * np.pi * freq * t
    # Soft sine + gentle 2nd harmonic for a warm marimba/bell feel
    wave_data = 0.82 * np.sin(phase) + 0.18 * np.sin(2.0 * phase)
    # Smooth attack and exponential decay envelope
    attack_len = max(1, int(SAMPLE_RATE * 0.012))
    env = np.exp(-t * (4.2 / max(duration, 0.05)))
    env[:attack_len] *= np.linspace(0.0, 1.0, attack_len)
    fade_out = max(1, int(SAMPLE_RATE * 0.02))
    env[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)
    return (wave_data * env * volume).astype(np.float32)


def _concat_with_gap(parts: list[np.ndarray], gap_s: float = 0.025) -> np.ndarray:
    gap = np.zeros(int(SAMPLE_RATE * gap_s), dtype=np.float32)
    out = []
    for i, p in enumerate(parts):
        out.append(p)
        if i < len(parts) - 1:
            out.append(gap)
    return np.concatenate(out)


def _to_wav_bytes(samples: np.ndarray) -> bytes:
    pcm = np.clip(samples, -1.0, 1.0)
    int16 = (pcm * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(int16.tobytes())
    return buf.getvalue()


def _build_sounds() -> Dict[str, np.ndarray]:
    return {
        # Cheerful ascending double-chime when pet starts listening
        "activate": _concat_with_gap([
            _synth_tone(587.33, 0.09, 0.16),  # D5
            _synth_tone(880.00, 0.15, 0.16),  # A5
        ], gap_s=0.015),
        # Subtle soft blip when speech stops / thinking begins
        "thinking": _synth_tone(659.25, 0.08, 0.10, start_freq=523.25),
        # Happy sparkle arpeggio on calculation success
        "success": _concat_with_gap([
            _synth_tone(523.25, 0.09, 0.14),  # C5
            _synth_tone(659.25, 0.09, 0.14),  # E5
            _synth_tone(783.99, 0.18, 0.16),  # G5
        ], gap_s=0.012),
        # Gentle downward boop on error
        "error": _concat_with_gap([
            _synth_tone(392.00, 0.11, 0.14, start_freq=420.0),
            _synth_tone(293.66, 0.18, 0.14, start_freq=330.0),
        ], gap_s=0.02),
        # Tiny click-tick for cancel
        "cancel": _synth_tone(420.0, 0.06, 0.10, start_freq=520.0),
        # Tiny hello chirp when waving / launching
        "hello": _concat_with_gap([
            _synth_tone(783.99, 0.07, 0.12),
            _synth_tone(1046.5, 0.11, 0.12),
        ], gap_s=0.018),
    }


_CACHE: Optional[Dict[str, np.ndarray]] = None
_CACHE_LOCK = threading.Lock()


def _get_cache() -> Dict[str, np.ndarray]:
    global _CACHE
    with _CACHE_LOCK:
        if _CACHE is None:
            _CACHE = _build_sounds()
        return _CACHE


def ensure_sound_assets() -> Path:
    """Export synthesized cute .wav cues to assets/sounds/ so they exist on disk."""
    sounds_dir = get_assets_dir() / "sounds"
    sounds_dir.mkdir(parents=True, exist_ok=True)
    for name, data in _get_cache().items():
        path = sounds_dir / f"{name}.wav"
        if not path.exists():
            try:
                path.write_bytes(_to_wav_bytes(data))
            except Exception as exc:
                log.debug("Could not write sound asset %s: %s", name, exc)
    return sounds_dir


def play_sound(name: str, enabled: bool = True) -> None:
    """Play a synthesized sound cue asynchronously without blocking the UI."""
    if not enabled:
        return
    samples = _get_cache().get(name)
    if samples is None:
        return

    def _play() -> None:
        try:
            import sounddevice as sd  # type: ignore

            sd.play(samples, SAMPLE_RATE, blocking=False)
        except Exception:
            # Fallback to Windows winsound with wav bytes in memory
            try:
                import winsound

                winsound.PlaySound(_to_wav_bytes(samples), winsound.SND_MEMORY | winsound.SND_ASYNC)
            except Exception as exc:
                log.debug("Sound playback skipped (%s): %s", name, exc)

    threading.Thread(target=_play, daemon=True, name=f"sfx-{name}").start()

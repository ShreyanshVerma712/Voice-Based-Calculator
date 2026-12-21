"""On-demand microphone recording with adaptive silence detection and cancel support."""

from __future__ import annotations

import io
import threading
import time
import wave
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

from utils.logger import get_logger

log = get_logger("microphone")

DEFAULT_SAMPLE_RATE = 16000
BLOCK_DURATION_S = 0.08  # 80ms chunks for snappy level meter & silence detection


@dataclass
class RecordingResult:
    ok: bool
    cancelled: bool = False
    timed_out: bool = False
    no_speech: bool = False
    audio: Optional[np.ndarray] = None  # float32 mono [-1, 1]
    sample_rate: int = DEFAULT_SAMPLE_RATE
    duration_seconds: float = 0.0
    error_message: str = ""

    def to_wav_bytes(self) -> bytes:
        if self.audio is None or self.audio.size == 0:
            return b""
        pcm = np.clip(self.audio, -1.0, 1.0)
        int16 = (pcm * 32767.0).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(int16.tobytes())
        return buf.getvalue()


class SilenceDetector:
    """Adaptive RMS voice-activity / silence detector with noise floor calibration."""

    def __init__(
        self,
        base_threshold: float = 0.015,
        silence_duration: float = 1.6,
        auto_calibrate: bool = True,
        calibration_chunks: int = 4,
    ) -> None:
        self.base_threshold = max(0.002, float(base_threshold))
        self.threshold = self.base_threshold
        self.silence_duration = max(0.6, float(silence_duration))
        self.auto_calibrate = auto_calibrate
        self.calibration_chunks = max(0, calibration_chunks)

        self._noise_samples: list[float] = []
        self.speech_detected = False
        self.last_speech_time: float = 0.0

    @staticmethod
    def compute_rms(chunk: np.ndarray) -> float:
        if chunk.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(np.square(chunk.astype(np.float64)))))

    def process(self, rms: float, now: float) -> tuple[bool, bool]:
        # Calibrate ambient room noise on the very first few chunks
        if self.auto_calibrate and len(self._noise_samples) < self.calibration_chunks:
            self._noise_samples.append(rms)
            if len(self._noise_samples) == self.calibration_chunks:
                noise_floor = float(np.median(self._noise_samples))
                # Set dynamic threshold safely above background hum
                self.threshold = max(self.base_threshold, noise_floor * 2.8 + 0.004)
            return False, False

        is_voice = rms >= self.threshold
        if is_voice:
            self.speech_detected = True
            self.last_speech_time = now
            return True, False

        if self.speech_detected and (now - self.last_speech_time) >= self.silence_duration:
            return False, True

        return False, False


class MicrophoneRecorder:
    """Starts recording strictly on demand and stops on silence, timeout, or cancel."""

    def __init__(self, sample_rate: int = DEFAULT_SAMPLE_RATE) -> None:
        self.sample_rate = sample_rate
        self._cancel_event = threading.Event()
        self._recording = False
        self._lock = threading.Lock()

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._recording

    def cancel(self) -> None:
        self._cancel_event.set()

    def record_utterance(
        self,
        timeout_seconds: float = 12.0,
        silence_duration: float = 1.6,
        silence_threshold: float = 0.015,
        auto_calibrate: bool = True,
        on_level: Optional[Callable[[float], None]] = None,
    ) -> RecordingResult:
        """Blocking capture of a single spoken calculation command. Run on a worker thread."""
        try:
            import sounddevice as sd  # type: ignore
        except ImportError:
            return RecordingResult(
                ok=False,
                error_message="Microphone library 'sounddevice' is not installed.",
            )

        self._cancel_event.clear()
        with self._lock:
            self._recording = True

        blocksize = max(256, int(self.sample_rate * BLOCK_DURATION_S))
        detector = SilenceDetector(
            base_threshold=silence_threshold,
            silence_duration=silence_duration,
            auto_calibrate=auto_calibrate,
        )

        chunks: list[np.ndarray] = []
        start_time = time.monotonic()
        timed_out = False
        cancelled = False

        try:
            with sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                blocksize=blocksize,
            ) as stream:
                log.info("Microphone listening started (timeout=%.1fs).", timeout_seconds)
                while True:
                    if self._cancel_event.is_set():
                        cancelled = True
                        break

                    elapsed = time.monotonic() - start_time
                    if elapsed >= timeout_seconds:
                        timed_out = True
                        break

                    data, overflowed = stream.read(blocksize)
                    if overflowed:
                        log.debug("Audio input buffer overflowed.")
                    mono = np.squeeze(data).copy()
                    if mono.ndim == 0:
                        mono = np.array([float(mono)], dtype=np.float32)

                    chunks.append(mono)
                    rms = detector.compute_rms(mono)

                    # Emit normalized level [0..1] for cute animated sound-wave indicator
                    if on_level is not None:
                        norm = min(1.0, rms / max(detector.threshold * 3.0, 0.06))
                        try:
                            on_level(norm)
                        except Exception:
                            pass

                    _, should_stop = detector.process(rms, time.monotonic())
                    if should_stop:
                        log.info("Silence detected; stopping recording.")
                        break

        except Exception as exc:
            log.error("Microphone capture failed: %s", exc)
            msg = str(exc)
            if "device" in msg.lower() or "portaudio" in msg.lower():
                friendly = "No working microphone found. Check Windows mic settings!"
            else:
                friendly = f"Microphone error: {msg[:100]}"
            return RecordingResult(ok=False, error_message=friendly)
        finally:
            with self._lock:
                self._recording = False
            if on_level is not None:
                try:
                    on_level(0.0)
                except Exception:
                    pass

        if cancelled:
            return RecordingResult(ok=False, cancelled=True, error_message="Cancelled.")

        if not chunks:
            return RecordingResult(ok=False, no_speech=True, timed_out=timed_out, error_message="No audio captured.")

        audio = np.concatenate(chunks).astype(np.float32)
        duration = float(audio.size) / float(self.sample_rate)

        if not detector.speech_detected:
            return RecordingResult(
                ok=False,
                no_speech=True,
                timed_out=timed_out,
                audio=audio,
                sample_rate=self.sample_rate,
                duration_seconds=duration,
                error_message="I didn't hear anything. Click me to try again!",
            )

        # Light peak normalization (without over-amplifying pure noise)
        peak = float(np.max(np.abs(audio)))
        if peak > 0.02:
            audio = np.clip(audio * min(2.5, 0.9 / peak), -1.0, 1.0)

        return RecordingResult(
            ok=True,
            timed_out=timed_out,
            audio=audio,
            sample_rate=self.sample_rate,
            duration_seconds=duration,
        )

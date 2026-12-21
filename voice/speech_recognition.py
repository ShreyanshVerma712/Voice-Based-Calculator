"""Speech-to-Text engine supporting local Faster-Whisper, Gemini Audio, and Google Web Speech."""

from __future__ import annotations

import io
import threading
import wave
from dataclasses import dataclass
from typing import Optional

import numpy as np

from utils.logger import get_logger

log = get_logger("stt")


@dataclass
class TranscriptionResult:
    ok: bool
    text: str = ""
    engine_used: str = ""
    error_message: str = ""


def _numpy_to_wav_bytes(audio: np.ndarray, sample_rate: int = 16000) -> bytes:
    pcm = np.clip(audio, -1.0, 1.0)
    int16 = (pcm * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(int16.tobytes())
    return buf.getvalue()


def is_faster_whisper_available() -> bool:
    try:
        import faster_whisper  # type: ignore  # noqa: F401
        return True
    except Exception:
        return False


def is_speech_recognition_available() -> bool:
    try:
        import speech_recognition  # type: ignore  # noqa: F401
        return True
    except Exception:
        return False


class SpeechToTextEngine:
    """Lazy-loading STT coordinator with graceful fallback for English & Hinglish."""

    def __init__(self) -> None:
        self._whisper_model = None
        self._whisper_model_name: Optional[str] = None
        self._lock = threading.Lock()

    def unload(self) -> None:
        """Free Whisper model memory if user switches engines or quits."""
        with self._lock:
            self._whisper_model = None
            self._whisper_model_name = None

    def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        engine: str = "faster-whisper",
        whisper_model: str = "base",
        language: str = "auto",
        gemini_client=None,
    ) -> TranscriptionResult:
        if audio is None or audio.size < int(sample_rate * 0.25):
            return TranscriptionResult(
                ok=False,
                error_message="Audio was too short. Try speaking a bit longer!",
            )

        # Ordered attempt strategy starting with user's chosen engine
        engines = [engine]
        for fallback in ("faster-whisper", "google-web", "gemini-audio"):
            if fallback not in engines:
                engines.append(fallback)

        last_err = "Speech recognition failed."
        for eng in engines:
            if eng == "faster-whisper":
                if not is_faster_whisper_available():
                    last_err = "Faster-Whisper is not installed."
                    continue
                res = self._transcribe_whisper(audio, whisper_model, language)
                if res.ok:
                    return res
                last_err = res.error_message
            elif eng == "google-web":
                if not is_speech_recognition_available():
                    last_err = "SpeechRecognition package is not installed."
                    continue
                res = self._transcribe_google_web(audio, sample_rate, language)
                if res.ok:
                    return res
                last_err = res.error_message
            elif eng == "gemini-audio":
                if gemini_client is None or not gemini_client.has_key():
                    continue
                res = self._transcribe_gemini_audio(audio, sample_rate, gemini_client)
                if res.ok:
                    return res
                last_err = res.error_message

        return TranscriptionResult(ok=False, error_message=last_err)

    def _get_whisper_model(self, model_name: str):
        with self._lock:
            if self._whisper_model is not None and self._whisper_model_name == model_name:
                return self._whisper_model
            from faster_whisper import WhisperModel  # type: ignore

            log.info("Loading Faster-Whisper model '%s' (CPU int8)...", model_name)
            self._whisper_model = WhisperModel(model_name, device="cpu", compute_type="int8")
            self._whisper_model_name = model_name
            return self._whisper_model

    def _transcribe_whisper(
        self, audio: np.ndarray, model_name: str, language: str
    ) -> TranscriptionResult:
        try:
            model = self._get_whisper_model(model_name)
            lang_arg = None if language == "auto" else language
            # Bias Whisper slightly toward English/Hinglish math terms
            initial_prompt = (
                "Calculate, plus, minus, multiplied by, divided by, percent of, "
                "square root of, raised to the power, guna, bhag, jod, ghata, pratishat, kitna hota hai."
            )
            segments, _ = model.transcribe(
                audio.astype(np.float32),
                language=lang_arg,
                beam_size=2,
                vad_filter=True,
                initial_prompt=initial_prompt,
            )
            text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
            if not text:
                return TranscriptionResult(
                    ok=False,
                    engine_used="faster-whisper",
                    error_message="Couldn't understand the speech. Please retry!",
                )
            log.info("Whisper transcribed: %s", text)
            return TranscriptionResult(ok=True, text=text, engine_used="faster-whisper")
        except Exception as exc:
            log.warning("Faster-Whisper error: %s", exc)
            return TranscriptionResult(
                ok=False,
                engine_used="faster-whisper",
                error_message=f"Whisper error: {str(exc)[:100]}",
            )

    def _transcribe_google_web(
        self, audio: np.ndarray, sample_rate: int, language: str
    ) -> TranscriptionResult:
        try:
            import speech_recognition as sr  # type: ignore

            wav_bytes = _numpy_to_wav_bytes(audio, sample_rate)
            recognizer = sr.Recognizer()
            with sr.AudioFile(io.BytesIO(wav_bytes)) as source:
                audio_data = recognizer.record(source)
            # en-IN handles both Indian English and Hinglish phrasing remarkably well!
            lang_code = "en-IN" if language in ("auto", "hi") else "en-US"
            text = recognizer.recognize_google(audio_data, language=lang_code).strip()
            if not text:
                return TranscriptionResult(
                    ok=False,
                    engine_used="google-web",
                    error_message="Couldn't recognize any words.",
                )
            log.info("Google Web Speech transcribed (%s): %s", lang_code, text)
            return TranscriptionResult(ok=True, text=text, engine_used="google-web")
        except Exception as exc:
            msg = str(exc)
            if exc.__class__.__name__ == "UnknownValueError":
                return TranscriptionResult(
                    ok=False,
                    engine_used="google-web",
                    error_message="Didn't catch the math question clearly. Tap Retry!",
                )
            log.warning("Google Web Speech error: %s", msg)
            return TranscriptionResult(
                ok=False,
                engine_used="google-web",
                error_message="Speech service unavailable right now.",
            )

    def _transcribe_gemini_audio(
        self, audio: np.ndarray, sample_rate: int, gemini_client
    ) -> TranscriptionResult:
        wav_bytes = _numpy_to_wav_bytes(audio, sample_rate)
        ok, text_or_err = gemini_client.transcribe_audio_wav(wav_bytes)
        if ok:
            log.info("Gemini Audio transcribed: %s", text_or_err)
            return TranscriptionResult(ok=True, text=text_or_err, engine_used="gemini-audio")
        return TranscriptionResult(
            ok=False,
            engine_used="gemini-audio",
            error_message=text_or_err,
        )

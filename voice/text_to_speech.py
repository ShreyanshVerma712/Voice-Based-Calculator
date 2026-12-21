"""Offline Text-to-Speech worker thread powered by pyttsx3 (Windows SAPI5)."""

from __future__ import annotations

import queue
import re
import sys
import threading
from dataclasses import dataclass
from typing import Callable, List, Optional

from utils.logger import get_logger

log = get_logger("tts")


@dataclass
class VoiceInfo:
    id: str
    name: str
    languages: str = ""


def sanitize_for_speech(text: str) -> str:
    """Make mathematical responses sound natural and pleasant when spoken aloud."""
    s = (text or "").strip()
    if not s:
        return ""
    # Strip markdown formatting
    s = re.sub(r"[*_`#]", "", s)
    # Replace symbols with spoken words
    replacements = (
        ("×", " times "),
        ("÷", " divided by "),
        ("−", " minus "),
        ("√", " square root of "),
        ("π", " pi "),
        ("≈", " approximately "),
        ("=", " equals "),
        ("!", "! "),
    )
    for old, new in replacements:
        s = s.replace(old, new)
    # Collapse whitespace
    s = re.sub(r"\s+", " ", s).strip()
    return s


def list_system_voices() -> List[VoiceInfo]:
    """Enumerate installed offline SAPI5 / system TTS voices."""
    voices: List[VoiceInfo] = []
    coinit = False
    try:
        if sys.platform == "win32":
            try:
                import pythoncom  # type: ignore

                pythoncom.CoInitialize()
                coinit = True
            except Exception:
                pass
        import pyttsx3  # type: ignore

        engine = pyttsx3.init()
        for v in engine.getProperty("voices") or []:
            langs = ""
            try:
                raw_langs = getattr(v, "languages", []) or []
                langs = ", ".join(
                    l.decode("utf-8", "ignore") if isinstance(l, bytes) else str(l)
                    for l in raw_langs
                )
            except Exception:
                pass
            voices.append(VoiceInfo(id=str(v.id), name=str(v.name), languages=langs))
        try:
            engine.stop()
        except Exception:
            pass
    except Exception as exc:
        log.warning("Could not enumerate TTS voices: %s", exc)
    finally:
        if coinit:
            try:
                import pythoncom  # type: ignore

                pythoncom.CoUninitialize()
            except Exception:
                pass
    return voices


class TextToSpeechService:
    """Thread-safe non-blocking offline TTS service with callbacks for speaking animations."""

    def __init__(self) -> None:
        self._queue: "queue.Queue[Optional[tuple[str, str, int, Optional[Callable[[], None]], Optional[Callable[[], None]]]]]" = queue.Queue()
        self._stop_flag = threading.Event()
        self._shutdown = threading.Event()
        self._speaking = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    @property
    def is_speaking(self) -> bool:
        return self._speaking

    def start(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._shutdown.clear()
                self._thread = threading.Thread(target=self._worker, daemon=True, name="tts-worker")
                self._thread.start()

    def speak(
        self,
        text: str,
        voice_id: str = "",
        rate: int = 175,
        on_start: Optional[Callable[[], None]] = None,
        on_done: Optional[Callable[[], None]] = None,
    ) -> None:
        clean = sanitize_for_speech(text)
        if not clean:
            if on_done:
                on_done()
            return
        self.start()
        # Clear stale queued utterances so the pet always speaks the latest answer
        self.clear_queue()
        self._stop_flag.clear()
        self._queue.put((clean, voice_id, max(100, min(300, int(rate))), on_start, on_done))

    def clear_queue(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def stop(self) -> None:
        self._stop_flag.set()
        self.clear_queue()

    def shutdown(self) -> None:
        self._stop_flag.set()
        self._shutdown.set()
        self.clear_queue()
        self._queue.put(None)

    def _worker(self) -> None:
        coinit = False
        if sys.platform == "win32":
            try:
                import pythoncom  # type: ignore

                pythoncom.CoInitialize()
                coinit = True
            except Exception:
                pass

        try:
            while not self._shutdown.is_set():
                try:
                    item = self._queue.get(timeout=0.5)
                except queue.Empty:
                    continue
                if item is None:
                    break

                text, voice_id, rate, on_start, on_done = item
                if self._stop_flag.is_set():
                    if on_done:
                        on_done()
                    continue

                self._speaking = True
                if on_start:
                    try:
                        on_start()
                    except Exception:
                        pass

                try:
                    self._speak_once(text, voice_id, rate)
                except Exception as exc:
                    log.warning("TTS playback error: %s", exc)
                finally:
                    self._speaking = False
                    if on_done:
                        try:
                            on_done()
                        except Exception:
                            pass
        finally:
            if coinit:
                try:
                    import pythoncom  # type: ignore

                    pythoncom.CoUninitialize()
                except Exception:
                    pass

    def _speak_once(self, text: str, voice_id: str, rate: int) -> None:
        import pyttsx3  # type: ignore

        # Re-initializing per utterance avoids pyttsx3's notorious Windows SAPI5 loop hang
        engine = pyttsx3.init()
        try:
            engine.setProperty("rate", rate)
            engine.setProperty("volume", 1.0)
            if voice_id:
                try:
                    engine.setProperty("voice", voice_id)
                except Exception:
                    pass
            engine.say(text)
            engine.runAndWait()
        finally:
            try:
                engine.stop()
            except Exception:
                pass

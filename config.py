"""Application configuration, defaults, and persistent JSON settings."""

from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

APP_NAME = "VoiceCalcPet"
APP_DISPLAY_NAME = "Pebble Calc Pet"
APP_VERSION = "1.0.0"

# Available character IDs and display metadata
CHARACTERS: Dict[str, Dict[str, str]] = {
    "mochi": {
        "name": "Mochi",
        "species": "Cloud Cat",
        "tagline": "Purrs softly when math checks out",
    },
    "pip": {
        "name": "Pip",
        "species": "Sky Bot",
        "tagline": "Glowing mini-bot with bouncy antenna",
    },
    "nova": {
        "name": "Nova",
        "species": "Star Fox",
        "tagline": "Clever fox with twitchy fluffy ears",
    },
}

# Soft pastel + modern color themes
COLOR_THEMES: Dict[str, Dict[str, str]] = {
    "sakura": {
        "name": "Sakura Pink",
        "primary": "#FFE4EC",
        "secondary": "#FFB8CE",
        "accent": "#FF6B9E",
        "cheek": "#FF95B5",
        "outline": "#5C3D4A",
        "eye": "#2E1E26",
        "bubble_bg": "#FFF9FB",
        "bubble_border": "#F5BFD1",
        "text": "#35222B",
    },
    "sky": {
        "name": "Sky Blue",
        "primary": "#E3F4FF",
        "secondary": "#B4DFFF",
        "accent": "#4DA3FF",
        "cheek": "#FF9EB5",
        "outline": "#32495E",
        "eye": "#1E2D3D",
        "bubble_bg": "#F7FCFF",
        "bubble_border": "#B8DCF8",
        "text": "#1D3145",
    },
    "mint": {
        "name": "Mint Matcha",
        "primary": "#E2F8EE",
        "secondary": "#AEE8CE",
        "accent": "#34B883",
        "cheek": "#FFA4B2",
        "outline": "#2F4E42",
        "eye": "#1C3028",
        "bubble_bg": "#F6FDF9",
        "bubble_border": "#B2E6CF",
        "text": "#1E3A2F",
    },
    "lavender": {
        "name": "Lavender Dream",
        "primary": "#EFE9FF",
        "secondary": "#CFC0FF",
        "accent": "#8A63FF",
        "cheek": "#FF9BC2",
        "outline": "#41365F",
        "eye": "#251E3A",
        "bubble_bg": "#FAF8FF",
        "bubble_border": "#D4C6FF",
        "text": "#2A2144",
    },
    "peach": {
        "name": "Peach Cream",
        "primary": "#FFF0E2",
        "secondary": "#FFCFA8",
        "accent": "#FF8B47",
        "cheek": "#FF9E94",
        "outline": "#5B3E2E",
        "eye": "#332018",
        "bubble_bg": "#FFFAF5",
        "bubble_border": "#F6D1B4",
        "text": "#3D271C",
    },
    "midnight": {
        "name": "Midnight Berry",
        "primary": "#36334F",
        "secondary": "#4E4973",
        "accent": "#8C7BFF",
        "cheek": "#FF7EA8",
        "outline": "#1C1A2B",
        "eye": "#F5F2FF",
        "bubble_bg": "#252338",
        "bubble_border": "#5D568B",
        "text": "#F2EFFF",
    },
}

DEFAULT_GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-2.5-pro",
]

MAX_HISTORY_ITEMS = 50


def get_app_data_dir() -> Path:
    """Return per-user writable data directory, falling back to temp if restricted."""
    candidates = []
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if base:
        candidates.append(Path(base) / APP_NAME)
    candidates.append(Path.home() / f".{APP_NAME.lower()}")
    candidates.append(Path(__file__).resolve().parent / ".data")

    for data_dir in candidates:
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            return data_dir
        except OSError:
            continue
    return Path(__file__).resolve().parent


def get_config_path() -> Path:
    return get_app_data_dir() / "config.json"


def get_assets_dir() -> Path:
    return Path(__file__).resolve().parent / "assets"


@dataclass
class HistoryEntry:
    timestamp: str
    query: str
    expression: str
    answer: str
    spoken_response: str
    verified: bool = False
    source: str = "gemini"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "HistoryEntry":
        return cls(
            timestamp=str(data.get("timestamp", "")),
            query=str(data.get("query", "")),
            expression=str(data.get("expression", "")),
            answer=str(data.get("answer", "")),
            spoken_response=str(data.get("spoken_response", "")),
            verified=bool(data.get("verified", False)),
            source=str(data.get("source", "gemini")),
        )


@dataclass
class AppConfig:
    setup_complete: bool = False
    gemini_model: str = "gemini-2.5-flash"

    # Appearance
    character: str = "mochi"
    color_theme: str = "sakura"
    pet_size: int = 140  # px (logical), range 96..220

    # Behavior & motion
    roaming_enabled: bool = True
    roam_speed: float = 1.0
    follow_cursor: bool = True
    sleep_after_seconds: int = 90
    activation_mode: str = "single"  # "single" or "double"
    hotkey: str = "Ctrl+Alt+C"
    launch_at_startup: bool = False

    # Sound & Voice
    sounds_enabled: bool = True
    tts_enabled: bool = True
    tts_voice: str = ""  # Empty = system default
    tts_rate: int = 175  # Words per minute

    # Speech-to-Text
    stt_engine: str = "faster-whisper"  # "faster-whisper", "gemini-audio", "google-web"
    whisper_model: str = "base"  # "tiny", "base", "small"
    stt_language: str = "auto"  # "auto", "en", "hi"
    listen_timeout_seconds: float = 12.0
    silence_duration_seconds: float = 1.6
    silence_threshold: float = 0.015
    auto_noise_calibration: bool = True

    # Speech bubble
    bubble_duration_seconds: float = 7.5

    # Position memory
    last_x: Optional[int] = None
    last_y: Optional[int] = None

    # Recent calculations
    history: List[Dict[str, Any]] = field(default_factory=list)

    def sanitize(self) -> None:
        if self.character not in CHARACTERS:
            self.character = "mochi"
        if self.color_theme not in COLOR_THEMES:
            self.color_theme = "sakura"
        self.pet_size = max(96, min(220, int(self.pet_size)))
        self.roam_speed = max(0.3, min(2.5, float(self.roam_speed)))
        self.sleep_after_seconds = max(20, min(600, int(self.sleep_after_seconds)))
        self.tts_rate = max(100, min(300, int(self.tts_rate)))
        if self.stt_engine not in ("faster-whisper", "gemini-audio", "google-web"):
            self.stt_engine = "faster-whisper"
        if self.whisper_model not in ("tiny", "base", "small"):
            self.whisper_model = "base"
        if self.stt_language not in ("auto", "en", "hi"):
            self.stt_language = "auto"
        self.listen_timeout_seconds = max(4.0, min(30.0, float(self.listen_timeout_seconds)))
        self.silence_duration_seconds = max(0.7, min(5.0, float(self.silence_duration_seconds)))
        self.silence_threshold = max(0.002, min(0.2, float(self.silence_threshold)))
        self.bubble_duration_seconds = max(3.0, min(20.0, float(self.bubble_duration_seconds)))
        if self.activation_mode not in ("single", "double"):
            self.activation_mode = "single"
        if len(self.history) > MAX_HISTORY_ITEMS:
            self.history = self.history[-MAX_HISTORY_ITEMS:]

    def get_theme(self) -> Dict[str, str]:
        return COLOR_THEMES.get(self.color_theme, COLOR_THEMES["sakura"])

    def add_history(self, entry: HistoryEntry) -> None:
        self.history.append(entry.to_dict())
        if len(self.history) > MAX_HISTORY_ITEMS:
            self.history = self.history[-MAX_HISTORY_ITEMS:]


class ConfigManager:
    """Thread-safe configuration persistence with atomic file replacement."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or get_config_path()
        self._lock = threading.RLock()
        self.config = self._load()

    def _load(self) -> AppConfig:
        if not self.path.exists():
            return AppConfig()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return AppConfig()
            valid_fields = {f.name for f in AppConfig.__dataclass_fields__.values()}  # type: ignore[attr-defined]
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            # Never allow accidental api key persistence in config.json
            filtered.pop("api_key", None)
            filtered.pop("gemini_api_key", None)
            cfg = AppConfig(**filtered)
            cfg.sanitize()
            return cfg
        except Exception:
            return AppConfig()

    def save(self) -> None:
        with self._lock:
            self.config.sanitize()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            data = asdict(self.config)
            tmp_path = self.path.with_suffix(".tmp")
            tmp_path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            os.replace(tmp_path, self.path)

    def update(self, **kwargs: Any) -> None:
        with self._lock:
            for key, value in kwargs.items():
                if hasattr(self.config, key):
                    setattr(self.config, key, value)
            self.save()

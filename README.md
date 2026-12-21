# Pebble Calc Pet — Cute AI-Powered Voice Calculator Desktop Pet

A lightweight, windowless Windows desktop companion powered by **PySide6**, **Google Gemini API (`google-genai`)**, **Decimal/SymPy verification**, and offline voice input/output.

Instead of opening a traditional calculator window, a cute animated mascot floats over your desktop with a transparent background. Click it (or press `Ctrl+Alt+C`), ask any math question in **English or Hinglish**, and it thinks, verifies the arithmetic safely, shows the answer in a floating speech bubble, and speaks the result aloud!

## Characters & Features

- **3 Custom Vector Mascots:** **Mochi** (Cloud Cat), **Pip** (Sky Bot), **Nova** (Star Fox)
- **6 Color Themes:** Sakura Pink, Sky Blue, Mint Matcha, Lavender Dream, Peach Cream, Midnight Berry
- **9 Smooth Animation States:** `IDLE`, `HOVER`, `LISTENING`, `THINKING`, `SPEAKING`, `HAPPY`, `ERROR`, `SLEEPING`, `WAVING`
- **Windowless Experience:** Frameless, translucent, always-on-top, non-focus-stealing, draggable, multi-monitor aware, desktop roaming, position memory
- **Voice Input:** On-demand `sounddevice` recording (zero background listening!), adaptive room-noise calibration, automatic silence detection, listening timeout, Cancel & Retry controls
- **English + Hinglish Math:** Examples:
  - *"What is 250 multiplied by 35?"*
  - *"Calculate 25 percent of 800."*
  - *"What is the square root of 144?"*
  - *"250 guna 35 kitna hota hai?"*
  - *"800 ka 25 percent nikaalo."*
- **Safe Verification:** Uses Python AST + `Decimal` + whitelisted `SymPy` (never `eval()` or `exec()`) to independently verify Gemini's numerical results and handle simple queries offline
- **Secure API Key Storage:** Stored via **Windows Credential Manager (`keyring`)**, with automatic **Windows DPAPI** encryption fallback — never hardcoded or saved in plaintext
- **Right-Click Context Menu:** Voice prompt, floating Calculation History (copy & replay), Roaming toggle, Pet Size, Character, Color Theme, Sounds, Settings, Launch at Windows Startup, Nap/Wake, Reset Position, Exit
- **Zero-CPU Global Shortcut:** Native Windows `RegisterHotKey` (default `Ctrl+Alt+C`, configurable)
- **System Tray Icon:** Quick access even if you drag the pet across monitors

## Project Structure

```text
voice_calc_pet/
    main.py                  # App entry point & async workflow orchestrator
    config.py                # Persistent settings & theme definitions
    requirements.txt
    build_exe.py             # Optional PyInstaller Windows .exe builder
    pet/
        character.py         # Antialiased vector mascot renderer
        animations.py        # Smooth state machine & easing
        movement.py          # Multi-monitor-aware desktop roaming
        speech_bubble.py     # Floating bubble + live sound-wave meter
        window.py            # Translucent always-on-top pet window
    voice/
        microphone.py        # On-demand sounddevice capture & silence detector
        speech_recognition.py# Faster-Whisper (offline) / Google Web / Gemini Audio
        text_to_speech.py    # Offline pyttsx3 worker thread
        sound_fx.py          # Soft synthesized chime cues
    ai/
        prompts.py           # Specialized English/Hinglish calculator prompt
        calculator.py        # Safe AST/Decimal/SymPy validator & offline parser
        gemini_client.py     # Official google-genai SDK integration
    ui/
        setup_wizard.py      # First-launch setup with live pet preview
        settings.py          # Tabbed settings dialog
        context_menu.py      # Styled right-click menu
        history_popup.py     # Floating calculation history popup
        hotkey.py            # Native Windows global hotkey listener
    utils/
        secure_storage.py    # Windows Credential Manager + DPAPI fallback
        startup.py           # Windows startup registry helper
        logger.py            # Rotating log with automatic API key redaction
    assets/
        characters/
        sounds/              # Auto-generated soft .wav cues
        animations/
    tests/                   # Automated unit & UI smoke tests
```

## Installation

1. **Create and activate a virtual environment** (Python 3.10+ recommended):

```powershell
cd "c:\AI\AI Assistant\voice_calc_pet"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

2. **Install dependencies:**

```powershell
pip install -r requirements.txt
```

> **Note:** `faster-whisper` is optional for fully offline speech-to-text. If you prefer a smaller install without downloading Whisper model weights, you can skip `faster-whisper` and select **Google Web Speech** or **Gemini Audio** in Settings → Voice & Mic.

## Gemini API Setup

1. Open Google AI Studio at https://aistudio.google.com/
2. Sign in and click **Create API key**.
3. Copy your key (starts with `AIza...`).
4. Launch the app — the first-launch wizard will ask for your key, test it with a quick `2 + 2` request, and save it securely in **Windows Credential Manager** (never in `config.json` or source code).

You can update or remove your key anytime via **Right-click pet → Voice, API Key & Settings → Gemini AI**.

## Run the Application

```powershell
.\.venv\Scripts\python.exe main.py
```

Or run without a console window:

```powershell
.\.venv\Scripts\pythonw.exe main.py
```

## Troubleshooting

- **No microphone detected / recording fails:** Check *Windows Settings → Privacy & security → Microphone* and ensure desktop apps are allowed to access your default mic.
- **Faster-Whisper feels slow the first time:** On the very first voice request, Faster-Whisper downloads the `base` model (~140 MB). You can switch to `tiny` for faster startup, or pick **Gemini Audio** / **Google Web Speech** in Settings.
- **No sound / TTS doesn't speak:** Verify **Enable Sounds** and **Speak answers aloud** are checked in Settings, and confirm at least one Windows SAPI5 voice is installed.
- **Global shortcut `Ctrl+Alt+C` doesn't trigger:** Another application may already hold that hotkey. Change it in Settings → Pet → Global Shortcut (e.g., `Ctrl+Shift+Space`).
- **API key errors / rate limits:** Open Settings → Gemini AI and click **Test**. If you hit rate limits (HTTP 429) or go offline, the pet automatically falls back to the safe local `Decimal`/`SymPy` calculator for supported arithmetic queries!
- **Logs:** Check `%LOCALAPPDATA%\VoiceCalcPet\logs\voice_calc_pet.log` (API keys are automatically redacted).

## Build Standalone Windows Executable (Optional)

```powershell
.\.venv\Scripts\python.exe build_exe.py
```

The standalone bundle will be created in `dist\PebbleCalcPet\PebbleCalcPet.exe`.

## Run Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

"""Official Google GenAI SDK client for natural-language math calculation & validation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional, Tuple

from ai.calculator import (
    format_decimal,
    try_local_nl_calculate,
    validate_gemini_calculation,
)
from ai.prompts import AUDIO_TRANSCRIBE_PROMPT, FULL_CALCULATOR_SYSTEM_PROMPT
from utils.logger import get_logger

log = get_logger("gemini_client")


@dataclass
class CalculationResponse:
    ok: bool
    is_math: bool
    query: str
    expression: str
    answer: str
    display_answer: str
    spoken_response: str
    explanation: str
    verified: bool = False
    source: str = "gemini"  # "gemini", "local", or "error"
    error_code: str = ""  # "", "no_key", "auth", "rate_limit", "network", "timeout", "api"
    error_message: str = ""


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    # Grab the first top-level JSON object if extra prose leaked
    if not text.startswith("{"):
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if match:
            text = match.group(0)
    return text.strip()


def parse_gemini_json(raw_text: str, original_query: str) -> CalculationResponse:
    """Parse Gemini's structured JSON reply and fall back safely if plain text."""
    cleaned = _strip_json_fences(raw_text)
    try:
        data = json.loads(cleaned)
        if not isinstance(data, dict):
            raise ValueError("JSON root is not an object")
        is_math = bool(data.get("is_math", True))
        expression = str(data.get("expression", "") or "").strip()
        answer = str(data.get("answer", "") or "").strip()
        display_answer = str(data.get("display_answer", "") or answer).strip()
        spoken = str(data.get("spoken_response", "") or "").strip()
        explanation = str(data.get("explanation", "") or "").strip()

        if not spoken:
            if is_math and display_answer:
                spoken = f"The answer is {display_answer}!"
            else:
                spoken = "I'm a calculator pet! Ask me any math question."

        return CalculationResponse(
            ok=True,
            is_math=is_math,
            query=original_query,
            expression=expression,
            answer=answer,
            display_answer=display_answer,
            spoken_response=spoken,
            explanation=explanation,
            source="gemini",
        )
    except Exception:
        # Plain text fallback — never crash on unexpected model formatting
        plain = (raw_text or "").strip().replace("**", "")
        if not plain:
            return CalculationResponse(
                ok=False,
                is_math=False,
                query=original_query,
                expression="",
                answer="",
                display_answer="",
                spoken_response="Oops, I got an empty answer. Could you try again?",
                explanation="Empty response from Gemini",
                source="error",
                error_code="api",
                error_message="Empty response from Gemini API.",
            )
        return CalculationResponse(
            ok=True,
            is_math=True,
            query=original_query,
            expression="",
            answer="",
            display_answer="",
            spoken_response=plain[:260],
            explanation=plain[:260],
            source="gemini",
        )


def _classify_exception(exc: Exception) -> Tuple[str, str]:
    msg = str(exc)
    low = msg.lower()
    if any(k in low for k in ("api_key", "api key", "unauthenticated", "invalid argument", "401", "permission_denied", "403")):
        return "auth", "Your Gemini API key looks invalid or lacks permission. Please update it in Settings."
    if any(k in low for k in ("429", "quota", "rate limit", "resource_exhausted")):
        return "rate_limit", "Gemini rate limit reached. Wait a moment and try again!"
    if any(k in low for k in ("timeout", "timed out", "deadline")):
        return "timeout", "Gemini took too long to respond. Please try again."
    if any(k in low for k in ("connection", "network", "dns", "getaddrinfo", "offline", "socket", "ssl")):
        return "network", "No internet connection right now."
    return "api", f"Gemini error: {msg[:140]}"


class GeminiCalculatorClient:
    """Wrapper around the official `google-genai` SDK."""

    def __init__(self, api_key: Optional[str] = None, model: str = "gemini-2.5-flash") -> None:
        self._api_key = (api_key or "").strip()
        self.model = (model or "gemini-2.5-flash").strip()
        self._client = None

    def configure(self, api_key: Optional[str], model: str) -> None:
        new_key = (api_key or "").strip()
        if new_key != self._api_key:
            self._api_key = new_key
            self._client = None
        self.model = (model or "gemini-2.5-flash").strip()

    def has_key(self) -> bool:
        return bool(self._api_key)

    def _get_client(self):
        if not self._api_key:
            raise RuntimeError("Missing Gemini API key")
        if self._client is None:
            from google import genai  # type: ignore

            self._client = genai.Client(api_key=self._api_key)
        return self._client

    def test_api_key(self) -> Tuple[bool, str]:
        """Validate the configured API key with a tiny live test request."""
        if not self._api_key:
            return False, "Please enter your Gemini API key first."
        try:
            from google.genai import types  # type: ignore

            client = self._get_client()
            resp = client.models.generate_content(
                model=self.model,
                contents="What is 2 + 2? Reply with just the number 4.",
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    max_output_tokens=16,
                ),
            )
            text = (getattr(resp, "text", "") or "").strip()
            if text:
                return True, f"Connected to {self.model}! Key is valid."
            return False, "API responded with empty text. Check your model name."
        except ImportError:
            return False, "The 'google-genai' package is not installed."
        except Exception as exc:
            _, friendly = _classify_exception(exc)
            log.warning("API key validation failed: %s", exc)
            return False, friendly

    def transcribe_audio_wav(self, wav_bytes: bytes) -> Tuple[bool, str]:
        """Optional fallback: transcribe spoken English/Hinglish math using Gemini audio."""
        if not self._api_key:
            return False, "No Gemini API key configured."
        try:
            from google.genai import types  # type: ignore

            client = self._get_client()
            resp = client.models.generate_content(
                model=self.model,
                contents=[
                    types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
                    AUDIO_TRANSCRIBE_PROMPT,
                ],
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    max_output_tokens=120,
                ),
            )
            text = (getattr(resp, "text", "") or "").strip()
            if not text:
                return False, "Could not hear any speech."
            return True, text
        except Exception as exc:
            _, friendly = _classify_exception(exc)
            log.warning("Gemini audio transcription failed: %s", exc)
            return False, friendly

    def calculate(self, query: str) -> CalculationResponse:
        """Send query to Gemini and independently verify numerical accuracy locally."""
        clean_query = (query or "").strip()
        if not clean_query:
            return CalculationResponse(
                ok=False,
                is_math=False,
                query="",
                expression="",
                answer="",
                display_answer="",
                spoken_response="I didn't catch that. Try clicking me again!",
                explanation="Empty query",
                source="error",
                error_code="empty",
                error_message="Empty query",
            )

        if not self._api_key:
            return self._offline_fallback(
                clean_query,
                error_code="no_key",
                error_message="Gemini API key not configured. Right-click me → Settings to add it.",
            )

        try:
            from google.genai import types  # type: ignore

            client = self._get_client()
            config = types.GenerateContentConfig(
                system_instruction=FULL_CALCULATOR_SYSTEM_PROMPT,
                temperature=0.0,
                response_mime_type="application/json",
            )
            response = client.models.generate_content(
                model=self.model,
                contents=clean_query,
                config=config,
            )
            raw_text = getattr(response, "text", "") or ""
            result = parse_gemini_json(raw_text, clean_query)

            # Independently verify arithmetic via safe Decimal / SymPy (no eval!)
            if result.ok and result.is_math and result.expression:
                check = validate_gemini_calculation(result.expression, result.answer)
                if check.valid and check.computed_value is not None:
                    result.verified = True
                    if check.matches_gemini is False:
                        log.info(
                            "Corrected Gemini answer for '%s': Gemini=%s, Verified=%s",
                            result.expression,
                            result.answer,
                            check.formatted_value,
                        )
                        exact_str = str(check.computed_value.normalize())
                        result.answer = exact_str
                        result.display_answer = check.formatted_value
                        result.spoken_response = f"Wait — verified! {result.expression} is {check.formatted_value}!"
                        result.explanation = f"{result.expression} = {check.formatted_value} (verified)"
                elif check.note == "Division by zero detected.":
                    result.answer = "undefined"
                    result.display_answer = "Undefined (÷ 0)"
                    result.spoken_response = "Oops! You can't divide by zero!"
                    result.explanation = "Division by zero is undefined"
                    result.verified = True
            return result

        except ImportError:
            return self._offline_fallback(
                clean_query,
                error_code="missing_sdk",
                error_message="Install 'google-genai' to use Gemini AI.",
            )
        except Exception as exc:
            code, friendly = _classify_exception(exc)
            log.warning("Gemini calculation failed (%s): %s", code, exc)
            # On network/rate limit/timeout errors, try safe local Decimal/SymPy fallback!
            if code in ("network", "rate_limit", "timeout"):
                return self._offline_fallback(clean_query, error_code=code, error_message=friendly)
            return CalculationResponse(
                ok=False,
                is_math=False,
                query=clean_query,
                expression="",
                answer="",
                display_answer="",
                spoken_response=friendly,
                explanation=friendly,
                source="error",
                error_code=code,
                error_message=friendly,
            )

    def _offline_fallback(self, query: str, error_code: str, error_message: str) -> CalculationResponse:
        local = try_local_nl_calculate(query)
        if local is not None:
            expr, dec_val, formatted = local
            spoken = f"{formatted}! (Calculated offline)"
            log.info("Offline fallback solved '%s' -> %s = %s", query, expr, formatted)
            return CalculationResponse(
                ok=True,
                is_math=True,
                query=query,
                expression=expr,
                answer=str(dec_val.normalize()),
                display_answer=formatted,
                spoken_response=spoken,
                explanation=f"{expr} = {formatted} (offline mode)",
                verified=True,
                source="local",
            )
        return CalculationResponse(
            ok=False,
            is_math=False,
            query=query,
            expression="",
            answer="",
            display_answer="",
            spoken_response=error_message,
            explanation=error_message,
            source="error",
            error_code=error_code,
            error_message=error_message,
        )

"""Secure API key storage using Windows Credential Manager (keyring) with DPAPI fallback."""

from __future__ import annotations

import base64
import ctypes
import sys
from ctypes import wintypes
from pathlib import Path
from typing import Optional

from config import APP_NAME, get_app_data_dir
from utils.logger import get_logger

log = get_logger("secure_storage")

SERVICE_NAME = APP_NAME
ACCOUNT_NAME = "gemini_api_key"
DPAPI_FILENAME = "gemini_key.dpapi"


def _dpapi_path() -> Path:
    return get_app_data_dir() / DPAPI_FILENAME


# --- Windows DPAPI fallback (zero external dependencies) ---

class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_encrypt(plaintext: str) -> bytes:
    raw = plaintext.encode("utf-8")
    in_buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), in_buf)
    out_blob = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    if not crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        APP_NAME,
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    ):
        raise OSError("Windows DPAPI CryptProtectData failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_decrypt(ciphertext: bytes) -> str:
    in_buf = ctypes.create_string_buffer(ciphertext, len(ciphertext))
    in_blob = _DATA_BLOB(len(ciphertext), in_buf)
    out_blob = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    if not crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    ):
        raise OSError("Windows DPAPI CryptUnprotectData failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData).decode("utf-8")
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _try_keyring():
    try:
        import keyring  # type: ignore

        backend = keyring.get_keyring()
        # Reject null/fail backends
        if "fail" in type(backend).__name__.lower() or "null" in type(backend).__name__.lower():
            return None
        return keyring
    except Exception:
        return None


def storage_backend_name() -> str:
    """Return a human-readable description of the active secure storage backend."""
    kr = _try_keyring()
    if kr is not None:
        return f"Windows Credential Manager ({type(kr.get_keyring()).__name__})"
    if sys.platform == "win32":
        return "Windows DPAPI Encrypted Store"
    return "Unavailable (missing keyring)"


def save_api_key(api_key: str) -> bool:
    """Store Gemini API key securely. Never writes plaintext to disk."""
    key = api_key.strip()
    if not key:
        return False

    kr = _try_keyring()
    if kr is not None:
        try:
            kr.set_password(SERVICE_NAME, ACCOUNT_NAME, key)
            # Clean up old fallback file if present
            dp = _dpapi_path()
            if dp.exists():
                dp.unlink(missing_ok=True)
            log.info("Saved Gemini API key in Credential Manager.")
            return True
        except Exception as exc:
            log.warning("keyring save failed, falling back to DPAPI: %s", exc)

    if sys.platform == "win32":
        try:
            encrypted = _dpapi_encrypt(key)
            _dpapi_path().write_bytes(base64.b64encode(encrypted))
            log.info("Saved Gemini API key with Windows DPAPI encryption.")
            return True
        except Exception as exc:
            log.error("DPAPI save failed: %s", exc)
            return False

    log.error("No secure storage backend available on this platform.")
    return False


def load_api_key() -> Optional[str]:
    """Load Gemini API key from secure storage."""
    kr = _try_keyring()
    if kr is not None:
        try:
            value = kr.get_password(SERVICE_NAME, ACCOUNT_NAME)
            if value and value.strip():
                return value.strip()
        except Exception as exc:
            log.warning("keyring read failed: %s", exc)

    if sys.platform == "win32":
        dp = _dpapi_path()
        if dp.exists():
            try:
                encrypted = base64.b64decode(dp.read_bytes())
                value = _dpapi_decrypt(encrypted).strip()
                if value:
                    return value
            except Exception as exc:
                log.warning("DPAPI read failed: %s", exc)

    return None


def delete_api_key() -> None:
    """Remove stored Gemini API key from all secure storage backends."""
    kr = _try_keyring()
    if kr is not None:
        try:
            kr.delete_password(SERVICE_NAME, ACCOUNT_NAME)
        except Exception:
            pass
    dp = _dpapi_path()
    if dp.exists():
        dp.unlink(missing_ok=True)
    log.info("Deleted stored Gemini API key.")


def has_api_key() -> bool:
    return bool(load_api_key())

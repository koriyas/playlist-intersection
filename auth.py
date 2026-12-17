from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from requests import exceptions as requests_exceptions
from yandex_music import Client
from yandex_music.exceptions import DeviceAuthError, YandexMusicError
from yandex_music.utils.request import Request

from exceptions import AuthenticationError, NetworkError

LOGGER = logging.getLogger(__name__)


def authenticate_client(force_reauth: bool = False) -> Client:
    load_dotenv()
    cache_path = _get_token_cache_path()

    if not force_reauth:
        cached_token = os.getenv("YANDEX_MUSIC_TOKEN") or _load_cached_token(cache_path)
        if cached_token:
            client = _try_init_client(cached_token)
            if client is not None:
                LOGGER.info("Authenticated with cached token.")
                return client
            LOGGER.warning("Cached token is invalid or expired. Falling back to device authentication.")

    return _authenticate_with_device_flow(cache_path)


def _authenticate_with_device_flow(cache_path: Path) -> Client:
    timeout = _get_device_auth_timeout()
    device_name = os.getenv("DEVICE_AUTH_DEVICE_NAME", "Playlist Compare MVP")
    client = _build_client()

    def on_code(code: object) -> None:
        verification_url = getattr(code, "verification_url", "https://passport.yandex.ru/auth")
        user_code = getattr(code, "user_code", "<unknown>")
        expires_in = _safe_int(getattr(code, "expires_in", None))
        if os.name == "nt" and sys.stdout is None:
            import ctypes
            import webbrowser
            webbrowser.open(verification_url)
            ctypes.windll.user32.MessageBoxW(
                None, f"Введи код {user_code} на странице Яндекса:\n{verification_url}\n\nЗатем нажми OK.",
                "Пересечение · Вход в Яндекс", 0x40040,
            )
            return
        expires_text = ""
        if expires_in:
            expires_text = f" The code is valid for about {max(1, expires_in // 60)} minute(s)."
        print("Open the URL below and enter the code to authorize the app:")
        print(f"  URL:  {verification_url}")
        print(f"  CODE: {user_code}")
        print(f"  NOTE: Complete confirmation in Yandex before the code expires.{expires_text}")
        print()

    try:
        device_auth_kwargs = {"on_code": on_code, "device_name": device_name}
        if timeout is not None:
            device_auth_kwargs["timeout"] = timeout

        token = client.device_auth(**device_auth_kwargs)
        access_token = getattr(token, "access_token", None)
        if not access_token:
            raise AuthenticationError("Device authentication completed without an access token.")

        _save_cached_token(cache_path, access_token)
        client.init()
        LOGGER.info("Device authentication completed successfully.")
        return client
    except DeviceAuthError as exc:
        raise AuthenticationError(_format_device_auth_error(str(exc))) from exc
    except (YandexMusicError, requests_exceptions.RequestException) as exc:
        raise NetworkError(f"Unable to complete authentication because of an API or network error: {exc}") from exc


def _try_init_client(token: str) -> Client | None:
    try:
        client = _build_client(token).init()
        if client.account_status() is None:
            return None
        return client
    except (YandexMusicError, requests_exceptions.RequestException):
        return None


def _get_token_cache_path() -> Path:
    raw_path = os.getenv("TOKEN_CACHE_FILE", ".cache/yandex_music_token.json")
    return Path(raw_path)


def _build_client(token: str | None = None) -> Client:
    request_timeout = _get_request_timeout_sec()
    client = Client(token, request=Request(timeout=request_timeout))
    LOGGER.debug("Configured yandex-music request timeout to %s second(s).", request_timeout)
    return client


def _get_device_auth_timeout() -> int | None:
    raw_timeout = os.getenv("DEVICE_AUTH_TIMEOUT_SEC")
    if raw_timeout is None or not raw_timeout.strip():
        return None

    timeout = _safe_int(raw_timeout)
    if timeout is None or timeout <= 0:
        LOGGER.warning("Ignoring invalid DEVICE_AUTH_TIMEOUT_SEC=%r", raw_timeout)
        return None
    return timeout


def _get_request_timeout_sec() -> int:
    raw_timeout = os.getenv("YANDEX_MUSIC_REQUEST_TIMEOUT_SEC", "20")
    timeout = _safe_int(raw_timeout)
    if timeout is None or timeout <= 0:
        LOGGER.warning("Ignoring invalid YANDEX_MUSIC_REQUEST_TIMEOUT_SEC=%r and using 20 seconds.", raw_timeout)
        return 20
    return timeout


def _format_device_auth_error(error_text: str) -> str:
    normalized = error_text.strip()
    lowered = normalized.casefold()

    if "invalid_grant" in lowered or "expired_token" in lowered:
        return (
            "Device authentication code expired or was not confirmed in time. "
            "Run the command again, open the shown URL immediately, and finish confirmation before the code expires."
        )
    if "access_denied" in lowered:
        return "Device authentication was denied in Yandex. Run the command again and approve the login request."
    if "timed out" in lowered:
        return (
            "Device authentication timed out before confirmation finished. "
            "Run the command again and complete confirmation sooner."
        )

    return f"Device authentication failed: {normalized}"


def _safe_int(value: object | None) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _load_cached_token(cache_path: Path) -> str | None:
    if not cache_path.exists():
        return None

    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        LOGGER.warning("Unable to read cached token from %s: %s", cache_path, exc)
        return None

    token = data.get("access_token")
    if isinstance(token, str) and token.strip():
        return token.strip()
    return None


def _save_cached_token(cache_path: Path, access_token: str) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"access_token": access_token}
    cache_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

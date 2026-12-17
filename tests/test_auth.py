from auth import _format_device_auth_error, _get_device_auth_timeout, _get_request_timeout_sec


def test_format_device_auth_error_for_invalid_grant() -> None:
    message = _format_device_auth_error("invalid_grant")

    assert "expired" in message
    assert "Run the command again" in message


def test_get_device_auth_timeout_returns_none_when_not_set(monkeypatch) -> None:
    monkeypatch.delenv("DEVICE_AUTH_TIMEOUT_SEC", raising=False)

    assert _get_device_auth_timeout() is None


def test_get_device_auth_timeout_parses_positive_integer(monkeypatch) -> None:
    monkeypatch.setenv("DEVICE_AUTH_TIMEOUT_SEC", "120")

    assert _get_device_auth_timeout() == 120


def test_get_request_timeout_uses_default_when_not_set(monkeypatch) -> None:
    monkeypatch.delenv("YANDEX_MUSIC_REQUEST_TIMEOUT_SEC", raising=False)

    assert _get_request_timeout_sec() == 20


def test_get_request_timeout_parses_positive_integer(monkeypatch) -> None:
    monkeypatch.setenv("YANDEX_MUSIC_REQUEST_TIMEOUT_SEC", "45")

    assert _get_request_timeout_sec() == 45

import pytest

from exceptions import InvalidPlaylistUrlError
from playlist_parser import parse_playlist_url


def test_parse_valid_playlist_url_with_query_params() -> None:
    result = parse_playlist_url("https://music.yandex.ru/users/test-user/playlists/42?utm_source=share")

    assert result.user_id == "test-user"
    assert result.kind == 42


def test_parse_valid_playlist_url_without_scheme() -> None:
    result = parse_playlist_url("music.yandex.com/users/friend/playlists/7")

    assert result.user_id == "friend"
    assert result.kind == 7


def test_parse_invalid_playlist_host() -> None:
    with pytest.raises(InvalidPlaylistUrlError):
        parse_playlist_url("https://example.com/users/friend/playlists/7")


@pytest.mark.parametrize("prefix", ["lk.", "", "ch."])
def test_shared_playlist_url(prefix):
    identifier = prefix + "2aa47899-359f-4d3e-a926-82cc774cd9d9"
    url = "https://music.yandex.ru/playlists/" + identifier
    ref = parse_playlist_url(url + "?utm_source=share")
    assert ref.uuid == identifier
    assert ref.canonical_url() == url


def test_parse_invalid_playlist_path() -> None:
    with pytest.raises(InvalidPlaylistUrlError):
        parse_playlist_url("https://music.yandex.ru/album/123")

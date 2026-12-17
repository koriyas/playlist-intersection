# Пересечение · Yandex Music Playlist Compare

Локальное приложение для поиска общих треков в двух плейлистах Яндекс Музыки. Поддерживает ссылки на «Мне нравится», сравнение по ID или метаданным и экспорт отчёта в CSV, JSON и TXT.

### Быстрый старт

**Windows x64:** скачай `PlaylistIntersection.exe` из [последнего релиза](https://github.com/koriyas/playlist-intersection/releases/latest) и открой двойным щелчком. Python входит в сборку. Откроется браузер, при первом сравнении появится окно входа в Яндекс. Приложение хранит токен в профиле текущего пользователя Windows.

### Запуск из исходников

Понадобятся Python 3.11+ и аккаунт Яндекс Музыки с доступом к обоим плейлистам. Из папки проекта выполни:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe web_ui.py --port 0 --open-browser
```

Вставь две ссылки и нажми **Найти общие треки**. При первом входе ссылка и код появятся в терминале. Проверь совпадения, затем нажми **Создать плейлист**. Страница покажет ход добавления треков и ссылку на результат.

Для запуска без терминала в Windows после установки зависимостей один раз выполни ` .\.venv\Scripts\python.exe create_shortcut.py `. На рабочем столе появится ярлык **Пересечение**. Он открывает приложение в браузере, а при первом входе показывает код в отдельном окне.

CLI application that compares two Yandex Music playlists, finds common tracks, and creates a new playlist in the authenticated user's account.

## What this MVP does

1. Authenticates the user with `yandex-music`.
2. Accepts two Yandex Music playlist URLs.
3. Loads both playlists and their tracks.
4. Compares tracks in two modes:
   - `exact`: by Yandex Music internal track ID.
   - `smart`: first exact matching, then fallback matching by normalized `title + artists + duration`.
5. Removes duplicates before creating the output playlist.
6. Creates a new playlist in the authenticated user's account.
7. Adds common tracks to the created playlist.
8. Prints a clear summary with counts, added tracks, skipped tracks, and reasons.

## Project structure

- `main.py` - CLI entry point.
- `auth.py` - authentication and token cache handling.
- `playlist_parser.py` - Yandex Music playlist URL parser.
- `playlist_service.py` - playlist loading and playlist creation via `yandex-music`.
- `matcher.py` - exact and smart matching logic.
- `reporting.py` - detailed report generation for dry-run and saved run reports.
- `models.py` - internal dataclasses.
- `exceptions.py` - application-specific exceptions.
- `tests/` - minimal unit tests.

## Requirements

- Python 3.11+
- Yandex Music account
- Access to the playlists you want to compare

## Installation

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

Optional environment setup:

```powershell
Copy-Item .env.example .env
```

You can provide `YANDEX_MUSIC_TOKEN` manually in `.env`, or leave it empty and let the app start OAuth Device Flow on first run.

Network tuning:

- `YANDEX_MUSIC_REQUEST_TIMEOUT_SEC=20` increases the per-request timeout above the library default.
- `YANDEX_MUSIC_RETRY_COUNT=2` retries Yandex Music requests on timeout.

## Run

Interactive mode:

```powershell
python main.py
```

Direct mode:

```powershell
python main.py `
  --playlist-a "https://music.yandex.ru/users/example/playlists/1" `
  --playlist-b "https://music.yandex.ru/users/friend/playlists/42" `
  --match-mode smart `
  --playlist-title "Наши общие треки" `
  --visibility private
```

Dry run without playlist creation:

```powershell
python main.py `
  --playlist-a "https://music.yandex.ru/users/example/playlists/1" `
  --playlist-b "https://music.yandex.ru/users/friend/playlists/42" `
  --match-mode smart `
  --dry-run
```

Detailed report:

```powershell
python main.py `
  --playlist-a "https://music.yandex.ru/users/example/playlists/1" `
  --playlist-b "https://music.yandex.ru/users/friend/playlists/42" `
  --match-mode smart `
  --dry-run `
  --report-file ".reports\\friends_report.json"
```

Supported report formats:

- `.json` - structured full report with exact and smart matches separated.
- `.txt` - readable text report for quick review.
- `.csv` - flat table for Excel, Google Sheets, or manual filtering.

Playlist visibility:

- `--visibility private` - the created playlist stays private in your account.
- `--visibility public` - the created playlist can be visible in your profile and accessible by link.

Custom title:

```powershell
python main.py `
  --playlist-a "https://music.yandex.ru/users/example/playlists/1" `
  --playlist-b "https://music.yandex.ru/users/friend/playlists/42" `
  --playlist-title "Общие треки с Машей"
```

CSV export:

```powershell
python main.py `
  --playlist-a "https://music.yandex.ru/users/example/playlists/1" `
  --playlist-b "https://music.yandex.ru/users/friend/playlists/42" `
  --dry-run `
  --report-file ".reports\\friends_report.csv"
```

If no cached token is available, the app will print a URL and a one-time code for Yandex OAuth Device Flow. After successful login the access token is cached in `.cache/yandex_music_token.json`.

If you see `invalid_grant` during login, the device code most likely expired before confirmation finished. Start the command again and complete the Yandex confirmation immediately after the code appears.

If playlist loading times out, try increasing `YANDEX_MUSIC_REQUEST_TIMEOUT_SEC` to `30` or `45`.

## Tests

```powershell
pytest
```

## Notes about the library usage

This MVP intentionally uses the unofficial `yandex-music` library and does not assume an official public Yandex Music API.

Implementation is aligned with the current `yandex-music-api` documentation:

- `Client.device_auth(...)` for OAuth Device Flow.
- `Client.account_status()` for account validation.
- `Client.users_playlists(kind, user_id)` for playlist loading.
- `Client.users_playlists_create(title, visibility, user_id)` for playlist creation.
- `Client.users_playlists_insert_track(kind, track_id, album_id, at, revision, user_id)` for adding tracks.

## Known limitations

- `smart` mode is heuristic and may produce false positives or false negatives for remasters, live versions, and alternate releases.
- Playlist tracks are enriched one-by-one when full track metadata is missing, which can be slow on large playlists.
- The library returns an access token from Device Flow, but automatic refresh is not implemented here.
- Some tracks may be skipped if `album_id` is missing, because playlist insertion requires both `track_id` and `album_id`.
- Private playlists that are inaccessible to the authenticated user cannot be compared.
- `smart` matches are heuristic, so the dry-run report is the best place to review them before creating a playlist.
- CSV export is intentionally flat, so some nested details from JSON are simplified into row columns.

## Ideas for V2

- Add batch loading or caching for full track metadata.
- Add a dry-run mode without playlist creation.
- Add CSV or JSON export for reports.
- Add a simple local web UI.
- Add better conflict resolution when multiple smart matches are possible.

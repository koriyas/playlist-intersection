"""Local browser interface for comparing two playlists."""
import json
import argparse
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv

from auth import authenticate_client
from exceptions import AppError, InvalidPlaylistUrlError
from matcher import match_tracks
from models import MatchMode
from playlist_parser import parse_playlist_url
from playlist_service import YandexMusicPlaylistService
from reporting import write_report


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, mime, status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/app-id":
            return self.reply(b"playlist-intersection-desktop-v1", "text/plain")
        state = getattr(self.server, "creation_progress", None)
        if state and self.path == "/progress/" + state[0]:
            return self.reply(json.dumps(state[1]).encode(), "application/json")
        if self.path != "/":
            return self.send_error(404)
        self.reply(Path(__file__).with_name("web_ui.html").read_bytes(), "text/html")

    def do_POST(self):
        with self.server.action_lock:
            self.handle_action()

    def handle_action(self):
        address = f"127.0.0.1:{self.server.server_port}"
        if (self.headers.get("Host") != address or
                self.headers.get("Origin") != f"http://{address}"):
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 16384:
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            if self.path == "/compare":
                refs = [parse_playlist_url(data[k]) for k in ("a", "b")]
                mode = MatchMode(data["mode"])
                tolerance = int(data.get("tolerance", 2))
                if tolerance < 0:
                    raise ValueError("Допуск должен быть неотрицательным.")
                service = YandexMusicPlaylistService(authenticate_client(force_reauth=data.get("reauth") == "on"))
                a, b = [service.get_playlist(ref) for ref in refs]
                matches = match_tracks(a.tracks, b.tracks, mode, tolerance)
                key = secrets.token_urlsafe(24)
                self.server.preview = (key, service, matches.common_tracks)
                self.server.report = dict(playlist_a=a, playlist_b=b, match_result=matches,
                                          duration_tolerance_sec=tolerance, dry_run=True)
                result = dict(key=key, title=service.build_common_playlist_title(a.title, b.title),
                              tracks=[t.display_name for t in matches.common_tracks])
            elif self.path == "/report":
                if data["format"] not in ("json", "txt", "csv") or self.server.report_key != data["key"]:
                    raise ValueError("Повтори сравнение.")
                with TemporaryDirectory() as directory:
                    path = Path(directory) / ("report." + data["format"])
                    write_report(path, **self.server.report)
                    return self.reply(path.read_bytes(), "application/octet-stream")
            elif self.path == "/create":
                preview = self.server.preview
                if not preview or preview[0] != data["key"] or not preview[2]:
                    raise ValueError("Повтори сравнение для создания плейлиста.")
                title = data["title"].strip()
                if not title or data["visibility"] not in ("private", "public"):
                    raise ValueError("Проверь название и видимость.")
                self.server.preview = None
                def progress(url, added, skipped):
                    self.server.creation_progress = (preview[0], dict(url=url, added=added, skipped=skipped,
                                                                     total=len(preview[2])))

                progress(None, 0, 0)
                created = preview[1].create_common_playlist(title, preview[2], data["visibility"], progress)
                self.server.report.update(playlist_title=title, visibility=data["visibility"],
                                          dry_run=False, creation_result=created)
                result = dict(url=created.url, added=len(created.added_tracks),
                              skipped=len(created.skipped_tracks))
            else:
                return self.send_error(404)
            if self.path == "/compare":
                self.server.report_key = key
                self.server.report.update(playlist_title=data.get("title", "").strip() or result["title"],
                                          visibility=data.get("visibility", "private"))
        except InvalidPlaylistUrlError:
            result = dict(error="Вставь ссылку Яндекс Музыки на плейлист или коллекцию «Мне нравится».")
        except (AppError, ValueError, KeyError, TypeError, AttributeError) as exc:
            result = dict(error=str(exc) or "Проверь введённые данные.")
        self.reply(json.dumps(result).encode(), "application/json", 400 if "error" in result else 200)


if __name__ == "__main__":
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.action_lock = Lock()
        server.preview = None
        print(f"Открой http://127.0.0.1:{server.server_port}", flush=True)
        if args.open_browser:
            import webbrowser
            Thread(target=webbrowser.open, args=(f"http://127.0.0.1:{server.server_port}/",), daemon=True).start()
        server.serve_forever()

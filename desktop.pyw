"""Windows desktop entry point."""
import ctypes
import http.client
import os
from pathlib import Path
import sys
from threading import Lock, Thread
import webbrowser


def main():
    root = Path(__file__).resolve().parent
    if getattr(sys, "frozen", False):
        data_dir = Path(os.environ["LOCALAPPDATA"]) / "PlaylistIntersection"
        data_dir.mkdir(parents=True, exist_ok=True)
        os.chdir(data_dir)
    else:
        os.chdir(root)
        sys.path.insert(0, str(root / ".codex_deps"))
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    from web_ui import Handler, ThreadingHTTPServer, load_dotenv

    load_dotenv()
    class DesktopServer(ThreadingHTTPServer):
        allow_reuse_address = False

    first_port = 18775 if getattr(sys, "frozen", False) else 18765
    for port in range(first_port, first_port + 10):
        url = f"http://127.0.0.1:{port}/"
        try:
            server = DesktopServer(("127.0.0.1", port), Handler)
        except OSError:
            probe = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            try:
                probe.request("GET", "/app-id")
                if probe.getresponse().read(64) == b"playlist-intersection-desktop-v1":
                    webbrowser.open(url)
                    return
            except (OSError, http.client.HTTPException):
                pass
            finally:
                probe.close()
            continue
        with server:
            server.action_lock = Lock()
            server.preview = None
            Thread(target=webbrowser.open, args=(url,), daemon=True).start()
            server.serve_forever()
        return
    raise RuntimeError("Все локальные порты приложения заняты.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None, str(exc), "Пересечение · Ошибка запуска", 16)

r"""
Static server for the localhost bench apps (bench/local/apps). No network, no dependencies.

    .venv\Scripts\python bench\local\serve.py --port 8765        # then open http://localhost:8765/

- /<app>/...            files from apps/<app>/
- /<app>/<client route> apps/<app>/index.html when the path has no file extension and no such file
                        (single-page apps use history.pushState, so a reload of /shop/cart must work)
- listens on 127.0.0.1 and, when the machine has it, ::1 (Chromium may try either for "localhost").
  The helpdesk chat widget is loaded from 127.0.0.1 while the page is on localhost, so it is a real
  cross-origin iframe.

Import use (validate.py): `start(port) -> (servers, port)`, `stop(servers)`.
"""

import argparse
import http.server
import socket
import socketserver
import sys
import threading
from pathlib import Path
from urllib.parse import unquote, urlsplit

APPS = Path(__file__).resolve().parent / "apps"

TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".txt": "text/plain; charset=utf-8",
}


class Handler(http.server.SimpleHTTPRequestHandler):
    quiet = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(APPS), **kwargs)

    def guess_type(self, path):                    # Windows' registry can map .js to text/plain
        return TYPES.get(Path(str(path)).suffix.lower(), "application/octet-stream")

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        if not self.quiet:
            super().log_message(fmt, *args)

    def send_head(self):
        path = unquote(urlsplit(self.path).path)
        target = Path(self.translate_path(self.path))
        if not target.exists():
            parts = [p for p in path.split("/") if p]
            last = parts[-1] if parts else ""
            app = parts[0] if parts else ""
            # SPA fallback: only for a real app folder, only for extension-less paths
            if app and "." not in last and app.replace("-", "").replace("_", "").isalnum() \
                    and (APPS / app / "index.html").is_file():
                self.path = "/" + app + "/index.html"
        return super().send_head()


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = False


class Server6(Server):
    address_family = socket.AF_INET6


def start(port: int = 0, quiet: bool = True):
    """Serve in background threads. port=0 picks a free port. Returns (servers, port)."""
    Handler.quiet = quiet
    servers = [Server(("127.0.0.1", port), Handler)]
    port = servers[0].server_address[1]
    try:
        servers.append(Server6(("::1", port), Handler))
    except OSError:
        pass                                        # no IPv6 loopback: 127.0.0.1 is enough
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    return servers, port


def stop(servers) -> None:
    for s in servers:
        s.shutdown()
        s.server_close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("port_pos", nargs="?", type=int, help="port (same as --port)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--verbose", action="store_true", help="log every request")
    a = ap.parse_args()
    port = a.port_pos or a.port
    servers, port = start(port, quiet=not a.verbose)
    print(f"bench apps on http://localhost:{port}/  (Ctrl+C to stop)", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        stop(servers)
        sys.exit(0)


if __name__ == "__main__":
    main()

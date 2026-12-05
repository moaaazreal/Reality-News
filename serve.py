"""Reality News — Local Dev Server
frontend/ ko root ke taur par serve karta hai aur /data/* ko project ke data/
folder se map karta hai (taake frontend JSON data fetch kar sake).

Usage:  python serve.py  [port]"""

import os
import sys
from http.server import HTTPServer, SimpleHTTPRequestHandler

ROOT = os.path.dirname(os.path.abspath(__file__))
FRONTEND = os.path.join(ROOT, "frontend")
DATA = os.path.join(ROOT, "data")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=FRONTEND, **kwargs)

    def translate_path(self, path):
        # /data/... -> project_root/data/...
        if path.startswith("/data/") or path == "/data":
            rel = path[len("/data"):].lstrip("/")
            return os.path.join(DATA, rel.replace("/", os.sep))
        return super().translate_path(path)

    def end_headers(self):
        # no-cache during development (smart loading system handles caching)
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):
        sys.stdout.write("  %s\n" % (fmt % args))


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    addr = ("127.0.0.1", port)
    server = HTTPServer(addr, Handler)
    print("=" * 56)
    print("  REALITY NEWS — Local Preview Server")
    print("  URL:  http://localhost:" + str(port))
    print("  Stop: Ctrl+C")
    print("=" * 56)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
        server.server_close()


if __name__ == "__main__":
    main()

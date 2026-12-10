"""Tiny local web server so the browser extension can send downloads to the app.

Listens only on 127.0.0.1. Requests from normal web pages are refused; only
browser-extension origins (or no origin) are accepted.
"""
import json
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import APP_NAME, VERSION

ALLOWED_ORIGINS = ("chrome-extension://", "moz-extension://", "extension://")


class Bridge:
    def __init__(self, port):
        self.port = port
        self.inbox = queue.Queue()      # dicts from the extension; the UI reads them
        self.server = None
        self.error = None

    def start(self):
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _origin_ok(self):
                origin = self.headers.get("Origin")
                return origin is None or origin.startswith(ALLOWED_ORIGINS)

            def _send(self, code, obj):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                origin = self.headers.get("Origin")
                if origin and origin.startswith(ALLOWED_ORIGINS):
                    self.send_header("Access-Control-Allow-Origin", origin)
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self):
                if not self._origin_ok():
                    self.send_response(403)
                    self.end_headers()
                    return
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin", ""))
                self.send_header("Access-Control-Allow-Methods", "GET, POST")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-RDM")
                self.end_headers()

            def do_GET(self):
                if not self._origin_ok():
                    return self._send(403, {"error": "forbidden"})
                if self.path.startswith("/ping"):
                    return self._send(200, {"app": APP_NAME, "version": VERSION})
                if self.path.startswith("/show") and self.headers.get("Origin") is None:
                    bridge.inbox.put({"action": "show"})   # second copy of the app was opened
                    return self._send(200, {"ok": 1})
                self._send(404, {"error": "not found"})

            def do_POST(self):
                if not self._origin_ok() or self.headers.get("X-RDM") != "1":
                    return self._send(403, {"error": "forbidden"})
                try:
                    n = min(int(self.headers.get("Content-Length", "0")), 1_000_000)
                    data = json.loads(self.rfile.read(n) or b"{}")
                except (ValueError, OSError):
                    return self._send(400, {"error": "bad json"})
                if self.path.startswith("/add"):
                    items = data.get("items") if isinstance(data.get("items"), list) else [data]
                    ok = 0
                    for d in items[:500]:
                        url = str(d.get("url", ""))
                        if url.startswith(("http://", "https://", "ftp://")):
                            bridge.inbox.put({
                                "url": url,
                                "filename": str(d.get("filename") or ""),
                                "referrer": str(d.get("referrer") or ""),
                                "cookies": str(d.get("cookies") or ""),
                                "useragent": str(d.get("useragent") or ""),
                                "kind": "video" if d.get("kind") == "video" else "file",
                                "quality": str(d.get("quality") or "")[:10],
                                "size": int(d.get("size") or -1) if str(d.get("size") or "").lstrip("-").isdigit() else -1,
                            })
                            ok += 1
                    return self._send(200, {"ok": ok})
                self._send(404, {"error": "not found"})

        try:
            self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        except OSError as e:
            self.error = str(e)
            return False
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return True

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()

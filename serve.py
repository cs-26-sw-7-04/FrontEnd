"""Run with python3 serve.py. Only forward dashboard operations to the local API."""
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re

ROUTES = {
    "GET": r"/(?:health|tasks|assignments|auctions/[0-9a-f-]{36}|operator/(?:tasks|auctions(?:/[0-9a-f-]{36}/bids)?))",
    "POST": r"/(?:tasks|operator/auctions(?:/[0-9a-f-]{36}/clear(?:\?force=true)?)?)",
}


class Dashboard(BaseHTTPRequestHandler):
    def reply(self, status, content, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def serve(self):
        if self.headers.get("Host") not in {"localhost:7778", "127.0.0.1:7778"}:
            return self.send_error(403)
        if self.command == "GET" and self.path == "/":
            return self.reply(200, Path(__file__).with_name("index.html").read_bytes(), "text/html; charset=utf-8")
        if not re.fullmatch(ROUTES[self.command], self.path):
            return self.send_error(404)
        key = self.headers.get("X-API-Key", "")
        if self.path != "/health" and not key:
            return self.reply(401, b'{"detail":"API key required"}')
        length = self.headers.get("Content-Length", "0")
        if not length.isdecimal() or len(length) > 7 or int(length) > 1000000:
            return self.send_error(413)
        body = self.rfile.read(int(length)) if self.command == "POST" else None
        api = HTTPConnection("127.0.0.1", 7777, timeout=55)
        try:
            api.request(self.command, self.path, body, {"X-API-Key": key, "Content-Type": "application/json"})
            response = api.getresponse()
            self.reply(response.status, response.read())
        except (OSError, HTTPException):
            self.reply(502, b'{"detail":"Auction house unavailable on port 7777"}')
        finally:
            api.close()

    do_GET = serve
    do_POST = serve


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 7778), Dashboard).serve_forever()

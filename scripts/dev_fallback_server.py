#!/usr/bin/env python3
"""Lightweight fallback for :8443 when Node/Vite is unavailable.
Serves dashboard/dist and proxies /api/* to the main API server."""
from __future__ import annotations
import argparse, http.server, os, sys, urllib.request, urllib.error
from pathlib import Path

class Handler(http.server.SimpleHTTPRequestHandler):
    api_base = "http://127.0.0.1:8000"
    dist = Path(".")
    def do_GET(self): self._handle()
    def do_POST(self): self._handle()
    def do_OPTIONS(self): self._handle()
    def log_message(self, fmt, *args): print(f"[fallback] {self.address_string()} - {fmt % args}")
    def _handle(self):
        if self.path.startswith("/api/"):
            self._proxy()
            return
        # static / SPA
        path = self.path.split("?",1)[0]
        if path == "/":
            path = "/index.html"
        fs = (self.dist / path.lstrip("/")).resolve()
        if not str(fs).startswith(str(self.dist.resolve())) or not fs.is_file():
            # SPA fallback
            fs = self.dist / "index.html"
        if not fs.is_file():
            self.send_error(404); return
        data = fs.read_bytes()
        ctype = self.guess_type(str(fs))
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store" if fs.name == "index.html" else "public, max-age=3600")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)
    def _proxy(self):
        url = self.api_base + self.path
        body = None
        if self.command in ("POST","PUT","PATCH"):
            n = int(self.headers.get("Content-Length","0") or 0)
            body = self.rfile.read(n) if n else b""
        req = urllib.request.Request(url, data=body, method=self.command)
        for h in ("Content-Type","Accept","Authorization"):
            v = self.headers.get(h)
            if v: req.add_header(h, v)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
                self.send_response(r.status)
                for h,v in r.headers.items():
                    if h.lower() in ("content-type","content-length","cache-control"):
                        self.send_header(h,v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if self.command != "HEAD": self.wfile.write(data)
        except urllib.error.HTTPError as e:
            data = e.read()
            self.send_response(e.code)
            self.send_header("Content-Type", e.headers.get("Content-Type","application/json"))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception as e:
            msg = str(e).encode()
            self.send_response(502)
            self.send_header("Content-Type","text/plain")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8443)
    ap.add_argument("--dist", default="dashboard/dist")
    ap.add_argument("--api-base", default="http://127.0.0.1:8000")
    args = ap.parse_args()
    Handler.api_base = args.api_base.rstrip("/")
    Handler.dist = Path(args.dist).resolve()
    os.chdir(Handler.dist)
    http.server.ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()

if __name__ == "__main__":
    main()

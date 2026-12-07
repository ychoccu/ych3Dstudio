#!/usr/bin/env python3
"""
YCH OT 3D Studio — Zero-Dependency Local Companion Server & Meshy AI Proxy
--------------------------------------------------------------------------
Serves ych_ot_3d_studio.html on http://localhost:8080 (enabling browser camera
access via getUserMedia) and proxies Meshy OpenAPI v2 + signed asset downloads
without browser CORS restrictions.

Usage:
  MESHY_API_KEY="msy_..." python3 ych_studio_server.py
  # or without env var (configure key inside the app's API & Credits modal):
  python3 ych_studio_server.py
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("PORT", "8080"))
HOST = os.environ.get("HOST", "127.0.0.1")
ROOT_DIR = Path(__file__).resolve().parent
MESHY_API_ORIGIN = "https://api.meshy.ai/openapi"
ALLOWED_ASSET_HOSTS = {"assets.meshy.ai", "storage.googleapis.com"}


class StudioHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT_DIR), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _send_json(self, status_code: int, payload: dict):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _get_meshy_key(self) -> str:
        header_key = (self.headers.get("X-Meshy-Api-Key") or "").strip()
        if header_key:
            return header_key
        return (os.environ.get("MESHY_API_KEY") or "").strip()

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path in ("/", ""):
            self.path = "/ych_ot_3d_studio.html"
            return super().do_GET()

        if parsed.path == "/api/health":
            return self._send_json(
                200,
                {
                    "ok": True,
                    "service": "ych-ot-3d-studio-proxy",
                    "has_meshy_key": bool(os.environ.get("MESHY_API_KEY", "").strip()),
                },
            )

        if parsed.path.startswith("/api/meshy/"):
            return self._proxy_meshy("GET", parsed)

        if parsed.path == "/api/meshy-asset":
            return self._proxy_asset(parsed)

        return super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path.startswith("/api/meshy/"):
            return self._proxy_meshy("POST", parsed)
        return self._send_json(404, {"error": "Not found"})

    def _proxy_meshy(self, method: str, parsed):
        api_key = self._get_meshy_key()
        if not api_key:
            return self._send_json(
                401,
                {
                    "message": "Missing Meshy API key. Set MESHY_API_KEY env var or enter it in API & Credits settings."
                },
            )

        subpath = parsed.path[len("/api/meshy") :]
        if not subpath.startswith("/"):
            subpath = "/" + subpath
        target_url = f"{MESHY_API_ORIGIN}{subpath}"
        if parsed.query:
            target_url += f"?{parsed.query}"

        body = None
        if method == "POST":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b"{}"

        req = urllib.request.Request(
            target_url,
            data=body,
            method=method,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "YCH-OT-3D-Studio/2.0",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                resp_bytes = resp.read()
                self.send_response(resp.status)
                self.send_header(
                    "Content-Type", resp.headers.get("Content-Type", "application/json")
                )
                self.send_header("Content-Length", str(len(resp_bytes)))
                self.end_headers()
                self.wfile.write(resp_bytes)
        except urllib.error.HTTPError as e:
            err_bytes = e.read()
            self.send_response(e.code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err_bytes)))
            self.end_headers()
            self.wfile.write(err_bytes)
        except Exception as exc:
            self._send_json(502, {"message": f"Upstream Meshy error: {exc}"})

    def _proxy_asset(self, parsed):
        qs = urllib.parse.parse_qs(parsed.query)
        target_url = (qs.get("url") or [""])[0]
        target_parsed = urllib.parse.urlsplit(target_url)
        host = (target_parsed.hostname or "").lower()
        is_allowed = host in ALLOWED_ASSET_HOSTS or host.endswith(".meshy.ai")
        if target_parsed.scheme != "https" or not is_allowed:
            return self._send_json(
                400, {"message": "Asset proxy only allows HTTPS downloads from assets.meshy.ai"}
            )
        req = urllib.request.Request(
            target_url, headers={"User-Agent": "YCH-OT-3D-Studio/2.0"}
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = resp.read()
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    resp.headers.get("Content-Type", "application/octet-stream"),
                )
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        except Exception as exc:
            self._send_json(502, {"message": f"Asset download error: {exc}"})


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), StudioHandler)
    print(f"YCH OT 3D Studio running at http://{HOST}:{PORT}/ych_ot_3d_studio.html")
    print(
        f"Meshy API proxy: http://{HOST}:{PORT}/api/meshy/* "
        f"(env key: {'SET' if os.environ.get('MESHY_API_KEY') else 'not set — configure in UI'})"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        sys.exit(0)

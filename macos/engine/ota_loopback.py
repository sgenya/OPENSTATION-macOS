"""Loopback-only OTA protocol simulator for offline macOS development.

This module cannot serve the station: it binds only 127.0.0.1 and does not
implement the DNS, HTTPS, BLE, or ADB stages of installation.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import ota_archive


OTA_PATH = "/yandexstation_2/ota/5000000921.zip"


class LoopbackOtaServer(ThreadingHTTPServer):
    def __init__(self, archive: Path | None = None):
        if archive is not None:
            ota_archive.inspect(archive)
        self.archive = archive
        super().__init__(("127.0.0.1", 0), LoopbackOtaHandler)


class LoopbackOtaHandler(BaseHTTPRequestHandler):
    server: LoopbackOtaServer

    def log_message(self, format: str, *args) -> None:
        # Requests can carry device identifiers; tests do not persist them.
        pass

    def do_GET(self) -> None:
        self._reply()

    def do_HEAD(self) -> None:
        self._reply()

    def _reply(self) -> None:
        path = urlsplit(self.path).path.lower()
        if "check_updates" in path or "allow_update" in path:
            if self.server.archive is None:
                return self._json({"hasUpdate": False})
            host = f"127.0.0.1:{self.server.server_port}"
            return self._json({
                "hasUpdate": True,
                "version": "5000000921",
                "downloadUrl": f"http://{host}{OTA_PATH}",
                "critical": True,
            })
        if path == OTA_PATH and self.server.archive is not None:
            return self._archive(self.server.archive)
        self.send_error(404)

    def _json(self, body: dict) -> None:
        data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(data)

    def _archive(self, path: Path) -> None:
        size = path.stat().st_size
        start, end = 0, size - 1
        requested = self.headers.get("Range")
        if requested is not None:
            if not requested.startswith("bytes=") or "," in requested:
                return self._invalid_range(size)
            try:
                first, last = requested[6:].split("-", 1)
                if first:
                    start = int(first)
                    end = int(last) if last else size - 1
                elif last:
                    start = max(0, size - int(last))
                else:
                    return self._invalid_range(size)
            except ValueError:
                return self._invalid_range(size)
            if start < 0 or end < start or start >= size:
                return self._invalid_range(size)
            end = min(end, size - 1)
        length = end - start + 1
        self.send_response(206 if requested else 200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if requested:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with path.open("rb") as archive:
            archive.seek(start)
            remaining = length
            while remaining:
                chunk = archive.read(min(65536, remaining))
                if not chunk:
                    raise IOError("OTA-файл изменился во время передачи")
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def _invalid_range(self, size: int) -> None:
        self.send_response(416)
        self.send_header("Content-Range", f"bytes */{size}")
        self.send_header("Content-Length", "0")
        self.end_headers()

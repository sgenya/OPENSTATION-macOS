"""Short-lived HTTPS Quasar server; no-update mode is the default.

Certificate material is read from the hash-pinned official installer APK into
mode-0600 temporary files and removed on exit. No certificate key enters Git.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import ssl
import tempfile
import zlib
from threading import Timer
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from zipfile import ZipFile

import ota_archive
from ota_protocol import NO_ALLOW, NO_UPDATE, OTA_PATH, offer, suppress_update


APK_SHA256 = "ee5942f1272edde0ef629b52a89849ee3071340816391f39fb14bd1cf3caa0c7"
CERT_ENTRY = "assets/quasar/fullchain.pem"
KEY_ENTRY = "assets/quasar/quasar-all.key"


@contextmanager
def certificate_files(apk: Path):
    digest = hashlib.sha256()
    with apk.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != APK_SHA256:
        raise ValueError("Installer APK SHA-256 does not match release 2.0.10")
    with tempfile.TemporaryDirectory(prefix="openstation-tls-") as directory:
        with ZipFile(apk) as package:
            paths = []
            for name, suffix in ((CERT_ENTRY, "cert.pem"), (KEY_ENTRY, "key.pem")):
                content = package.read(name)
                target = Path(directory) / suffix
                descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, "wb") as output:
                    output.write(content)
                paths.append(target)
        yield tuple(paths)


class DiagnosticHandler(BaseHTTPRequestHandler):
    server: "DiagnosticServer"

    def log_message(self, *_: object) -> None:
        # Requests may include tokens, paths and device identifiers.
        pass

    def do_GET(self) -> None:
        self._reply()

    def do_HEAD(self) -> None:
        self._reply()

    def do_POST(self) -> None:
        self._reply()

    def _reply(self) -> None:
        if self.client_address[0] != self.server.allowed_client:
            return self._json(403, {"error": "forbidden"})
        host = self.headers.get("Host", "").split(":", 1)[0].lower().rstrip(".")
        if host != "quasar.yandex.net":
            return self._json(403, {"error": "forbidden"})
        path = urlsplit(self.path).path.lower()
        if "check_updates" in path:
            if self.server.archive is not None and not suppress_update(urlsplit(self.path).query):
                return self._json(200, offer(self.server.server_address[0], self.server.archive.crc32))
            return self._json(200, NO_UPDATE)
        if "allow_update" in path:
            if self.server.archive is not None and not suppress_update(urlsplit(self.path).query):
                return self._json(200, offer(self.server.server_address[0], self.server.archive.crc32))
            return self._json(200, NO_ALLOW)
        if path == OTA_PATH and self.server.archive is not None:
            return self._archive()
        if path == "/generate_204":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        return self._json(404, {"error": "not_found"})

    def _json(self, code: int, body: dict) -> None:
        data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _archive(self) -> None:
        archive = self.server.archive
        assert archive is not None
        size = archive.size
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
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command == "HEAD":
            return
        position = start
        while position <= end:
            chunk = os.pread(archive.file.fileno(), min(65536, end - position + 1), position)
            if not chunk:
                raise IOError("Verified OTA archive changed during transfer")
            self.wfile.write(chunk)
            position += len(chunk)

    def _invalid_range(self, size: int) -> None:
        self.send_response(416)
        self.send_header("Content-Range", f"bytes */{size}")
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()


class VerifiedArchive:
    """Serve a private verified copy so the source cannot change mid-transfer."""

    def __init__(self, path: Path):
        self.file = tempfile.TemporaryFile(mode="w+b")
        try:
            with path.open("rb") as source:
                before = os.fstat(source.fileno())
                if before.st_size != ota_archive.EXPECTED_SIZE:
                    raise ValueError("Official OTA archive size mismatch")
                digest = hashlib.sha256()
                checksum = 0
                while block := source.read(1024 * 1024):
                    self.file.write(block)
                    digest.update(block)
                    checksum = zlib.crc32(block, checksum)
                after = os.fstat(source.fileno())
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    raise ValueError("OTA archive changed during verification")
            if digest.hexdigest() != ota_archive.EXPECTED_SHA256:
                raise ValueError("Official OTA archive SHA-256 mismatch")
            self.file.flush()
            self.size = before.st_size
            self.crc32 = checksum & 0xFFFFFFFF
        except BaseException:
            self.file.close()
            raise

    def close(self) -> None:
        self.file.close()


class DiagnosticServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, listen_ip: str, client_ip: str, port: int, cert: Path, key: Path,
                 archive: Path | None = None):
        listen = ipaddress.IPv4Address(listen_ip)
        client = ipaddress.IPv4Address(client_ip)
        if listen.is_unspecified or listen.is_multicast or listen.is_reserved:
            raise ValueError("Use a specific local IPv4 listener")
        if not listen.is_loopback and (client == listen or not client.is_private):
            raise ValueError("LAN mode requires a distinct private client")
        if port != 0 and not 1024 <= port <= 65535:
            raise ValueError("A high unprivileged port is required")
        self.allowed_client = str(client)
        self.archive = VerifiedArchive(archive) if archive is not None else None
        try:
            super().__init__((str(listen), port), DiagnosticHandler)
        except BaseException:
            if self.archive is not None:
                self.archive.close()
            raise
        try:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(str(cert), str(key))
            self.socket = context.wrap_socket(self.socket, server_side=True)
        except BaseException:
            self.server_close()
            raise

    def server_close(self) -> None:
        super().server_close()
        if self.archive is not None:
            self.archive.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apk", type=Path, required=True)
    parser.add_argument("--listen", required=True)
    parser.add_argument("--client", required=True)
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--offer", action="store_true", help="offer only a verified official OTA archive")
    parser.add_argument("--archive", type=Path, help="official 5000000921.zip (required with --offer)")
    args = parser.parse_args(argv)
    if not 1 <= args.seconds <= 600 or not 1024 <= args.port <= 65535:
        parser.error("--seconds must be 1–600 and --port must be 1024–65535")
    if args.offer != (args.archive is not None):
        parser.error("--offer and --archive must be supplied together")
    with certificate_files(args.apk) as (cert, key):
        with DiagnosticServer(args.listen, args.client, args.port, cert, key,
                              archive=args.archive if args.offer else None) as server:
            timer = Timer(args.seconds, server.shutdown)
            timer.daemon = True
            timer.start()
            mode = "verified OTA offer" if args.offer else "no-update diagnostic"
            print(f"HTTPS {mode} on {args.listen}:{args.port} for {args.seconds} s", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                timer.cancel()


if __name__ == "__main__":
    main()

import hashlib
import http.client
from pathlib import Path
import ssl
import subprocess
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import ota_https_diagnostic as https
import ota_archive


class OtaHttpsDiagnosticTests(unittest.TestCase):
    def test_rejects_modified_apk_and_removes_extracted_key(self):
        with tempfile.TemporaryDirectory() as directory:
            apk = Path(directory) / "installer.apk"
            with ZipFile(apk, "w") as package:
                package.writestr(https.CERT_ENTRY, "certificate")
                package.writestr(https.KEY_ENTRY, "private key")
            with self.assertRaises(ValueError):
                with https.certificate_files(apk):
                    pass
            with patch.object(https, "APK_SHA256", hashlib.sha256(apk.read_bytes()).hexdigest()):
                with https.certificate_files(apk) as (cert, key):
                    self.assertEqual(key.stat().st_mode & 0o777, 0o600)
                    self.assertEqual(key.read_text(), "private key")
                self.assertFalse(cert.exists())
                self.assertFalse(key.exists())

    def test_https_returns_no_update_and_never_serves_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            cert, key = (Path(directory) / name for name in ("cert.pem", "key.pem"))
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                            "-keyout", str(key), "-out", str(cert), "-subj",
                            "/CN=quasar.yandex.net", "-days", "1"],
                           check=True, capture_output=True, timeout=15)
            with https.DiagnosticServer("127.0.0.1", "127.0.0.1", 0, cert, key) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    context = ssl._create_unverified_context()
                    for path, status, body in (
                        ("/check_updates?platform=yandexstation_2", 200, b'{"hasUpdate":false}'),
                        ("/allow_update", 200, b'{"allow":false}'),
                        ("/yandexstation_2/ota/5000000921.zip", 404, b'{"error":"not_found"}'),
                    ):
                        conn = http.client.HTTPSConnection("127.0.0.1", server.server_port,
                                                           context=context, timeout=3)
                        conn.request("GET", path, headers={"Host": "quasar.yandex.net"})
                        response = conn.getresponse()
                        self.assertEqual(response.status, status)
                        self.assertEqual(response.read(), body)
                        conn.close()
                finally:
                    server.shutdown()
                    thread.join()

    def test_verified_offer_has_apk_shape_and_serves_ranges(self):
        with tempfile.TemporaryDirectory() as directory:
            cert, key, archive = (Path(directory) / name for name in ("cert.pem", "key.pem", "5000000921.zip"))
            data = b"verified OTA fixture"
            archive.write_bytes(data)
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                            "-keyout", str(key), "-out", str(cert), "-subj",
                            "/CN=quasar.yandex.net", "-days", "1"],
                           check=True, capture_output=True, timeout=15)
            with patch.object(ota_archive, "EXPECTED_SIZE", len(data)), patch.object(
                ota_archive, "EXPECTED_SHA256", hashlib.sha256(data).hexdigest()
            ):
                with https.DiagnosticServer("127.0.0.1", "127.0.0.1", 0, cert, key, archive) as server:
                    thread = Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        context = ssl._create_unverified_context()

                        def request(path, headers=None):
                            conn = http.client.HTTPSConnection("127.0.0.1", server.server_port,
                                                               context=context, timeout=3)
                            conn.request("GET", path, headers={"Host": "quasar.yandex.net", **(headers or {})})
                            response = conn.getresponse()
                            result = response.status, dict(response.getheaders()), response.read()
                            conn.close()
                            return result

                        status, _, body = request("/check_updates?platform=yandexstation_2&version=5000001259")
                        self.assertEqual(status, 200)
                        self.assertIn(b'"hasUpdate":true', body)
                        self.assertIn(b'"fallbackIp":"127.0.0.1"', body)
                        _, _, body = request("/check_updates?platform=yandexstation_2&version=5000000921")
                        self.assertEqual(body, b'{"hasUpdate":false}')
                        status, headers, body = request("/yandexstation_2/ota/5000000921.zip",
                                                        {"Range": "bytes=2-5"})
                        self.assertEqual(status, 206)
                        self.assertEqual(headers["Content-Range"], f"bytes 2-5/{len(data)}")
                        self.assertEqual(body, data[2:6])
                        archive.write_bytes(b"changed")
                        _, _, body = request("/yandexstation_2/ota/5000000921.zip",
                                             {"Range": "bytes=0-3"})
                        self.assertEqual(body, data[:4])
                    finally:
                        server.shutdown()
                        thread.join()


if __name__ == "__main__":
    unittest.main()

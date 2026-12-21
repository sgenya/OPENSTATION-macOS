import hashlib
import http.client
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

import ota_archive
from ota_loopback import LoopbackOtaServer, OTA_PATH


class LoopbackOtaTests(unittest.TestCase):
    def test_denies_ota_without_verified_archive(self):
        with LoopbackOtaServer() as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
                connection.request("GET", "/check_updates")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read(), b'{"hasUpdate":false}')
                connection.request("GET", OTA_PATH)
                self.assertEqual(connection.getresponse().status, 404)
                connection.close()
            finally:
                server.shutdown()
                thread.join()

    def test_serves_ranges_only_from_verified_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "5000000921.zip"
            data = b"verified archive fixture"
            path.write_bytes(data)
            with patch.object(ota_archive, "EXPECTED_SIZE", len(data)), \
                 patch.object(ota_archive, "EXPECTED_SHA256", hashlib.sha256(data).hexdigest()):
                with LoopbackOtaServer(path) as server:
                    thread = Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
                        connection.request("GET", OTA_PATH, headers={"Range": "bytes=2-5"})
                        response = connection.getresponse()
                        self.assertEqual(response.status, 206)
                        self.assertEqual(response.getheader("Content-Range"), f"bytes 2-5/{len(data)}")
                        self.assertEqual(response.read(), data[2:6])
                        connection.request("GET", OTA_PATH, headers={"Range": "bytes=999-"})
                        self.assertEqual(connection.getresponse().status, 416)
                        connection.close()
                    finally:
                        server.shutdown()
                        thread.join()


if __name__ == "__main__":
    unittest.main()

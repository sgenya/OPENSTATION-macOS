import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bridge
import usb_identity
import ota_archive


class BridgeTests(unittest.TestCase):
    def test_capabilities_only_expose_read_only_operations(self):
        with patch("builtins.print") as output:
            self.assertEqual(bridge.main(["capabilities"]), 0)
        payload = json.loads(output.call_args.args[0])
        self.assertEqual(payload["operations"], ["capabilities", "inspect-rom", "inspect-ota", "probe-usb"])
        self.assertEqual(payload["device_compatibility"], "unknown")

    def test_inspect_rom_checks_hash_and_base_without_usb(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            payloads = {"vbmeta.img": b"vbmeta", "vendor.img": b"vendor", "system.img": b"system"}
            for name, data in payloads.items():
                (folder / name).write_bytes(data)
            manifest = {
                "device": "yandexstation_2",
                "baseSource": "YAOSX 1.99",
                "version": "test-version",
                "files": {
                    name.removesuffix(".img"): {
                        "fileName": name,
                        "size": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                    for name, data in payloads.items()
                },
            }
            (folder / "rom_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            engine = bridge.load_upstream_engine()
            expected = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in payloads.items()}
            with patch.object(bridge, "load_upstream_engine", return_value=engine), \
                 patch.object(engine, "ROM_FILES", expected), \
                 patch.object(engine, "PINNED_ROM_VERSION", "test-version"), \
                 patch.object(engine, "open_worldcup", side_effect=AssertionError("USB accessed")), \
                 patch.object(engine, "aml_bulkcmd", side_effect=AssertionError("USB command")):
                result = bridge.inspect_rom(folder)
                self.assertTrue(result["ok"])
                self.assertEqual(result["device_compatibility"], "unknown")
                (folder / "vendor.img").write_bytes(b"corrupt")
                with self.assertRaisesRegex(RuntimeError, "vendor.img"):
                    bridge.inspect_rom(folder)
                manifest["files"]["vendor"]["sha256"] = hashlib.sha256(b"corrupt").hexdigest()
                (folder / "rom_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "закреплёнными"):
                    bridge.inspect_rom(folder)

    def test_locked_bootrom_is_diagnostic_only(self):
        class FakeTransport:
            def identify_one(self):
                return bytes([3, 2, 0, 0, 1, 0, 0, 0])

        result = bridge.probe_usb(FakeTransport())
        identity = result["identity"]
        self.assertEqual(identity["mode"], "bootrom")
        self.assertTrue(identity["password_blocked"])
        self.assertFalse(identity["install_allowed"])
        self.assertEqual(result["device_compatibility"], "unknown")

    def test_unknown_password_flags_do_not_allow_install(self):
        engine = bridge.load_upstream_engine()
        identity = usb_identity.evaluate_identity(bytes([3, 2, 0, 0, 7, 0, 0, 0]), engine.classify_usb_id)
        self.assertEqual(identity["mode"], "unknown")
        self.assertFalse(identity["install_allowed"])

    def test_ota_archive_requires_pinned_size_and_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "5000000921.zip"
            archive.write_bytes(b"verified example")
            with patch.object(ota_archive, "EXPECTED_SIZE", archive.stat().st_size), \
                 patch.object(ota_archive, "EXPECTED_SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()):
                self.assertEqual(ota_archive.inspect(archive)["device_compatibility"], "unknown")
                archive.write_bytes(b"changed example!")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    ota_archive.inspect(archive)
                archive.write_bytes(b"short")
                with self.assertRaisesRegex(ValueError, "Размер OTA"):
                    ota_archive.inspect(archive)


if __name__ == "__main__":
    unittest.main()

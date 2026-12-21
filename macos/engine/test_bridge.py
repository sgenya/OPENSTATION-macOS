import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bridge


class BridgeTests(unittest.TestCase):
    def test_capabilities_only_expose_read_only_operations(self):
        with patch("builtins.print") as output:
            self.assertEqual(bridge.main(["capabilities"]), 0)
        payload = json.loads(output.call_args.args[0])
        self.assertEqual(payload["operations"], ["capabilities", "inspect-rom"])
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


if __name__ == "__main__":
    unittest.main()

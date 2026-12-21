#!/usr/bin/env python3
"""Read-only JSON bridge to the upstream OpenStation Python engine.

This process deliberately exposes no USB, ADB, download or flash command.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usb_identity
import ota_archive


def load_upstream_engine():
    if getattr(sys, "frozen", False):
        import flash_service
        return flash_service
    bundled = Path(__file__).with_name("flash_service.py")
    source = bundled if bundled.is_file() else Path(__file__).resolve().parents[2] / "service_flash" / "flash_service.py"
    spec = importlib.util.spec_from_file_location("openstation_flash_service_read_only", source)
    if spec is None or spec.loader is None:
        raise RuntimeError("Не найден Python-движок OpenStation")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def inspect_rom(folder: Path) -> dict:
    if not folder.is_dir():
        raise ValueError("Указанная папка ROM не существует")
    engine = load_upstream_engine()
    manifest_path = folder / "rom_manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError("Для проверки нужен rom_manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if manifest.get("version") != engine.PINNED_ROM_VERSION:
        raise RuntimeError("Версия ROM не совпадает с закреплённой версией движка")
    if engine._parse_rom_manifest_files(manifest) != engine.ROM_FILES:
        raise RuntimeError("ROM не совпадает с закреплёнными размерами и SHA-256 движка")
    engine.verify_rom(str(folder))
    engine.verify_base_compatibility(str(folder))
    return {
        "ok": True,
        "operation": "inspect-rom",
        "message": "ROM совпадает с закреплёнными размерами и SHA-256 движка. Совместимость с конкретной колонкой не установлена.",
        "device_compatibility": "unknown",
    }


def probe_usb(transport=None) -> dict:
    engine = load_upstream_engine()
    raw = (transport or usb_identity.LibUSBTransport()).identify_one()
    identity = usb_identity.evaluate_identity(raw, engine.classify_usb_id)
    return {
        "ok": True,
        "operation": "probe-usb",
        "identity": identity,
        "device_compatibility": "unknown",
        "message": "Identity прочитан без команд записи. Модель и совместимость прошивки не подтверждены.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OpenStation macOS read-only bridge")
    subparsers = parser.add_subparsers(dest="operation", required=True)
    subparsers.add_parser("capabilities")
    subparsers.add_parser("probe-usb")
    inspect = subparsers.add_parser("inspect-rom")
    inspect.add_argument("--rom-dir", required=True, type=Path)
    ota = subparsers.add_parser("inspect-ota")
    ota.add_argument("--file", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        if args.operation == "capabilities":
            engine = load_upstream_engine()
            result = {
                "ok": True,
                "operation": "capabilities",
                "protocol_version": 1,
                "operations": ["capabilities", "inspect-rom", "inspect-ota", "probe-usb"],
                "pinned_rom_version": engine.PINNED_ROM_VERSION,
                "device_compatibility": "unknown",
            }
        elif args.operation == "probe-usb":
            result = probe_usb()
        elif args.operation == "inspect-ota":
            result = ota_archive.inspect(args.file)
        else:
            result = inspect_rom(args.rom_dir)
        status = 0
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
        result = {"ok": False, "operation": args.operation, "message": str(error)}
        status = 1
    print(json.dumps(result, ensure_ascii=False))
    return status


if __name__ == "__main__":
    sys.exit(main())

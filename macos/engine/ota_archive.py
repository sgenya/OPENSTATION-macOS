"""Local verification of the official 0921 OTA archive; no network or device I/O."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path


# Extracted from OtaRepository in the official OpenStationInstaller-2.0.10.apk.
EXPECTED_SIZE = 883745882
EXPECTED_SHA256 = "8bb2df2f34ab09b81017b56c511e4fd32178cd30248f92a1c2fc0f389ae13eee"


def inspect(path: Path) -> dict:
    with path.open("rb") as archive:
        before = os.fstat(archive.fileno())
        if before.st_size != EXPECTED_SIZE:
            raise ValueError(f"Размер OTA не совпадает: {before.st_size} вместо {EXPECTED_SIZE} байт")
        digest = hashlib.sha256()
        while chunk := archive.read(1024 * 1024):
            digest.update(chunk)
        after = os.fstat(archive.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("OTA-файл изменился во время проверки")
    if digest.hexdigest() != EXPECTED_SHA256:
        raise ValueError("SHA-256 OTA не совпадает с официальным установщиком 2.0.10")
    return {
        "ok": True,
        "operation": "inspect-ota",
        "message": "Официальный OTA 5000000921 проверен по размеру и SHA-256. Совместимость с колонкой не установлена.",
        "device_compatibility": "unknown",
    }

"""Quasar OTA response shapes from OpenStationInstaller 2.0.10.

Pure data conversion. Importing this module never starts a server or offers OTA.
"""

from __future__ import annotations

from urllib.parse import parse_qs


PLATFORM = "yandexstation_2"
VERSION = "5000000921"
OTA_PATH = f"/{PLATFORM}/ota/{VERSION}.zip"
NO_UPDATE = {"hasUpdate": False}
NO_ALLOW = {"allow": False}


def versions_match(reported: str) -> bool:
    return (
        reported.startswith(VERSION)
        or VERSION.startswith(reported)
        or reported.startswith("3.367.25")
        or "3.367.25".startswith(reported)
        or VERSION in reported.split(".")
    )


def suppress_update(query: str) -> bool:
    params = parse_qs(query, keep_blank_values=True)
    platform = (params.get("platform") or params.get("device_type") or [""])[0]
    version = (params.get("version") or [""])[0]
    return bool((platform and platform != PLATFORM) or (version and versions_match(version)))


def offer(local_ip: str, crc32: int) -> dict:
    url = f"https://quasar.yandex.net{OTA_PATH}"
    return {
        "hasUpdate": True,
        "version": VERSION,
        "downloadUrl": url,
        "crc32": crc32 & 0xFFFFFFFF,
        "critical": True,
        "fallbackUrl": url,
        "fallbackIp": local_ip,
        "updateId": "150484",
    }

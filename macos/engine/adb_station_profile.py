"""Offline evaluation of the Android installer's ADB Station probe fields.

This module does not run ADB or touch a station. A matching generic profile
does not establish the exact SKU or authorize installation.
"""

from __future__ import annotations

import re


BUILD_0921 = "PPR1.180610.011.5000000921"
MAX_DEVICE = "yandexstation_2"
ALLOWED_FIELDS = frozenset({
    "AB_PLATFORM", "AB_DEVICE", "AB_BUILDNAME", "AB_BOARD", "AB_SDK",
    "AB_BUILD_ID", "AB_DISPLAY_ID", "AB_KERNEL", "AB_ARCH", "AB_BOOT", "AB_UID",
})


def parse(output: str) -> dict[str, str]:
    """Extract only known fields, excluding MAC and other identifiers."""
    values: dict[str, str] = {}
    for line in output.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key in ALLOWED_FIELDS:
            values[key] = value.strip()[:256]
    return values


def evaluate(values: dict[str, str]) -> dict:
    station_max = any(values.get(key) == MAX_DEVICE for key in
                      ("AB_PLATFORM", "AB_DEVICE", "AB_BUILDNAME"))
    build_0921 = any(values.get(key) == BUILD_0921 for key in
                     ("AB_BUILD_ID", "AB_DISPLAY_ID"))
    root = values.get("AB_UID") == "0"
    exploit_build = (
        values.get("AB_SDK") == "28"
        and build_0921
        and bool(re.fullmatch(r"4\.9\.113(?:[-+].*)?", values.get("AB_KERNEL", "")))
        and values.get("AB_ARCH") == "aarch64"
        and bool(values.get("AB_BOOT"))
    )
    blockers = []
    if not station_max:
        blockers.append("ADB profile does not identify yandexstation_2")
    if not build_0921:
        blockers.append("ADB build is not PPR1.180610.011.5000000921")
    if not root and not exploit_build:
        blockers.append("Neither root ADB nor APK exploit-build conditions are present")
    blockers.append("Exact YNDX-00053 SKU and hardware revision are not verified")
    return {
        "station_max": station_max,
        "build_0921": build_0921,
        "root_adb": root,
        "exploit_build": exploit_build,
        "exact_sku": "unknown",
        "install_allowed": False,
        "blockers": blockers,
    }

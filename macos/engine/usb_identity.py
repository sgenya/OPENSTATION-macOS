"""Explicit, read-only Amlogic Identify request through libusb 1.0.

No configuration, reset, interface claim, bulk transfer, or output request is used.
"""

from __future__ import annotations

import ctypes
import ctypes.util
from pathlib import Path
import sys


VENDOR_ID = 0x1B8E
PRODUCT_ID = 0xC003
IDENTIFY_REQUEST_TYPE = 0xC0  # Device-to-host, vendor, device
IDENTIFY_REQUEST = 0x20
IDENTIFY_LENGTH = 8


class DeviceDescriptor(ctypes.Structure):
    _fields_ = [
        ("bLength", ctypes.c_uint8),
        ("bDescriptorType", ctypes.c_uint8),
        ("bcdUSB", ctypes.c_uint16),
        ("bDeviceClass", ctypes.c_uint8),
        ("bDeviceSubClass", ctypes.c_uint8),
        ("bDeviceProtocol", ctypes.c_uint8),
        ("bMaxPacketSize0", ctypes.c_uint8),
        ("idVendor", ctypes.c_uint16),
        ("idProduct", ctypes.c_uint16),
        ("bcdDevice", ctypes.c_uint16),
        ("iManufacturer", ctypes.c_uint8),
        ("iProduct", ctypes.c_uint8),
        ("iSerialNumber", ctypes.c_uint8),
        ("bNumConfigurations", ctypes.c_uint8),
    ]


def load_libusb():
    bundled = Path(__file__).resolve().parents[2] / "Frameworks" / "libusb-1.0.dylib"
    frozen_bundle = Path(sys.executable).resolve().parents[2] / "Frameworks" / "libusb-1.0.dylib"
    candidates = [
        str(frozen_bundle) if getattr(sys, "frozen", False) else None,
        str(bundled),
        ctypes.util.find_library("usb-1.0"),
        "/opt/homebrew/opt/libusb/lib/libusb-1.0.dylib",
        "/usr/local/opt/libusb/lib/libusb-1.0.dylib",
    ]
    for candidate in candidates:
        if candidate and (not candidate.startswith("/") or Path(candidate).is_file()):
            try:
                return ctypes.CDLL(candidate)
            except OSError:
                continue
    raise RuntimeError("libusb 1.0 не найден; диагностика Identity недоступна")


class LibUSBTransport:
    def __init__(self, library=None):
        self.library = library or load_libusb()
        library = self.library
        library.libusb_init.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
        library.libusb_init.restype = ctypes.c_int
        library.libusb_exit.argtypes = [ctypes.c_void_p]
        library.libusb_exit.restype = None
        library.libusb_get_device_list.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))]
        library.libusb_get_device_list.restype = ctypes.c_ssize_t
        library.libusb_free_device_list.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_int]
        library.libusb_free_device_list.restype = None
        library.libusb_get_device_descriptor.argtypes = [ctypes.c_void_p, ctypes.POINTER(DeviceDescriptor)]
        library.libusb_get_device_descriptor.restype = ctypes.c_int
        library.libusb_open.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        library.libusb_open.restype = ctypes.c_int
        library.libusb_close.argtypes = [ctypes.c_void_p]
        library.libusb_close.restype = None
        library.libusb_control_transfer.argtypes = [
            ctypes.c_void_p, ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint16,
            ctypes.c_uint16, ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint16, ctypes.c_uint,
        ]
        library.libusb_control_transfer.restype = ctypes.c_int

    def identify_one(self) -> bytes:
        library = self.library
        context = ctypes.c_void_p()
        result = library.libusb_init(ctypes.byref(context))
        if result != 0:
            raise RuntimeError(f"libusb init: код {result}")
        try:
            devices = ctypes.POINTER(ctypes.c_void_p)()
            count = library.libusb_get_device_list(context, ctypes.byref(devices))
            if count < 0:
                raise RuntimeError(f"libusb enumeration: код {count}")
            try:
                matches = []
                for index in range(count):
                    descriptor = DeviceDescriptor()
                    if library.libusb_get_device_descriptor(devices[index], ctypes.byref(descriptor)) == 0:
                        if descriptor.idVendor == VENDOR_ID and descriptor.idProduct == PRODUCT_ID:
                            matches.append(devices[index])
                if len(matches) != 1:
                    raise RuntimeError(f"Ожидалось одно устройство 1B8E:C003, найдено: {len(matches)}")
                handle = ctypes.c_void_p()
                result = library.libusb_open(matches[0], ctypes.byref(handle))
                if result != 0:
                    raise RuntimeError(f"Не удалось открыть USB-устройство: код libusb {result}")
            finally:
                library.libusb_free_device_list(devices, 1)
            try:
                buffer = (ctypes.c_uint8 * IDENTIFY_LENGTH)()
                read = library.libusb_control_transfer(
                    handle, IDENTIFY_REQUEST_TYPE, IDENTIFY_REQUEST, 0, 0,
                    buffer, IDENTIFY_LENGTH, 3000,
                )
                if read != IDENTIFY_LENGTH:
                    raise RuntimeError(f"Identity: получено {read} из {IDENTIFY_LENGTH} байт")
                return bytes(buffer)
            finally:
                library.libusb_close(handle)
        finally:
            library.libusb_exit(context)


def evaluate_identity(raw: bytes, classifier) -> dict:
    if len(raw) != IDENTIFY_LENGTH:
        raise ValueError("Некорректная длина ответа Identity")
    info = classifier(raw)
    if info["mode"] not in ("bootrom", "uboot") or info.get("password_invalid"):
        mode = "unknown"
    else:
        mode = info["mode"]
    return {
        "mode": mode,
        "rom": list(info["rom"]),
        "stage": list(info["stage"]),
        "need_password": info["need_password"],
        "password_ok": info["password_ok"],
        "password_blocked": info["password_blocked"],
        "install_allowed": False,
        "reason": "Модель, ревизия и заводская сборка не подтверждены",
    }

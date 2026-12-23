"""Type text into whichever window has focus, without touching the clipboard."""
import ctypes
import sys
from ctypes import wintypes


class _KeyInput(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    # The real struct is a union whose largest member (mouse) is 8 bytes longer.
    _fields_ = [("type", wintypes.DWORD), ("key", _KeyInput), ("_pad", ctypes.c_ubyte * 8)]


def available() -> bool:
    return sys.platform == "win32"


def type_text(text: str) -> bool:
    """False when Windows refused, e.g. the focused window runs as administrator."""
    raw   = text.encode("utf-16-le")
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    keys  = (_Input * (2 * len(units)))()
    for i, unit in enumerate(units):
        for up in (0, 1):
            keys[2 * i + up].type = 1                                   # keyboard
            keys[2 * i + up].key  = _KeyInput(0, unit, 0x0004 | up * 0x0002, 0, 0)   # unicode, key-up
    return ctypes.windll.user32.SendInput(len(keys), keys, ctypes.sizeof(_Input)) == len(keys)

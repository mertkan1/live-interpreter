"""Small COM helpers, so Windows audio interfaces work without an extra package."""
from __future__ import annotations

import ctypes
import uuid
from ctypes import POINTER, byref, c_long, c_void_p

ole = ctypes.OleDLL("ole32")
ole.CoTaskMemFree.argtypes, ole.CoTaskMemFree.restype = [c_void_p], None


def guid(s: str):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(s).bytes_le)


def call(obj, index: int, *args, types=()) -> int:
    """Call the method at this vtable index and return its HRESULT."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(table[index])(obj, *args)


def release(obj) -> None:
    if obj:
        call(obj, 2)


def create(clsid: str, iid: str) -> c_void_p:
    p = c_void_p()
    ole.CoCreateInstance(byref(guid(clsid)), None, 23, byref(guid(iid)), byref(p))
    return p


class ComScope:
    def __enter__(self):
        # A negative result means the thread is already initialised in another mode, which is fine.
        self._opened = ctypes.WinDLL("ole32").CoInitializeEx(None, 0) in (0, 1)

    def __exit__(self, *a):
        if self._opened:
            ole.CoUninitialize()

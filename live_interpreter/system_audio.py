"""Hears everything the computer plays, except this app.

Ordinary loopback would also catch the translated voice we play into the same headphones, and
the model then cuts its own translation short. Windows process loopback can leave us out.
Needs Windows 10 build 20348 or Windows 11.
"""
from __future__ import annotations

import ctypes
import os
import threading
import time
from collections.abc import Callable
from ctypes import POINTER, Structure, byref, c_int, c_int64, c_long, c_ubyte, c_uint32, c_uint64, c_ushort, c_void_p

import numpy as np

from live_interpreter.com import ComScope, call, guid, release

_AUDIO_CLIENT = "1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"
_CAPTURE_CLIENT = "C8ADBD64-E71E-48a0-A4DE-185C395CD317"
_LOOPBACK, _AUTOCONVERT, _GOOD_RESAMPLER = 0x00020000, 0x80000000, 0x08000000
_SILENT = 0x2


class _LoopbackParams(Structure):
    _fields_ = [("type", c_uint32), ("process", c_uint32), ("mode", c_uint32)]


class _BlobVariant(Structure):
    _fields_ = [("vt", c_ushort), ("reserved", c_ushort * 3), ("size", c_uint32), ("data", c_void_p)]


class _WaveFormat(Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", c_ushort), ("channels", c_ushort), ("rate", c_uint32), ("bytes_per_second", c_uint32),
                ("align", c_ushort), ("bits", c_ushort), ("extra", c_ushort)]


_QUERY = ctypes.WINFUNCTYPE(c_long, c_void_p, POINTER(c_ubyte * 16), POINTER(c_void_p))
_COUNT = ctypes.WINFUNCTYPE(c_uint32, c_void_p)
_DONE = ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p)


class _ActivationHandler:
    """IActivateAudioInterfaceCompletionHandler that only signals 'done'."""

    _ACCEPTS = {bytes(guid(g)) for g in (
        "00000000-0000-0000-C000-000000000046",  # IUnknown
        "41D949AB-9862-444A-80F6-C261334DA5EB",  # the handler itself
        "94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90",  # IAgileObject
    )}

    def __init__(self) -> None:
        self.done = threading.Event()

        def query(this, iid, out):
            if bytes(iid.contents) in self._ACCEPTS:
                out[0] = this
                return 0
            out[0] = None
            return -2147467262  # E_NOINTERFACE

        def completed(this, operation):
            self.done.set()
            return 0

        # Python owns the lifetime, so the reference count is constant.
        self._methods = (_QUERY(query), _COUNT(lambda t: 2), _COUNT(lambda t: 1), _DONE(completed))
        self._table = (c_void_p * 4)(*(ctypes.cast(m, c_void_p).value for m in self._methods))
        self._object = c_void_p(ctypes.addressof(self._table))
        self.address = ctypes.addressof(self._object)


def _check(hr: int, what: str) -> None:
    if hr < 0:
        raise OSError(f"{what} (0x{hr & 0xFFFFFFFF:08X})")


class SystemAudio:
    def __init__(self, rate: int, block: int, on_audio: Callable[[np.ndarray], None], on_error: Callable[[str], None]) -> None:
        self.rate, self.block, self.on_audio, self.on_error = rate, block, on_audio, on_error
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1.5)

    def _run(self) -> None:
        try:
            with ComScope():
                self._capture()
        except Exception as exc:
            self.on_error(str(exc))

    def _open_client(self) -> c_void_p:
        params = _LoopbackParams(1, os.getpid(), 1)  # process loopback, exclude our process tree
        blob = _BlobVariant(65, (0, 0, 0), ctypes.sizeof(params), ctypes.addressof(params))
        self._handler, operation = _ActivationHandler(), c_void_p()
        _check(ctypes.WinDLL("Mmdevapi").ActivateAudioInterfaceAsync(
            ctypes.c_wchar_p("VAD\\Process_Loopback"), byref(guid(_AUDIO_CLIENT)), byref(blob),
            c_void_p(self._handler.address), byref(operation)), "ActivateAudioInterfaceAsync")
        try:
            if not self._handler.done.wait(5):
                raise OSError("Windows did not answer the loopback request")
            result, client = c_long(), c_void_p()
            _check(call(operation, 3, byref(result), byref(client), types=(POINTER(c_long), POINTER(c_void_p))),
                   "GetActivateResult")
            _check(result.value, "Process loopback")
            return client
        finally:
            release(operation)

    def _capture(self) -> None:
        client, reader = self._open_client(), c_void_p()
        try:
            fmt = _WaveFormat(1, 1, self.rate, self.rate * 2, 2, 16, 0)
            _check(call(client, 3, 0, _LOOPBACK | _AUTOCONVERT | _GOOD_RESAMPLER, 5_000_000, 0, byref(fmt), None,
                        types=(c_int, c_uint32, c_int64, c_int64, POINTER(_WaveFormat), c_void_p)), "Initialize")
            _check(call(client, 14, byref(guid(_CAPTURE_CLIENT)), byref(reader), types=(c_void_p, POINTER(c_void_p))),
                   "GetService")
            _check(call(client, 10), "Start")
            pending = bytearray()
            while not self._stop.is_set():
                chunk = self._read(reader)
                if chunk is None:
                    time.sleep(0.01)
                    continue
                pending += chunk
                while len(pending) >= self.block * 2:
                    pcm = np.frombuffer(bytes(pending[: self.block * 2]), "<i2")
                    del pending[: self.block * 2]
                    self.on_audio(pcm.astype(np.float32) / 32768)
            call(client, 11)
        finally:
            release(reader)
            release(client)

    @staticmethod
    def _read(reader) -> bytes | None:
        frames = c_uint32()
        _check(call(reader, 5, byref(frames), types=(POINTER(c_uint32),)), "GetNextPacketSize")
        if not frames.value:
            return None
        data, flags, position, clock = c_void_p(), c_uint32(), c_uint64(), c_uint64()
        _check(call(reader, 3, byref(data), byref(frames), byref(flags), byref(position), byref(clock),
                    types=(POINTER(c_void_p), POINTER(c_uint32), POINTER(c_uint32), POINTER(c_uint64), POINTER(c_uint64))),
               "GetBuffer")
        size = frames.value * 2
        chunk = bytes(size) if flags.value & _SILENT or not data.value else ctypes.string_at(data, size)
        call(reader, 4, frames.value, types=(c_uint32,))
        return chunk

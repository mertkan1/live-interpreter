"""The macOS side: virtual cable, permissions, and hearing what the computer plays.

ScreenCaptureKit can leave this app's own sound out, which is the reason to use it: otherwise the
translated voice would be heard and translated again. Needs macOS 13. macOS files this under
"Screen & System Audio Recording"; the picture is requested at 2x2 pixels and thrown away.
"""
from __future__ import annotations

import ctypes
import hashlib
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import objc
import sounddevice as sd

from live_interpreter.cable import Cable

# Both are one device with an input and an output side, so both sides carry the same name.
CABLES = ("VB-Cable", "BlackHole")

# VB-CABLE comes from its maker's own server. The checksum is of the file served on 2026-12-31.
VB_CABLE = "https://download.vb-audio.com/Download_MAC/VBCable_MACDriver_Pack108.zip"
VB_CABLE_SHA256 = "e46b41c6876995403cb1da37d7c0d566f59edd83aa9fcbcdc3a205eb0b6e05c7"
# macOS shows its own password window; the password never passes through this app.
ASK_ADMIN = """on run argv
    do shell script "/usr/sbin/installer -pkg " & quoted form of (item 1 of argv) & " -target / && /usr/bin/killall coreaudiod" with administrator privileges
end run"""


def is_cable(name: str) -> bool:
    return any(k.lower() in name.lower() for k in CABLES)


def find_cable() -> Cable | None:
    found = [Cable(i, d["name"]) for i, d in enumerate(sd.query_devices())
             if d["max_output_channels"] > 0 and is_cable(d["name"])]
    return min(found, key=lambda c: "vb-cable" not in c.microphone.lower(), default=None)


def refresh_devices() -> None:
    """PortAudio lists devices once, at start. Only call this while no stream is open."""
    sd._terminate()
    sd._initialize()


def _as_admin(package: str) -> subprocess.CompletedProcess:
    return subprocess.run(["/usr/bin/osascript", "-e", ASK_ADMIN, package], capture_output=True, text=True)


class _Property(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


class DefaultDevices:
    """Remembers the system's microphone and speaker, because macOS may switch both to a new cable."""

    def __init__(self) -> None:
        self._audio = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
        # Device numbers change when the sound service restarts; the unique ID does not.
        self._before = {kind: self._get(self._get(1, kind), "uid ", ctypes.c_void_p) for kind in ("dIn ", "dOut", "sOut")}

    @staticmethod
    def _property(name: str):
        return ctypes.byref(_Property(int.from_bytes(name.encode(), "big"), int.from_bytes(b"glob", "big"), 0))

    def _get(self, thing: int, name: str, kind=ctypes.c_uint32, about=None):
        value, size = kind(), ctypes.c_uint32(ctypes.sizeof(kind))
        about_size = ctypes.sizeof(about) if about is not None else 0
        self._audio.AudioObjectGetPropertyData(
            ctypes.c_uint32(thing), self._property(name), ctypes.c_uint32(about_size),
            ctypes.byref(about) if about is not None else None, ctypes.byref(size), ctypes.byref(value))
        return value.value or 0

    def restore(self) -> None:
        for kind, uid in self._before.items():
            old = self._get(1, "uidd", about=ctypes.c_void_p(uid)) if uid else 0
            if old and self._get(1, kind) != old:
                self._audio.AudioObjectSetPropertyData(
                    ctypes.c_uint32(1), self._property(kind), ctypes.c_uint32(0), None, ctypes.c_uint32(4),
                    ctypes.byref(ctypes.c_uint32(old)))


def _package_from(image: Path, folder: Path) -> Path:
    """Copy the installer package out of a disk image."""
    mounted = folder / "mounted"
    mounted.mkdir()
    subprocess.run(["/usr/bin/hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", mounted, image],
                   check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    try:
        found = next(p for p in sorted(mounted.rglob("*.pkg")) if not p.name.startswith("."))
        subprocess.run(["/usr/bin/ditto", found, folder / "cable.pkg"], check=True)
    finally:
        subprocess.run(["/usr/bin/hdiutil", "detach", "-force", mounted], stdout=subprocess.DEVNULL)
    return folder / "cable.pkg"


def install_cable(as_admin=_as_admin) -> tuple[str, str]:
    """Download and install VB-CABLE. Returns (status code, detail)."""
    refresh_devices()
    if find_cable():  # installed by hand while the app was open
        return "cable_installed", ""
    try:
        with tempfile.TemporaryDirectory() as folder:  # readable by this user only
            archive, unpacked = Path(folder, "cable.zip"), Path(folder, "cable")
            subprocess.run(["/usr/bin/curl", "-fsSL", "--max-time", "120", "-o", archive, VB_CABLE], check=True)
            if hashlib.sha256(archive.read_bytes()).hexdigest() != VB_CABLE_SHA256:
                return "cable_failed", "checksum"
            subprocess.run(["/usr/bin/ditto", "-xk", archive, unpacked], check=True)
            package = _package_from(max(unpacked.rglob("*.dmg")), Path(folder))  # two versions inside, take the newer
            defaults = DefaultDevices()
            result = as_admin(str(package))
    except (OSError, ValueError, subprocess.CalledProcessError, StopIteration) as exc:
        return "cable_failed", type(exc).__name__
    if result.returncode:
        return ("cable_cancelled", "") if "-128" in result.stderr else ("cable_failed", result.stderr.strip()[-120:])
    for _ in range(15):  # the sound service needs a moment to come back
        time.sleep(1)
        refresh_devices()
        if find_cable():
            for _ in range(3):  # the switch can come a moment after the cable
                defaults.restore()
                time.sleep(1)
            refresh_devices()
            return "cable_installed", ""
    return "cable_restart", ""


def show() -> str | None:
    return None  # nothing is hidden on a Mac


def hide() -> None:
    pass


def microphone_allowed() -> bool:
    """Ask once. A refused microphone does not fail on a Mac, it only delivers silence."""
    import AVFoundation as av

    state = av.AVCaptureDevice.authorizationStatusForMediaType_(av.AVMediaTypeAudio)
    if state == av.AVAuthorizationStatusNotDetermined:
        answered, answer = threading.Event(), []
        av.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
            av.AVMediaTypeAudio, lambda ok: (answer.append(ok), answered.set()))
        answered.wait(60)
        return bool(answer and answer[0])
    return state == av.AVAuthorizationStatusAuthorized


def _wait(start, what: str):
    """Run a call that answers through a completion handler, and return its answer."""
    done, answer = threading.Event(), []

    def handler(*args):
        answer.extend(args)
        done.set()

    start(handler)
    if not done.wait(10):
        raise OSError(f"{what}: macOS did not answer")
    if answer[-1] is not None:  # the last argument is always the error
        raise OSError(f"{what}: {answer[-1].localizedDescription()}")
    return answer[0]


_output_class = None


def _make_output(on_bytes, on_error):
    """The Objective-C object that receives the sound. Its class may be registered only once."""
    global _output_class
    if _output_class is None:
        import CoreMedia
        import ScreenCaptureKit as sck
        from Foundation import NSObject

        class LiveInterpreterOutput(
            NSObject, protocols=[objc.protocolNamed("SCStreamOutput"), objc.protocolNamed("SCStreamDelegate")]
        ):
            def stream_didOutputSampleBuffer_ofType_(self, stream, sample, kind):
                if kind != sck.SCStreamOutputTypeAudio:
                    return
                block = CoreMedia.CMSampleBufferGetDataBuffer(sample)
                if block is None:
                    return
                size = CoreMedia.CMBlockBufferGetDataLength(block)
                error, data = CoreMedia.CMBlockBufferCopyDataBytes(block, 0, size, None)
                if error == 0:
                    self.on_bytes(bytes(data))

            def stream_didStopWithError_(self, stream, error):
                self.on_error(str(error.localizedDescription()))

        _output_class = LiveInterpreterOutput
    output = _output_class.alloc().init()
    output.on_bytes, output.on_error = on_bytes, on_error
    return output


class SystemAudio:
    def __init__(self, rate: int, block: int, on_audio: Callable[[np.ndarray], None], on_error: Callable[[str], None]) -> None:
        self.rate, self.block, self.on_audio, self.on_error = rate, block, on_audio, on_error
        self._pending = bytearray()
        self._stream = self._output = None

    def start(self) -> None:
        """Raises PermissionError when macOS does not let us listen."""
        import Quartz
        import ScreenCaptureKit as sck

        if not Quartz.CGPreflightScreenCaptureAccess() and not Quartz.CGRequestScreenCaptureAccess():
            raise PermissionError
        content = _wait(sck.SCShareableContent.getShareableContentWithCompletionHandler_, "Screen list")
        if not content.displays():
            raise OSError("no display")
        everything = sck.SCContentFilter.alloc().initWithDisplay_excludingWindows_(content.displays()[0], [])
        config = sck.SCStreamConfiguration.alloc().init()
        config.setCapturesAudio_(True)
        config.setExcludesCurrentProcessAudio_(True)
        config.setSampleRate_(self.rate)
        config.setChannelCount_(1)
        config.setWidth_(2)
        config.setHeight_(2)
        self._output = _make_output(self._received, self.on_error)
        self._stream = sck.SCStream.alloc().initWithFilter_configuration_delegate_(everything, config, self._output)
        added, error = self._stream.addStreamOutput_type_sampleHandlerQueue_error_(
            self._output, sck.SCStreamOutputTypeAudio, None, None)
        if not added:
            raise OSError(f"System audio: {error.localizedDescription()}")
        _wait(self._stream.startCaptureWithCompletionHandler_, "System audio")

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stopCaptureWithCompletionHandler_(lambda error: None)
            self._stream = None

    def _received(self, data: bytes) -> None:  # 32-bit float, mono, at the rate we asked for
        self._pending += data
        size = self.block * 4
        while len(self._pending) >= size:
            audio = np.frombuffer(bytes(self._pending[:size]), "<f4").copy()
            del self._pending[:size]
            self.on_audio(audio)

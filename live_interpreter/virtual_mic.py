"""Where the translated voice goes, so that a meeting app can pick it as a microphone.

Two kinds of virtual cable are supported:

* ASUS "Sonic Studio Virtual Mixer", which ships with many ASUS boards. Its microphone is
  hidden in Windows. We show it only while the interpreter runs, because Windows makes a newly
  shown device the default microphone, and that would mute the user in their next meeting.
* VB-CABLE, a free virtual cable (https://vb-audio.com/Cable/). It is always visible.
"""
from __future__ import annotations

import ctypes
import time
import winreg
from ctypes import POINTER, byref, c_int, c_void_p, c_wchar_p
from dataclasses import dataclass

import sounddevice as sd

from live_interpreter.com import ComScope, call, create, ole, release

SONIC = "Sonic Studio Virtual Mixer"
_CAPTURE_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Capture"
_DEVICE_NAME = "{b3f8fa53-0004-438e-9003-51a46e139bfc},6"
_HIDDEN = 0x10000000
_ROLES = (0, 1, 2)
_SET_DEFAULT, _SET_VISIBILITY = 13, 14


@dataclass(frozen=True)
class Cable:
    output: int  # sounddevice index we play into
    microphone: str  # what the user picks in Teams, Zoom, ...
    hidden: bool = False  # must be shown while running


def find_cable() -> Cable | None:
    vb = None
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] <= 0:
            continue
        if "SONICSTUDIOVAD" in d["name"]:
            return Cable(i, SONIC, hidden=True)
        if vb is None and "CABLE Input" in d["name"] and _is_directsound(d):
            vb = Cable(i, "CABLE Output")
    return vb


def is_cable(name: str) -> bool:
    return any(k in name for k in ("Sonic Studio", "SONICSTUDIOVAD", "CABLE Input", "CABLE Output"))


def _is_directsound(device) -> bool:
    return sd.query_hostapis(device["hostapi"])["name"] == "Windows DirectSound"


def _default_mic(role: int) -> str | None:
    enumerator = create("BCDE0395-E52F-467C-8E3D-C4579291692E", "A95664D2-9614-4F35-A746-DE8DB63617E6")
    device, text = c_void_p(), c_void_p()
    try:
        if call(enumerator, 4, 1, role, byref(device), types=(c_int, c_int, POINTER(c_void_p))) != 0:
            return None
        call(device, 5, byref(text), types=(POINTER(c_void_p),))
        value = ctypes.wstring_at(text)
        ole.CoTaskMemFree(text)
        release(device)
        return value
    finally:
        release(enumerator)


def _policy(index: int, device_id: str, value: int) -> int:
    policy = create("870af99c-171d-4f9e-af0d-e63df40c2bc9", "f8679f50-850a-41cf-9c72-430f290290c8")
    try:
        return call(policy, index, device_id, value, types=(c_wchar_p, c_int))
    finally:
        release(policy)


def _find_sonic() -> tuple[str, bool] | None:
    """(device id, visible now)"""
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _CAPTURE_KEY) as root:
        for i in range(winreg.QueryInfoKey(root)[0]):
            name = winreg.EnumKey(root, i)
            try:
                with winreg.OpenKey(root, name + r"\Properties") as key:
                    if winreg.QueryValueEx(key, _DEVICE_NAME)[0] != SONIC:
                        continue
                with winreg.OpenKey(root, name) as key:
                    state = winreg.QueryValueEx(key, "DeviceState")[0]
                return "{0.0.1.00000000}." + name, not state & _HIDDEN
            except OSError:
                continue
    return None


def default_mics() -> list[str | None]:
    with ComScope():
        return [_default_mic(r) for r in _ROLES]


def show() -> str | None:
    """Show the Sonic Studio microphone and keep the user's default one. Returns an error code or None."""
    found = _find_sonic()
    if found is None:
        return "no_cable"
    device_id, visible = found
    if visible:
        return None
    with ComScope():
        before = [_default_mic(r) for r in _ROLES]
        if _policy(_SET_VISIBILITY, device_id, 1) != 0:
            return "cable_blocked"
        # Windows can switch the default a moment later, so watch it for one second.
        end = time.monotonic() + 1.0
        while time.monotonic() < end:
            for role, old in zip(_ROLES, before):
                if old and _default_mic(role) != old:
                    _policy(_SET_DEFAULT, old, role)
            time.sleep(0.1)
        if [_default_mic(r) for r in _ROLES] != before:
            _policy(_SET_VISIBILITY, device_id, 0)
            return "cable_took_default"
    return None


def hide() -> None:
    found = _find_sonic()
    if found and found[1]:
        with ComScope():
            _policy(_SET_VISIBILITY, found[0], 0)

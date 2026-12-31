"""Real sound through real macOS devices; only Google is replaced. Needs VB-Cable and BlackHole 2ch.

python -m tests.mac_audio_check speak    microphone (BlackHole) -> app -> VB-Cable
python -m tests.mac_audio_check listen   another program's sound -> app, without the app's own sound
"""
import subprocess
import sys
import time

import numpy as np
import sounddevice as sd

from live_interpreter import engine as e
from live_interpreter import mac
from tests.test_engine import FakeClient, FakeSession, message

THEM, OURS = 440, 1000
PLAYER = ("import sys,numpy as np,sounddevice as sd;"
          "t=np.arange(48000*20)/48000;"
          "sd.play(.4*np.sin(2*np.pi*float(sys.argv[1])*t).astype('f4'),48000,"
          "device=int(sys.argv[2]) if len(sys.argv)>2 else None,blocking=True)")


def tone(frequency, seconds, rate):
    return (0.4 * np.sin(2 * np.pi * frequency * np.arange(int(rate * seconds)) / rate)).astype(np.float32)


def strength(audio, frequency, rate):
    audio = np.asarray(audio, np.float64).ravel()
    return 2 * abs(np.mean(audio * np.exp(-2j * np.pi * frequency * np.arange(len(audio)) / rate)))


def device(name, kind):
    return next(i for i, d in enumerate(sd.query_devices()) if name in d["name"] and d[f"max_{kind}_channels"])


def sent(session):
    return np.concatenate([np.frombuffer(b.data, "<i2") for b in session.received[5:]]) / 32768


def speak():
    cable = mac.find_cable()
    assert cable and "VB-Cable" in cable.microphone, cable
    voice = (tone(OURS, 8, e.OUT_RATE) * 32767).astype("<i2").tobytes()
    session, codes = FakeSession([message(voice, "Merhaba", "Hello")]), []
    player = subprocess.Popen([sys.executable, "-c", PLAYER, str(THEM), str(device("BlackHole", "output"))])
    it = e.Interpreter("k", "en", device("BlackHole", "input"), client=FakeClient(session),
                       status=lambda c, d: codes.append((c, d)))
    try:
        it.start()
        time.sleep(4)
        heard = sd.rec(48000, 48000, 1, device=device("VB-Cable", "input"), blocking=True)
    finally:
        it.stop()
        player.kill()
    print("status", codes)
    print("meeting hears translation", strength(heard, OURS, 48000), "own voice", strength(heard, THEM, 48000))
    print("Google gets my voice", strength(sent(session), THEM, e.IN_RATE), "blocks", len(session.received))
    assert strength(heard, OURS, 48000) > 0.2 and strength(heard, THEM, 48000) < 0.02
    assert strength(sent(session), THEM, e.IN_RATE) > 0.1


def listen():
    voice = (tone(OURS, 8, e.OUT_RATE) * 32767).astype("<i2").tobytes()
    session, codes = FakeSession([message(voice, "Hello", "Merhaba")]), []
    player = subprocess.Popen([sys.executable, "-c", PLAYER, str(THEM)])
    it = e.Listener("k", "tr", aloud=True, client=FakeClient(session), status=lambda c, d: codes.append((c, d)))
    try:
        it.start()
        time.sleep(6)
        queued = it.playback.seconds
    finally:
        it.stop()
        player.kill()
    print("status", codes, "queued", queued)
    them, ours = (strength(sent(session), f, e.IN_RATE) for f in (THEM, OURS))
    print("other program", them, "this app", ours, "blocks", len(session.received))
    assert them > 0.05 and ours < them / 50


if __name__ == "__main__":
    print([(d["name"], d["max_input_channels"], d["max_output_channels"]) for d in sd.query_devices()])
    {"speak": speak, "listen": listen}[sys.argv[1]]()
    print("OK")

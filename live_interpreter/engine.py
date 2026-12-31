"""Microphone -> Gemini Live Translate -> virtual microphone, and the other way round.

No Qt in here. The window only receives callbacks: status(code, detail), text(who, chunk), stopped().
"""
from __future__ import annotations

import asyncio
import re
import sys
import threading
import time
from collections import deque
from collections.abc import Callable

import numpy as np
import sounddevice as sd

MAC = sys.platform == "darwin"
if MAC:
    from live_interpreter import mac as virtual_mic
    from live_interpreter.mac import SystemAudio
else:
    from live_interpreter import virtual_mic
    from live_interpreter.system_audio import SystemAudio

MODEL = "gemini-4-live-translate"
IN_RATE = 16000
OUT_RATE = 24000
CARD_RATE = 48000
BLOCK = IN_RATE // 10  # the API asks for 100 ms chunks

# Free tier of this model on 2026-12-31: 20,000 input tokens a minute, no daily request limit.
# Yours is shown at LIMIT_PAGE. The gauge in the window divides by this number.
TOKENS_PER_MINUTE = 20_000
LIMIT_PAGE = "https://aistudio.google.com/rate-limit"

RENEW_AFTER = 50 * 60  # Google ends a session at 60 minutes; renew in the first pause after 50
PAUSE = 2.0
LOUD = 0.015

TRANSLATE, OWN_VOICE, MUTED = "translate", "own_voice", "muted"


class Usage:
    """Tokens Google counted in the last minute. Both directions share one limit."""

    def __init__(self) -> None:
        self._log: deque[tuple[float, int]] = deque()
        self._lock = threading.Lock()

    def add(self, tokens: int) -> None:
        with self._lock:
            self._log.append((time.monotonic(), tokens))

    @property
    def percent(self) -> int:
        with self._lock:
            while self._log and self._log[0][0] < time.monotonic() - 60:
                self._log.popleft()
            return round(100 * sum(t for _, t in self._log) / TOKENS_PER_MINUTE)


USAGE = Usage()


class Playback:
    """48 kHz mono audio waiting for the sound card callback."""

    def __init__(self) -> None:
        self._data = np.zeros(0, dtype=np.float32)
        self._lock = threading.Lock()

    def push(self, audio: np.ndarray) -> None:
        with self._lock:
            self._data = np.concatenate([self._data, audio])

    def pull(self, n: int) -> np.ndarray:
        with self._lock:
            out, self._data = self._data[:n], self._data[n:]
        if len(out) < n:
            out = np.concatenate([out, np.zeros(n - len(out), dtype=np.float32)])
        return out

    def clear(self) -> None:
        with self._lock:
            self._data = np.zeros(0, dtype=np.float32)

    @property
    def seconds(self) -> float:
        with self._lock:
            return len(self._data) / CARD_RATE


class Upsampler:
    """Integer upsampling that remembers the last sample, so chunk borders do not click."""

    def __init__(self, factor: int) -> None:
        self.factor = factor
        self._last = 0.0

    def __call__(self, audio: np.ndarray) -> np.ndarray:
        if not len(audio):
            return audio
        padded = np.concatenate([[self._last], audio])
        self._last = float(audio[-1])
        x = np.arange(1, len(audio) * self.factor + 1) / self.factor
        return np.interp(x, np.arange(len(padded)), padded).astype(np.float32)


# Windows lists every device once per audio system. DirectSound accepts any rate, as Core Audio does.
AUDIO_SYSTEM = "Core Audio" if MAC else "Windows DirectSound"


def _devices(kind: str) -> list[tuple[int, str]]:
    found = [
        (i, d["name"]) for i, d in enumerate(sd.query_devices())
        if d[f"max_{kind}_channels"] > 0
        and sd.query_hostapis(d["hostapi"])["name"] == AUDIO_SYSTEM
        and not virtual_mic.is_cable(d["name"])
    ]
    return found if MAC else found[1:]  # DirectSound starts with an alias of the system default


def microphones() -> list[tuple[int, str]]:
    return _devices("input")


def speakers() -> list[tuple[int, str]]:
    return _devices("output")


def _default(kind: str) -> int | None:
    """The system default, unless that is the cable itself: we would then hear our own output."""
    for api in sd.query_hostapis():
        if api["name"] == AUDIO_SYSTEM:
            index = api[f"default_{kind}_device"]
            if MAC and index >= 0 and virtual_mic.is_cable(sd.query_devices(index)["name"]):
                index = next((i for i, _ in _devices(kind)), -1)
            return index if index >= 0 else None
    return None


def seconds_left(go_away) -> float:
    """Time in Google's "about to close" notice, such as "50s"."""
    m = re.match(r"\s*([\d.]+)", str(getattr(go_away, "time_left", "") or ""))
    return float(m[1]) if m else 20.0


def classify(exc: BaseException) -> tuple[str, bool]:
    """(status code, worth retrying)"""
    text = str(exc).lower()
    if any(k in text for k in ("api key", "api_key", "unauthenticated", "permission", "leaked")):
        return "key_rejected", False
    if any(k in text for k in ("resource_exhausted", "quota", "429")):
        return "limit", True
    if "not found" in text or "404" in text:
        return "model_missing", False
    return "dropped", True


class Interpreter:
    """You speak; the virtual microphone speaks the target language."""

    def __init__(
        self,
        key: str,
        target: str,
        microphone: int | None = None,
        status: Callable[[str, str], None] = lambda code, detail: None,
        text: Callable[[str, str], None] = lambda who, chunk: None,
        stopped: Callable[[], None] = lambda: None,
        client=None,
    ) -> None:
        self.key, self.target, self.microphone = key, target, microphone
        self.status, self.text, self.stopped = status, text, stopped
        self.mode = TRANSLATE
        self.level = 0.0
        self.renew_after = RENEW_AFTER
        self.playback = Playback()
        self._client = client
        self._last_loud = 0.0
        self._own_up = Upsampler(CARD_RATE // IN_RATE)
        self._translated_up = Upsampler(CARD_RATE // OUT_RATE)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._outgoing: asyncio.Queue | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._loop and self._task and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._task.cancel)
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=3)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.playback.clear()  # nothing said in the old mode may leak into the new one

    # --- sound card callbacks ---
    def _from_microphone(self, data, frames, when, flags) -> None:
        audio = data[:, 0].copy()
        self.level = float(np.abs(audio).max()) if len(audio) else 0.0
        if self.mode == OWN_VOICE:
            self.playback.push(self._own_up(audio))
        # Outside translate mode we send silence: Google closes a session after 120 idle seconds.
        self._send(audio if self.mode == TRANSLATE else np.zeros_like(audio))

    def _send(self, audio: np.ndarray) -> None:
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._enqueue, pcm)

    def _enqueue(self, pcm: bytes) -> None:
        if len(pcm) and np.abs(np.frombuffer(pcm, "<i2").astype(np.int32)).max() > LOUD * 32767:
            self._last_loud = time.monotonic()
        if self._outgoing is None:
            return
        if self._outgoing.full():  # offline: drop the oldest instead of building up delay
            self._outgoing.get_nowait()
        self._outgoing.put_nowait(pcm)

    def _to_card(self, out, frames, when, flags) -> None:
        out[:] = self.playback.pull(frames)[:, None]

    # --- connection ---
    def _run(self) -> None:
        try:
            asyncio.run(self._main())
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            self.status("audio_error", str(exc))
        finally:
            self.stopped()

    async def _main(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._task = asyncio.current_task()
        self._outgoing = asyncio.Queue(maxsize=20)  # two seconds at most
        await self._with_audio()

    async def _with_audio(self) -> None:
        cable = virtual_mic.find_cable()
        if cable is None:
            self.status("no_cable", "")
            return
        if MAC and not await asyncio.to_thread(virtual_mic.microphone_allowed):
            self.status("mic_permission", "")
            return
        if cable.hidden:
            error = virtual_mic.show()
            if error:
                self.status(error, "")
                return
        try:
            mic = self.microphone if self.microphone is not None else _default("input")
            with (
                sd.OutputStream(device=cable.output, samplerate=CARD_RATE, channels=2, dtype="float32",
                                callback=self._to_card),
                sd.InputStream(device=mic, samplerate=IN_RATE, channels=1, dtype="float32", blocksize=BLOCK,
                               callback=self._from_microphone),
            ):
                await self._stay_connected()
        finally:
            if cable.hidden:
                virtual_mic.hide()

    async def _stay_connected(self) -> None:
        wait = 1.0
        while True:
            try:
                self.status("connecting", "")
                await self._session()
                wait = 1.0  # a planned renewal, reconnect at once
            except Exception as exc:
                code, retry = classify(exc)
                self.status(code, str(exc)[:160])
                if not retry:
                    return
                await asyncio.sleep(wait)
                wait = min(wait * 2, 30)

    def _config(self):
        from google.genai import types

        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            translation_config=types.TranslationConfig(target_language_code=self.target, echo_target_language=False),
        )

    async def _session(self) -> None:
        from google import genai
        from google.genai import types

        if self._client is None:
            self._client = genai.Client(api_key=self.key, http_options={"api_version": "v1beta"})
        async with self._client.aio.live.connect(model=MODEL, config=self._config()) as session:
            self.status("ready", "")
            renew_at = time.monotonic() + self.renew_after
            deadline = time.monotonic() + 59 * 60

            async def renew() -> None:
                """End the session while nobody speaks, before Google ends it mid-sentence."""
                while True:
                    now = time.monotonic()
                    # Google streams silence too, so look at the last real sound, not at an empty queue.
                    quiet = now - self._last_loud > PAUSE + self.playback.seconds
                    if now > deadline or (now > renew_at and quiet):
                        return
                    await asyncio.sleep(0.1)

            async def send() -> None:
                while True:
                    try:
                        pcm = await asyncio.wait_for(self._outgoing.get(), 1.0)
                    except TimeoutError:  # a silent computer delivers no audio; keep the session alive
                        pcm = bytes(BLOCK * 2)
                    await session.send_realtime_input(
                        audio=types.Blob(data=pcm, mime_type=f"audio/pcm;rate={IN_RATE}")
                    )

            async def receive() -> None:
                nonlocal renew_at, deadline
                while True:
                    async for message in session.receive():
                        if message.go_away:
                            renew_at = 0.0
                            deadline = min(deadline, time.monotonic() + max(0.0, seconds_left(message.go_away) - 10))
                        if message.usage_metadata:
                            USAGE.add(message.usage_metadata.prompt_token_count or 0)
                        if message.server_content:
                            self._handle(message.server_content)

            tasks = [asyncio.create_task(t()) for t in (send, receive, renew)]
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    def _handle(self, content) -> None:
        if content.input_transcription and content.input_transcription.text:
            self.text("me", content.input_transcription.text)
        if content.output_transcription and content.output_transcription.text:
            self.text("sent", content.output_transcription.text)
        if self.mode == TRANSLATE:
            self._play(content)

    def _play(self, content) -> None:
        for part in (content.model_turn.parts or []) if content.model_turn else []:
            if part.inline_data and part.inline_data.data:
                audio = np.frombuffer(part.inline_data.data, dtype="<i2").astype(np.float32) / 32768
                if len(audio) and np.abs(audio).max() > LOUD:
                    self._last_loud = time.monotonic()
                self.playback.push(self._translated_up(audio))


class Listener(Interpreter):
    """The computer speaks; you read it, and optionally hear it, in your language."""

    def __init__(self, key: str, target: str, speaker: int | None = None, aloud: bool = False, **callbacks) -> None:
        super().__init__(key, target, **callbacks)
        self.speaker, self.aloud = speaker, aloud

    def set_aloud(self, on: bool) -> None:
        self.aloud = on
        self.playback.clear()

    async def _with_audio(self) -> None:
        source = SystemAudio(IN_RATE, BLOCK, self._from_computer, lambda e: self.status("listen_error", e))
        speaker = self.speaker if self.speaker is not None else _default("output")
        with sd.OutputStream(device=speaker, samplerate=CARD_RATE, channels=2, dtype="float32",
                             callback=self._to_card):
            try:
                source.start()
            except PermissionError:
                self.status("listen_permission", "")
                return
            try:
                await self._stay_connected()
            finally:
                source.stop()

    def _from_computer(self, audio: np.ndarray) -> None:
        self.level = float(np.abs(audio).max()) if len(audio) else 0.0
        self._send(audio)

    def _handle(self, content) -> None:
        if content.output_transcription and content.output_transcription.text:
            self.text("them", content.output_transcription.text)
        if self.aloud:
            self._play(content)

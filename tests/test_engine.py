"""Runs without a key and without a sound card: a fake session stands in for Google."""
import asyncio
from types import SimpleNamespace as N

import numpy as np
import pytest

from live_interpreter import engine as e
from live_interpreter.i18n import LANGUAGES, TEXT


class FakeSession:
    def __init__(self, messages):
        self.messages, self.received = messages, []

    async def send_realtime_input(self, audio):
        self.received.append(audio)

    async def receive(self):
        while not self.received:
            await asyncio.sleep(0.01)
        for m in self.messages:
            yield m
        self.messages = []
        await asyncio.sleep(0.01)


class FakeClient:
    def __init__(self, *steps):
        self.steps, self.calls = list(steps), []
        self.aio = N(live=N(connect=self._connect))

    def _connect(self, model, config):
        self.calls.append(config)
        step = self.steps.pop(0)

        class Context:
            async def __aenter__(_):
                if isinstance(step, Exception):
                    raise step
                return step

            async def __aexit__(_, *a):
                return False

        return Context()


def message(audio=None, heard=None, said=None, go_away=None, tokens=None):
    turn = N(parts=[N(inline_data=N(data=audio))]) if audio else None
    return N(
        go_away=go_away,
        usage_metadata=N(prompt_token_count=tokens) if tokens else None,
        server_content=N(
            input_transcription=N(text=heard) if heard else None,
            output_transcription=N(text=said) if said else None,
            model_turn=turn,
        ),
    )


def run(engine, chunks, pace=0.02):
    async def main():
        engine._loop, engine._outgoing = asyncio.get_running_loop(), asyncio.Queue(maxsize=20)
        task = asyncio.create_task(engine._stay_connected())
        for c in chunks:
            engine._send(c)
            await asyncio.sleep(pace)
        await asyncio.sleep(0.1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(main())


SPEECH = np.full(e.BLOCK, 0.5, np.float32)
QUIET = np.zeros(e.BLOCK, np.float32)
TENTH = np.full(2400, 8192, "<i2").tobytes()  # 0.1 s from the model


def test_speech_goes_out_and_translation_reaches_the_cable():
    session, seen = FakeSession([message(TENTH, "Merhaba", "Hello")]), []
    client = FakeClient(session)
    it = e.Interpreter("k", "en", client=client, text=lambda who, t: seen.append((who, t)))
    run(it, [SPEECH])
    assert len(session.received[0].data) == 3200
    assert session.received[0].mime_type == "audio/pcm;rate=16000"
    assert seen == [("me", "Merhaba"), ("sent", "Hello")]
    assert it.playback.seconds == pytest.approx(0.1)
    assert client.calls[0].translation_config.target_language_code == "en"


def test_modes_decide_what_the_other_side_hears():
    it = e.Interpreter("k", "en")
    it.set_mode(e.MUTED)
    it._from_microphone(SPEECH[:, None], e.BLOCK, None, None)
    it._handle(message(TENTH).server_content)
    assert it.playback.seconds == 0
    it.set_mode(e.OWN_VOICE)
    it._from_microphone(SPEECH[:, None], e.BLOCK, None, None)
    assert it.playback.seconds == pytest.approx(0.1)


def test_muted_speech_never_reaches_google():
    session = FakeSession([])
    it = e.Interpreter("k", "en", client=FakeClient(session))
    it.mode = e.MUTED

    async def main():
        it._loop, it._outgoing = asyncio.get_running_loop(), asyncio.Queue(maxsize=20)
        task = asyncio.create_task(it._stay_connected())
        it._from_microphone(SPEECH[:, None], e.BLOCK, None, None)
        await asyncio.sleep(0.1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(main())
    assert set(session.received[0].data) == {0}


@pytest.mark.parametrize("chunk, sessions", [(QUIET, 2), (SPEECH, 1)])
def test_session_is_renewed_in_a_pause_not_mid_sentence(chunk, sessions):
    client = FakeClient(FakeSession([message(go_away=N(time_left="50s"))]), FakeSession([]))
    run(e.Interpreter("k", "en", client=client), [chunk] * 20)
    assert len(client.calls) == sessions


def test_bad_key_stops_and_says_so():
    codes, client = [], FakeClient(RuntimeError("API key not valid"))
    run(e.Interpreter("k", "en", client=client, status=lambda c, d: codes.append(c)), [QUIET])
    assert codes == ["connecting", "key_rejected"] and len(client.calls) == 1


def test_listener_reads_and_reads_aloud_only_when_asked():
    seen = []
    it = e.Listener("k", "tr", text=lambda who, t: seen.append((who, t)))
    it._handle(message(TENTH, "Hello", "Merhaba").server_content)
    assert seen == [("them", "Merhaba")] and it.playback.seconds == 0
    it.set_aloud(True)
    it._handle(message(TENTH).server_content)
    assert it.playback.seconds == pytest.approx(0.1)


def test_usage_gauge():
    usage = e.Usage()
    for _ in range(120):  # both directions for one minute, 25 tokens a second each
        usage.add(25)
    assert usage.percent == 15


def test_upsampler_has_no_seams():
    wave = np.sin(2 * np.pi * 300 * np.arange(4800) / 24000).astype(np.float32)
    whole, up = e.Upsampler(2)(wave), e.Upsampler(2)
    pieces = np.concatenate([up(p) for p in np.array_split(wave, 7)])
    assert np.allclose(whole, pieces, atol=1e-6)


def test_both_interface_languages_are_complete():
    assert TEXT["tr"].keys() == TEXT["en"].keys()
    assert all(len(names) == 2 for names in LANGUAGES.values())
    codes = {"no_cable", "cable_blocked", "cable_took_default", "key_rejected", "limit", "model_missing",
             "dropped", "cable_needed", "cable_installing", "cable_installed", "cable_cancelled",
             "cable_restart", "cable_failed", "mic_permission", "listen_permission", "audio_error", "listen_error", "connecting", "ready"}
    assert codes <= TEXT["en"].keys()

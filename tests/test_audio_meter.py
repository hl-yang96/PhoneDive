"""PCM-only coverage: no microphone, playback, device or network."""

import asyncio
import json
import math
import tempfile
import threading
import unittest
from unittest.mock import patch

import numpy as np

from phonedive.audio_meter import AudioLevelFeed, PCMEnvelope
from phonedive.cloud_voice import BailianVoice
from phonedive.native_bridge import Bridge
from phonedive.voice import Voice


class EnvelopeTests(unittest.TestCase):
    def test_silence_tiny_input_and_background_noise(self):
        for data in (np.zeros(16000), np.full(16000, 0.0005), np.random.default_rng(7).normal(0, .001, 16000)):
            self.assertEqual(PCMEnvelope().push(data), [0.0] * 20)
        noise = PCMEnvelope().push(np.random.default_rng(7).normal(0, .01, 16000))
        self.assertTrue(all(.3 < x < .4 for x in noise))

    def test_sine_uses_rms_and_fixed_db_mapping(self):
        sine = .1 * np.sin(2 * np.pi * 1000 * np.arange(800) / 16000)
        expected = (20 * math.log10(.1 / math.sqrt(2)) + 55) / 43
        self.assertAlmostEqual(PCMEnvelope().push(sine)[0], expected, places=7)

    def test_attack_is_immediate_and_silence_decays_to_zero(self):
        meter = PCMEnvelope()
        self.assertEqual(meter.push(np.ones(800)), [1.0])
        decay = meter.push(np.zeros(16000))
        self.assertAlmostEqual(decay[0], math.exp(-.05 / .18))
        self.assertTrue(all(a >= b for a, b in zip(decay, decay[1:])))
        self.assertEqual(decay[14:], [0.0] * 6)
        self.assertEqual(meter.push(np.ones(800)), [1.0])

    def test_chunk_boundaries_and_future_samples_do_not_change_history(self):
        data = np.random.default_rng(5).normal(0, .025, 16000)
        expected = PCMEnvelope().push(data)
        meter = PCMEnvelope()
        actual = []
        for chunk in np.array_split(data, 77):
            actual.extend(meter.push(chunk))
        np.testing.assert_allclose(actual, expected, atol=1e-12)
        changed = data.copy()
        changed[8000:] = 1
        self.assertEqual(PCMEnvelope().push(changed)[:10], expected[:10])
        self.assertEqual(PCMEnvelope().push(data[:799]), [])

    def test_invalid_samples_are_safe_and_pcm_is_not_retained(self):
        meter = PCMEnvelope()
        self.assertEqual(meter.push(np.full(800, np.nan)), [0.0])
        self.assertEqual(meter.push(np.full(800, np.inf)), [0.0])
        self.assertEqual(meter.push(np.full(800, 2)), [1.0])
        self.assertFalse(any(isinstance(v, np.ndarray) for v in vars(meter).values()))
        with self.assertRaises(ValueError):
            meter.push(np.zeros((2, 800)))


class FeedTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.feed = AudioLevelFeed(clock=lambda: self.now)

    def test_not_ready_until_pcm_and_stalled_capture_clears(self):
        self.assertEqual(self.feed.take(), (False, [], True))
        self.feed.push(np.ones(800))
        self.assertEqual(self.feed.take(), (True, [1.0], True))
        self.now = .151
        self.assertEqual(self.feed.take(), (False, [], True))
        self.assertEqual(self.feed.take(), (False, [], False))
        self.feed.push(np.zeros(800))
        self.assertEqual(self.feed.take(), (True, [0.0], True))

    def test_bounded_mailbox_and_close_reject_queued_callbacks(self):
        self.feed.push(np.ones(80000))
        self.assertEqual(len(self.feed.take()[1]), 4)
        self.feed.push(np.ones(800))
        self.feed.close()
        self.feed.push(np.ones(800))
        self.assertEqual(self.feed.take(), (False, [], True))
        self.feed.close()
        self.assertEqual(self.feed.take(), (False, [], False))

    def test_web_rtc_packet_levels_cannot_arrive_before_packet_end(self):
        self.feed.push(np.ones(800), not_before=.05)
        self.assertEqual(self.feed.take()[1], [])
        self.now = .049
        self.assertEqual(self.feed.take()[1], [])
        self.now = .05
        self.assertEqual(self.feed.take()[1], [1.0])


class BridgeMeterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict("os.environ", {"PHONEDIVE_CONFIG_DIR": self.tmp.name}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.bridge = Bridge()
        self.rows = []
        self.bridge.publish = lambda kind, **kw: self.rows.append(dict(kind=kind, **kw))

    async def test_stop_restart_and_late_callbacks_do_not_reanimate(self):
        b = self.bridge
        b.mic = True
        old = b.new_audio_feed()
        old.push(np.ones(800))
        b.publish_audio()
        self.assertEqual(self.rows[-1]["levels"], [1.0])
        await b.command(dict(kind="end"))
        boundary = len(self.rows)
        old.push(np.ones(800))
        b.publish_audio()
        self.assertEqual(len(self.rows), boundary)
        b.mic = True
        new = b.new_audio_feed()
        old.push(np.ones(800))
        new.push(np.zeros(800))
        b.publish_audio()
        self.assertEqual(self.rows[-1]["levels"], [0.0])
        await b.command(dict(kind="close"))
        boundary = len(self.rows)
        new.push(np.ones(800))
        b.publish_audio()
        self.assertEqual(len(self.rows), boundary)
        self.assertFalse(self.rows[-1]["ready"])

    async def test_connection_reset_invalidates_capture_without_touching_model(self):
        b = self.bridge
        b.mic = True
        old = b.new_audio_feed()
        old.push(np.ones(800))
        b.reset_audio()
        old.push(np.ones(800))
        b.publish_audio()
        self.assertEqual(self.rows[-1]["levels"], [])
        self.assertFalse(self.rows[-1]["ready"])
        self.assertIsNone(b.conversation)
        self.assertIsNone(b.device)

    async def test_pump_is_throttled_and_only_emits_numeric_summary(self):
        b = self.bridge
        stamps = []
        publish = b.publish
        def measured(kind, **fields):
            if fields.get("levels"):
                stamps.append(asyncio.get_running_loop().time())
            publish(kind, **fields)
        b.publish = measured
        b.mic = True
        feed = b.new_audio_feed()
        task = asyncio.create_task(b.audio_events())
        try:
            for _ in range(30):
                feed.push(np.ones(800))
                await asyncio.sleep(.002)
        finally:
            b.stop.set()
            await task
        packets = [e for e in self.rows if e.get("levels")]
        self.assertTrue(packets)
        self.assertTrue(all(b - a >= .045 for a, b in zip(stamps, stamps[1:])))
        self.assertTrue(all(set(e) == {"kind", "levels", "ready", "generation"} for e in self.rows))


class CaptureMeterTests(unittest.IsolatedAsyncioTestCase):
    async def test_asr_handshake_precedes_pcm_and_natural_end_clears(self):
        feed = AudioLevelFeed()
        gate, sent = asyncio.Event(), asyncio.Event()
        q = asyncio.Queue()
        class Socket:
            async def __aenter__(self): return self
            async def __aexit__(self, *args): pass
            async def send(self, data):
                if isinstance(data, bytes): return
                row = json.loads(data)
                if row["header"]["action"] == "run-task":
                    self.tid = row["header"]["task_id"]
                    sent.set()
                    await q.put("task-started")
                elif row["header"]["action"] == "finish-task":
                    await q.put("task-finished")
            async def recv(self):
                kind = await q.get()
                if kind == "task-started": await gate.wait()
                return json.dumps(dict(header=dict(task_id=self.tid, event=kind), payload={}))
        def blocks(_):
            yield np.ones(800, dtype=np.float32) * .1
        async def collect():
            return [kind async for kind, _, _ in BailianVoice(key="test", meter=feed).listen(asyncio.Event(), wav="synthetic")]
        with patch("phonedive.cloud_voice.connect", return_value=Socket()), patch("phonedive.cloud_voice.wav_blocks", side_effect=blocks) as capture:
            task = asyncio.create_task(collect())
            await sent.wait()
            self.assertEqual(capture.call_count, 0)
            self.assertFalse(feed.take()[0])
            gate.set()
            self.assertEqual(await task, ["ready", "final"])
        self.assertTrue(feed.closed)
        self.assertEqual(feed.take()[:2], (False, []))

    async def test_native_pcm_source_waits_for_handshake_and_closes_on_end(self):
        gate, sent = asyncio.Event(), asyncio.Event()
        queue = asyncio.Queue()
        opened, closed, audio = [], [], []
        class Socket:
            async def __aenter__(self): return self
            async def __aexit__(self, *args): pass
            async def send(self, data):
                if isinstance(data, bytes):
                    audio.append(data)
                    return
                row = json.loads(data)
                self.ident = row["header"]["task_id"]
                kind = "task-started" if row["header"]["action"] == "run-task" else "task-finished"
                sent.set()
                await queue.put(kind)
            async def recv(self):
                kind = await queue.get()
                if kind == "task-started": await gate.wait()
                return json.dumps(dict(header=dict(task_id=self.ident, event=kind), payload={}))
        def native(cancel, finish):
            opened.append(True)
            try:
                yield np.array([.5, -.5, 0], dtype=np.float32)
            finally:
                closed.append(cancel.is_set())
        async def collect():
            return [kind async for kind, _, _ in BailianVoice(key="test", blocks=native).listen(asyncio.Event(), live=True)]
        with patch("phonedive.cloud_voice.connect", return_value=Socket()), patch("phonedive.cloud_voice.mic_blocks") as desktop_mic:
            task = asyncio.create_task(collect())
            await sent.wait()
            self.assertEqual(opened, [])
            gate.set()
            self.assertEqual(await task, ["ready", "final"])
            desktop_mic.assert_not_called()
        self.assertEqual(audio, [np.array([16384, -16384, 0], dtype="<i2").tobytes()])
        self.assertEqual(closed, [False])  # iterator naturally ended before cancellation

    async def test_unavailable_asr_never_enables_meter(self):
        feed = AudioLevelFeed()
        class Unavailable:
            async def __aenter__(self): raise OSError("unavailable")
            async def __aexit__(self, *args): pass
        with patch("phonedive.cloud_voice.connect", return_value=Unavailable()), patch("phonedive.cloud_voice.mic_blocks") as mic:
            with self.assertRaises(RuntimeError):
                _ = [e async for e in BailianVoice(key="test", meter=feed).listen(asyncio.Event())]
        mic.assert_not_called()
        self.assertTrue(feed.closed)
        self.assertEqual(feed.take()[:2], (False, []))

    async def test_optional_local_decoder_observes_pcm_without_audio_packages(self):
        feed = AudioLevelFeed()
        voice = Voice.__new__(Voice)
        voice.meter, voice.lock = feed, threading.Lock()
        def decode(blocks, held):
            for _ in blocks:
                yield "partial", "test", 0
            yield "final", "test", 0
        voice.decode = decode
        def blocks(*args):
            yield np.ones(800) * .05
            yield np.zeros(800)
        with patch("phonedive.voice.mic_blocks", side_effect=blocks):
            rows = [e async for e in voice.listen(asyncio.Event())]
        self.assertEqual(rows[-1][0], "final")
        self.assertTrue(feed.closed)

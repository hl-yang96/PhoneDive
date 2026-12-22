import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from PIL import Image

from phonedive.continuation import Continuation
from phonedive.duplex import Frame, stream
from phonedive.tracks import Tracks


def completed(rid, size=1200):
    return json.dumps(
        {
            "type": "response.completed",
            "response": {
                "id": rid,
                "status": "completed",
                "usage": {"input_tokens": size, "output_tokens": 5},
            },
        }
    )


DELTA = json.dumps({"type": "response.output_text.delta", "delta": "W;"})


class TestContinuation(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        self.log = lambda name, **kw: self.events.append((name, kw))
        self.socket = AsyncMock()
        self.open = patch(
            "phonedive.continuation.connect", new=AsyncMock(return_value=self.socket)
        )
        self.open.start()
        self.addCleanup(self.open.stop)
        self.http = []

        def handle(request):
            self.http.append(json.loads(request.content))
            return httpx.Response(
                200, text=f"data: {DELTA}\n\ndata: {completed('fallback')}\n\n"
            )

        self.client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        self.session = Continuation("test", self.log)
        self.tr = Tracks(
            self.client,
            "model",
            "goal",
            SimpleNamespace(p=SimpleNamespace(package="app")),
            self.log,
            slow=False,
            continuation=self.session,
        )
        self.history = []

    async def asyncTearDown(self):
        await self.tr.close()
        await self.client.aclose()

    async def turn(self, index, commit=True, preview=False):
        frame = Frame(index, 0, Image.new("RGB", (24, 48), index), "app/view")
        req = self.tr.request(frame, self.history, speculative=preview)
        result = "".join(
            [
                x
                async for x in stream(
                    self.client,
                    "model",
                    False,
                    frame.image,
                    "goal",
                    self.history,
                    True,
                    request=req,
                )
            ]
        )
        self.assertEqual(result, "W;")
        if commit:
            self.tr.turn = req
            self.history.append(("W", f"evidence-{index}"))
            self.tr.commit(frame, self.history)
        return req

    def packet(self):
        return json.loads(self.socket.send.call_args.args[0])

    async def test_speech_parent_receives_confirmed_task_then_normal_increments(self):
        from phonedive.voice_delta import SpeechPrefix

        self.socket.recv.side_effect = [
            part for rid in ("a", "b", "c", "d") for part in (DELTA, completed(rid))
        ]
        prefix = SpeechPrefix(self.session)
        frame = Frame(1, 0, Image.new("RGB", (24, 48)), "app/view")
        await prefix.propose("帮我点开电影标题", frame, False, -1)
        await prefix.propose("帮我点开电影标题的详情", frame, False, -2)
        self.assertEqual(self.packet()["previous_response_id"], "a")
        self.assertEqual(len(self.packet()["input"][0]["content"]), 1)
        await self.turn(3)
        self.assertIn("Task: goal", str(self.packet()["input"]))
        self.assertEqual(self.packet()["previous_response_id"], "b")
        await self.turn(4)
        self.assertNotIn("Task: goal", str(self.packet()["input"]))
        self.assertEqual(self.packet()["previous_response_id"], "c")

    async def test_incremental_parent_and_dedup(self):
        self.socket.recv.side_effect = [
            DELTA,
            completed("a"),
            DELTA,
            completed("b"),
            DELTA,
            completed("c"),
        ]
        await self.turn(1)
        self.assertIn("Task: goal", str(self.packet()["input"]))
        self.assertFalse(self.packet()["store"])
        self.assertNotIn("stream", self.packet())
        await self.turn(2)
        self.assertEqual(self.packet()["previous_response_id"], "a")
        self.assertNotIn("Task: goal", str(self.packet()["input"]))
        self.assertIn("evidence-1", str(self.packet()["input"]))
        self.assertEqual(len(self.packet()["input"][0]["content"]), 2)
        await self.turn(2)
        self.assertEqual(self.packet()["previous_response_id"], "b")
        self.assertEqual(len(self.packet()["input"][0]["content"]), 1)
        self.assertNotIn("evidence-1", str(self.packet()["input"]))
        self.assertFalse(self.http)

    async def test_discard_preview_and_context_boundary(self):
        self.socket.recv.side_effect = [
            DELTA,
            completed("a"),
            DELTA,
            completed("discard"),
            DELTA,
            completed("b", 950000),
            DELTA,
            completed("c"),
        ]
        await self.turn(1)
        await self.turn(2, commit=False)
        await self.turn(3, preview=True)
        self.assertEqual(len(self.http), 1)
        await self.turn(4)
        self.assertNotIn("previous_response_id", self.packet())
        self.assertIn("api_branch_reset", [event for event, _ in self.events])
        self.assertIn("evidence-3", str(self.packet()["input"]))
        await self.turn(5)
        self.assertNotIn("previous_response_id", self.packet())
        self.assertIn("Task: goal", str(self.packet()["input"]))
        self.assertIn("evidence-1", str(self.packet()["input"]))

    async def test_disconnect_before_delta_http_only(self):
        self.socket.recv.side_effect = [DELTA, completed("a"), OSError()]
        await self.turn(1)
        await self.turn(2)
        self.assertEqual(len(self.http), 1)
        self.assertIn("evidence-1", str(self.http))
        self.assertIn("Task: goal", str(self.http))
        self.assertNotIn("previous_response_id", self.http[0])
        self.assertTrue(self.session.disabled)

    async def test_spoken_prefix_and_actual_deltas_survive_socket_loss(self):
        from phonedive.voice_delta import SpeechPrefix

        self.socket.recv.side_effect = [
            DELTA,
            completed("spoken"),
            DELTA,
            completed("a"),
            DELTA,
            completed("b"),
            OSError(),
        ]
        await SpeechPrefix(self.session).propose(
            "点开电影", Frame(0, 0, Image.new("RGB", (24, 48)), "app/view"), False, -1
        )
        await self.turn(1)
        initial = self.packet()["input"]
        self.assertEqual(len(initial), 1)
        await self.turn(2)
        delta = self.packet()["input"]
        await self.turn(3)
        messages = self.http[0]["input"]
        self.assertEqual(messages[2], initial[0])
        self.assertEqual(messages[4], delta[0])
        self.assertEqual(messages[3], {"role": "assistant", "content": "W;"})
        self.assertIn("点开电影", str(messages[0]))
        self.assertIn("evidence-2", str(messages[-1]))

    async def test_partial_never_retried(self):
        self.socket.recv.side_effect = [DELTA, OSError()]
        with self.assertRaises(ConnectionError):
            await self.turn(1)
        self.assertIsNone(self.session.parent)
        self.assertFalse(self.http)
        self.socket.close.assert_awaited_once()

    async def test_malformed_completion_cannot_become_parent(self):
        self.socket.recv.side_effect = [
            DELTA,
            DELTA,
            completed("bad"),
            DELTA,
            completed("fresh"),
        ]
        frame = Frame(1, 0, Image.new("RGB", (24, 48)), "app/view")
        req = self.tr.turn = self.tr.request(frame, [])
        async for _ in stream(
            self.client, "model", False, frame.image, "goal", [], True, request=req
        ):
            pass
        self.assertIn("api_invalid_tail", [name for name, _ in self.events])
        self.assertIsNone(req.response_id)
        self.history.append(("W", ""))
        self.tr.commit(frame, self.history)
        await self.turn(2)
        self.assertNotIn("previous_response_id", self.packet())

    async def test_handshake_only_and_cleanup(self):
        actor = Continuation("test", self.log)
        actor.preconnect()
        actor.preconnect()
        await asyncio.sleep(0)
        self.socket.send.assert_not_called()
        self.assertEqual(self.events, [])
        await actor.send({"input": []}, "actor", 1)
        self.socket.send.assert_awaited_once()
        await actor.close()
        await actor.close()
        self.socket.close.assert_awaited_once()
        self.assertIsNone(actor.socket)

    async def test_cancel_before_observation(self):
        actor = Continuation("test", self.log)
        actor.preconnect()
        await actor.close()
        self.socket.send.assert_not_called()
        self.assertIsNone(actor.opening)

    async def test_retired_owner_bypasses_tail_but_keeps_usage(self):
        waiting, release = asyncio.Event(), asyncio.Event()
        responses = iter((DELTA, completed("discarded"), DELTA, completed("fresh")))

        async def receive():
            waiting.set()
            await release.wait()
            return next(responses)

        self.socket.recv.side_effect = receive
        self.tr.meter_retired = True
        old = self.tr.launch(self.turn(1, commit=False))
        await waiting.wait()
        self.session.retire(asyncio.current_task())
        self.assertFalse(self.session._usage_only)
        self.tr.revoke(old)
        with patch("phonedive.continuation.asyncio.sleep", side_effect=AssertionError):
            await self.turn(2)
        self.assertIn(
            ("api_retired_bypass", {"lane": "actor", "request": 2}), self.events
        )
        self.assertEqual(len(self.http), 1)
        self.assertNotIn("previous_response_id", self.http[0])
        self.assertFalse(old.done())
        release.set()
        await old
        self.assertTrue(
            any(k == "usage" and v.get("request") == 1 for k, v in self.events)
        )
        await self.turn(3)
        self.assertNotIn("previous_response_id", self.packet())
        self.assertIn("evidence-2", str(self.packet()["input"]))
        self.assertNotIn("evidence-1", str(self.packet()["input"]))
        self.assertEqual(self.socket.send.await_count, 2)
        self.assertFalse(self.session._usage_only)

    async def test_model_chosen_silence_needs_explicit_empty_message(self):
        from phonedive.continuation import model_silence

        record = json.loads(completed("quiet"))
        r = record["response"]
        self.assertFalse(model_silence(r))
        msg = {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": ""}],
        }
        r["output"] = [msg]
        self.assertTrue(model_silence(r))
        self.assertFalse(model_silence({**r, "status": "failed"}))
        self.assertFalse(
            model_silence(
                {**r, "output": [{**msg, "content": [{"type": "refusal", "text": ""}]}]}
            )
        )
        self.tr.model_wait = True
        self.socket.recv.side_effect = [json.dumps(record), DELTA, completed("next")]
        req = await self.turn(1)
        self.assertTrue(req.silent)
        self.assertEqual(req.response_id, "quiet")
        self.assertFalse(self.http)
        self.assertNotIn("generate", self.packet())
        await self.turn(2)
        self.assertEqual(self.packet()["previous_response_id"], "quiet")

import asyncio
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from phonedive.codex_native import CodexController, CodexError, _bounded, find_codex, select_model, visual_input
from phonedive.native_memory import message
from phonedive.native_session import Conversation, PLAN_STEP


MODEL = {
    "id": "terra-entry", "model": "gpt-6.1-terra", "inputModalities": ["text", "image"],
    "supportedReasoningEfforts": [{"reasoningEffort": "low"}],
}


class FakeServer:
    """Actual stdio/RPC routing without a CLI, credentials, network or model."""

    def __init__(self, account="chatgpt", isolated=True, hold=False, tool=False, complete=True):
        self.stdout = asyncio.StreamReader()
        self.stdin = SimpleNamespace(write=self.write, drain=AsyncMock(), close=self.terminate)
        self.returncode = None
        self.calls = []
        self.account, self.isolated, self.hold = account, isolated, hold
        self.tool, self.complete = tool, complete
        self.threads = self.turns = 0
        self.interrupted = []

    def send(self, value):
        self.stdout.feed_data(json.dumps(value).encode() + b"\n")

    def write(self, wire):
        e = json.loads(wire)
        self.calls.append(e)
        method, p = e["method"], e.get("params", {})
        if "id" not in e:
            return
        if method == "initialize":
            result = {}
        elif method == "experimentalFeature/list":
            result = {"data": [{"name": "hooks", "enabled": False}], "nextCursor": None}
        elif method == "account/read":
            result = {"account": {"type": self.account, "email": "must-not-log@example.invalid"}}
        elif method == "model/list":
            result = {"data": [MODEL], "nextCursor": None}
        elif method == "thread/start":
            self.threads += 1
            result = {"thread": {"id": f"thread-{self.threads}"}, "model": MODEL["model"],
                      "modelProvider": "openai", "sandbox": {"type": "readOnly"},
                      "approvalPolicy": "never", "isolatedDynamicTools": self.isolated,
                      "instructionSources": []}
        elif method == "turn/start":
            self.turns += 1
            result = {"turn": {"id": f"turn-{self.turns}"}}
        elif method == "turn/interrupt":
            self.interrupted.append(p)
            result = {}
        else:
            result = {}
        self.send({"id": e["id"], "result": result})
        if method != "turn/start":
            return
        tid, turn = p["threadId"], result["turn"]["id"]
        self.send({"method": "turn/started", "params": {"threadId": tid, "turn": {"id": turn}}})
        if self.hold:
            return
        def note(method, **fields):
            self.send({"method": method, "params": {"threadId": tid, "turnId": turn, **fields}})
        note("item/started", item={"type": "commandExecution" if self.tool else "agentMessage", "id": "m"})
        note("item/agentMessage/delta", itemId="m", delta="W;")
        note("thread/tokenUsage/updated", tokenUsage={"last": {"inputTokens": 17, "cachedInputTokens": 9, "outputTokens": 2}, "total": {"inputTokens": 9999}})
        note("item/completed", item={"type": "agentMessage", "id": "m", "phase": "final_answer", "text": "W;"})
        note("turn/completed", turn={"id": turn, "status": "completed" if self.complete else "interrupted"})

    def terminate(self):
        self.returncode = 0
        self.stdout.feed_eof()

    kill = terminate

    async def wait(self):
        return self.returncode


class SelectionTests(unittest.TestCase):
    def test_explicit_cli_path_does_not_fall_back(self):
        with patch.dict(os.environ, {"PHONEDIVE_CODEX_BIN": "/does/not/exist"}), patch("shutil.which") as which:
            self.assertIsNone(find_codex())
            which.assert_not_called()

    def test_models_are_discovered_and_images_required(self):
        default = dict(MODEL, id="default", model="actual-default", isDefault=True)
        self.assertEqual(select_model([default, MODEL])["model"], MODEL["model"])
        self.assertEqual(select_model([default])["model"], "actual-default")
        self.assertEqual(select_model([default, MODEL], "terra-entry")["model"], MODEL["model"])
        for catalog, requested in [([dict(MODEL, inputModalities=["text"])], None), ([MODEL], "imagined-turbo")]:
            with self.assertRaises(CodexError):
                select_model(catalog, requested)

    def test_no_remote_or_local_file_image_access(self):
        for url in ["https://example.invalid/private.png", "file:///private.png"]:
            with self.assertRaises(CodexError):
                visual_input([message("test", {"type": "image_url", "image_url": {"url": url}})])


class NativeCodexTests(unittest.IsolatedAsyncioTestCase):
    async def test_completed_rpc_and_same_turn_cancel_preserve_cancellation(self):
        future = asyncio.get_running_loop().create_future()
        task = asyncio.create_task(_bounded(future, 1))
        await asyncio.sleep(0)
        future.set_result("must not become a successful answer")
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

    async def test_queue_result_and_same_turn_cancel_reap_the_waiter(self):
        queue = asyncio.Queue()
        task = asyncio.create_task(_bounded(queue.get(), 1))
        await asyncio.sleep(0)
        queue.put_nowait("must not become a successful answer")
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(queue._getters)

    async def test_bounded_timeout_reaps_the_pending_future(self):
        future = asyncio.get_running_loop().create_future()
        with self.assertRaises(asyncio.TimeoutError):
            await _bounded(future, .001)
        self.assertTrue(future.cancelled())

    async def setup_controller(self, **kwargs):
        server = FakeServer(**kwargs)
        events = []
        c = CodexController(lambda name, **fields: events.append((name, fields)), executable="codex-test", timeout=2, planner_suffix=PLAN_STEP)
        self.addAsyncCleanup(c.close)
        spawn = patch("phonedive.codex_native.asyncio.create_subprocess_exec", new=AsyncMock(return_value=server))
        self.addCleanup(spawn.stop)
        mock = spawn.start()
        return c, server, events, mock

    async def test_native_engine_needs_no_key_and_keeps_lanes(self):
        c = Conversation(None, Mock(), "", engine="codex", delta=True)
        self.addAsyncCleanup(c.close)
        self.assertIsInstance(c.client, CodexController)
        self.assertFalse(c.delta)
        c.client.complete_lane = AsyncMock(return_value="W")
        await c.request([{"role": "system", "content": "rules"}, message("image")], "planner")
        self.assertEqual(c.client.complete_lane.await_args.args[2:], ("planner", 700))

    async def test_real_rpc_dual_lanes_and_safe_boot(self):
        c, server, events, spawn = await self.setup_controller()
        messages = [{"role": "system", "content": "rules"}, message("synthetic")]
        with patch.dict(os.environ, {"OPENAI_API_KEY": "not-to-send", "CODEX_API_KEY": "not-to-send", "OPENAI_BASE_URL": "https://example.invalid"}):
            self.assertEqual(await asyncio.gather(c.complete_lane(messages, 1, "actor"), c.complete_lane(messages, 2, "planner")), ["W;", "W;"])
        self.assertEqual(server.threads, 2)
        self.assertNotIn("OPENAI_API_KEY", spawn.await_args.kwargs["env"])
        self.assertNotIn("CODEX_API_KEY", spawn.await_args.kwargs["env"])
        self.assertNotIn("OPENAI_BASE_URL", spawn.await_args.kwargs["env"])
        self.assertIn("model_providers={}", spawn.await_args.args)
        self.assertIn("hooks", spawn.await_args.args)
        for call in server.calls:
            if call["method"] == "thread/start":
                p = call["params"]
                self.assertTrue(p["isolatedDynamicTools"] and p["ephemeral"])
                self.assertEqual(p["dynamicTools"], [])
                self.assertEqual(p["environments"], [])
                self.assertEqual((p["sandbox"], p["approvalPolicy"]), ("read-only", "never"))
        usage = [v for k, v in events if k == "codex_usage"]
        self.assertEqual([u["tokens"] for u in usage], [17, 17])
        self.assertNotIn("must-not-log", str(events))
        self.assertEqual(sum(k == "codex_ready" for k, _ in events), 1)

    async def test_actor_and_planner_continue_only_exact_journal_prefix(self):
        c, s, _, _ = await self.setup_controller()
        original = [{"role": "system", "content": "rules"}, message("early fact")]
        for lane in ("actor", "planner"):
            suffix = [message(PLAN_STEP)] if lane == "planner" else []
            await c.complete_lane(original + suffix, 1, lane)
            n = s.threads
            await c.complete_lane(original + [message("changed goal")] + suffix, 2, lane)
            self.assertEqual(s.threads, n)
            request = [x for x in s.calls if x["method"] == "turn/start"][-1]
            self.assertEqual(request["params"]["input"], [{"type": "text", "text": "changed goal"}])
            await c.complete_lane([original[0], message("compacted goal")] + suffix, 3, lane)
            self.assertEqual(s.threads, n + 1)

    async def test_failed_compaction_restart_cannot_reuse_unsubscribed_thread(self):
        c, s, _, _ = await self.setup_controller()
        messages = [{"role": "system", "content": "rules"}, message("old")]
        await c.complete_lane(messages, 1)
        original = c._rpc

        async def fail_new_thread(method, **fields):
            if method == "thread/start":
                raise CodexError("timeout")
            return await original(method, **fields)

        with patch.object(c, "_rpc", side_effect=fail_new_thread):
            with self.assertRaises(CodexError):
                await c.complete_lane([messages[0], message("compacted")], 2)
        self.assertIsNone(c.lanes["actor"].thread)
        self.assertEqual(await c.complete_lane(messages + [message("later")], 3), "W;")
        self.assertEqual(s.threads, 2)

    async def test_unauthenticated_or_api_login_never_starts_a_turn(self):
        for account in (None, "apiKey"):
            c, s, events, _ = await self.setup_controller(account=account)
            with self.assertRaises(CodexError) as caught:
                await c.complete_lane([{"role": "system", "content": "rules"}, message("test")], 1)
            self.assertEqual(caught.exception.code, "not_logged_in")
            self.assertFalse(any(x["method"] in {"model/list", "thread/start", "turn/start", "account/logout"} for x in s.calls))
            self.assertNotIn("must-not-log", str(events))
            await c.close()

    async def test_unacknowledged_isolation_is_not_a_prompt_only_fallback(self):
        c, s, _, _ = await self.setup_controller(isolated=False)
        with self.assertRaises(CodexError) as caught:
            await c.complete_lane([{"role": "system", "content": "rules"}, message("test")], 1)
        self.assertEqual(caught.exception.code, "incompatible_cli")
        self.assertEqual(s.turns, 0)
        self.assertIsNotNone(s.returncode)

    async def test_cancel_interrupts_and_discards_prefix(self):
        c, s, _, _ = await self.setup_controller(hold=True)
        task = asyncio.create_task(c.complete_lane([{"role": "system", "content": "rules"}, message("old")], 1))
        while not s.turns:
            await asyncio.sleep(0)
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(s.interrupted)
        self.assertIsNone(c.lanes["actor"].thread)
        s.hold = False
        self.assertEqual(await c.complete_lane([{"role": "system", "content": "rules"}, message("new")], 2), "W;")
        self.assertEqual(s.threads, 2)

    async def test_cancel_before_turn_ack_stops_only_owned_server(self):
        c, s, _, _ = await self.setup_controller()
        original = s.stdin.write

        def hold_ack(wire):
            packet = json.loads(wire)
            if packet["method"] == "turn/start":
                s.calls.append(packet)
                s.turns += 1
            else:
                original(wire)

        s.stdin.write = hold_ack
        task = asyncio.create_task(c.complete_lane([{"role": "system", "content": "rules"}, message("test")], 1))
        while not s.turns:
            await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertIsNone(c.process)
        self.assertEqual(s.returncode, 0)

    async def test_server_side_tool_request_is_not_answered_or_executed(self):
        c, s, events, _ = await self.setup_controller(hold=True)
        task = asyncio.create_task(c.complete_lane([{"role": "system", "content": "rules"}, message("test")], 1))
        while not s.turns:
            await asyncio.sleep(0)
        s.send({"id": 987, "method": "item/tool/call", "params": {"text": "not-to-log"}})
        with self.assertRaises(CodexError) as caught:
            await task
        self.assertEqual(caught.exception.code, "unsafe_request")
        self.assertNotIn("not-to-log", str(events))
        self.assertFalse(any(e.get("id") == 987 for e in s.calls))

    async def test_enabled_hooks_block_before_account_or_inference(self):
        c, s, _, _ = await self.setup_controller()
        original = s.stdin.write

        def hooks_enabled(wire):
            p = json.loads(wire)
            if p["method"] == "experimentalFeature/list":
                s.calls.append(p)
                s.send({"id": p["id"], "result": {"data": [{"name": "hooks", "enabled": True}]}})
            else:
                original(wire)

        s.stdin.write = hooks_enabled
        with self.assertRaises(CodexError) as caught:
            await c.prepare()
        self.assertEqual(caught.exception.code, "incompatible_cli")
        self.assertFalse(any(e["method"] in {"account/read", "turn/start"} for e in s.calls))

    async def test_timeout_tool_or_partial_answer_never_succeeds(self):
        for mode, code in [({"hold": True}, "timeout"), ({"tool": True}, "unsafe_request"), ({"complete": False}, "incomplete")]:
            c, s, _, _ = await self.setup_controller(**mode)
            c.timeout = .03
            with self.assertRaises(CodexError) as caught:
                await c.complete_lane([{"role": "system", "content": "rules"}, message("test")], 1)
            self.assertEqual(caught.exception.code, code)
            self.assertIsNone(c.lanes["actor"].thread)
            await c.close()

    async def test_disconnect_and_close_release_pending_calls(self):
        c, s, _, _ = await self.setup_controller(hold=True)
        task = asyncio.create_task(c.complete_lane([{"role": "system", "content": "rules"}, message("test")], 1))
        while not s.turns:
            await asyncio.sleep(0)
        s.terminate()
        with self.assertRaises(CodexError) as caught:
            await asyncio.wait_for(task, .5)
        self.assertEqual(caught.exception.code, "connection_closed")

    async def test_native_run_preserves_actionable_codex_error(self):
        events = []
        c = Conversation(None, lambda kind, **fields: events.append((kind, fields)), "", engine="codex")
        self.addAsyncCleanup(c.close)
        c.step = AsyncMock(side_effect=CodexError("incompatible_cli"))
        c.update("test", True)
        task = asyncio.create_task(c.run())
        try:
            for _ in range(30):
                await asyncio.sleep(0)
                if any(k == "error" for k, _ in events):
                    break
            error = next(v for k, v in events if k == "error")
            self.assertEqual(error["code"], "incompatible_cli")
            self.assertIn("升级官方", error["text"])
            self.assertTrue(c.idle)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

"""Offline setup coverage: no phone, authentication cache or inference calls."""
import asyncio
import json
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch
from contextlib import redirect_stdout

from phonedive import onboarding as o
from phonedive.native_bridge import Bridge


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {"PHONEDIVE_SETTINGS": str(Path(self.tmp.name) / "native.json"), "PHONEDIVE_CONFIG_DIR": self.tmp.name}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_selection_is_private_and_only_enums(self):
        o.save_selection("codex")
        self.assertEqual(json.loads(o.settings_path().read_text()), {"source": "codex", "engine": "terra"})
        if os.name != "nt":
            self.assertEqual(o.settings_path().stat().st_mode & 0o777, 0o600)
        self.assertEqual(o.initial_selection(), ("codex", "codex", "saved"))
        with self.assertRaises(ValueError):
            o.save_selection("secret")

    def test_explicit_environment_wins_and_api_key_alone_does_not_select_openai(self):
        o.save_selection("codex")
        with patch.dict(os.environ, {"PHONEDIVE_ENGINE": "sol"}):
            self.assertEqual(o.initial_selection(), ("openai", "sol", "environment"))
        o.settings_path().unlink()
        with patch.dict(os.environ, {"OPENAI_API_KEY": "sensitive"}):
            self.assertEqual(o.initial_selection(), ("", None, "none"))
        self.assertEqual(o.initial_selection(True), ("deepseek", None, "existing"))

    def test_invalid_saved_file_does_not_enable_a_provider(self):
        o.settings_path().write_text('{"source":"unknown","key":"private"}')
        self.assertEqual(o.load_settings(), {})

    def test_explicit_config_directory_isolates_api_files_without_changing_codex_home(self):
        with patch.dict(os.environ, {"PHONEDIVE_CONFIG_DIR": self.tmp.name}), patch.object(Path, "home", side_effect=RuntimeError("no home in isolated environment")):
            self.assertEqual(o.key_file("openai"), Path(self.tmp.name) / "openai.key")
            self.assertEqual(o.settings_path(), Path(self.tmp.name) / "native.json")
            self.assertEqual(o.existing_key("openai"), "")
            o.key_file("deepseek").write_text("isolated-test-key")
            self.assertEqual(o.existing_key("deepseek"), "isolated-test-key")
        o.settings_path().write_text("[")
        self.assertEqual(o.load_settings(), {})

    def test_auth_modes_are_classified_without_raw_output(self):
        for output, rc, expected in [("Logged in using ChatGPT private@example.com", 0, "ready"), ("Logged in using an API key: sk-private", 0, "api_key"), ("unknown private", 0, "unknown"), ("not logged in private", 1, "signed_out")]:
            with self.subTest(expected=expected), patch.object(o, "find_codex", return_value="/official/codex"), patch.object(o.subprocess, "run", return_value=subprocess.CompletedProcess([], rc, "", output)) as run:
                result = o.codex_status()
                self.assertEqual(result["state"], expected)
                self.assertNotIn("private", json.dumps(result))
                self.assertEqual(run.call_args.args[0], ["/official/codex", "login", "status"])
        with patch.object(o, "find_codex", return_value=None):
            self.assertEqual(o.codex_status()["state"], "missing")
        with patch.object(o, "find_codex", return_value="codex"), patch.object(o.subprocess, "run", side_effect=subprocess.TimeoutExpired("codex", 6)):
            self.assertEqual(o.codex_status()["state"], "timeout")

    def test_login_script_contains_only_official_command_and_no_credentials(self):
        with patch.object(o, "find_codex", return_value="/Applications/Official App/codex"), patch.object(o.sys, "platform", "darwin"), patch.object(o.subprocess, "run") as run, patch.dict(os.environ, {"OPENAI_API_KEY": "sk-sensitive"}):
            self.assertTrue(o.launch_codex_login())
            script = (o.settings_path().parent / "codex-login.command").read_text()
            self.assertIn("env -u OPENAI_API_KEY -u CODEX_API_KEY", script)
            self.assertIn("'/Applications/Official App/codex' login", script)
            self.assertNotIn("sensitive", script)
            self.assertEqual(run.call_args.args[0][:3], ["open", "-a", "Terminal"])

    def test_cli_login_does_not_inherit_api_credentials(self):
        with patch.object(o, "find_codex", return_value="codex"), patch.object(o.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run, patch.dict(os.environ, {"OPENAI_API_KEY": "private", "CODEX_API_KEY": "private"}):
            self.assertTrue(o.launch_codex_login(terminal=False))
            self.assertNotIn("OPENAI_API_KEY", run.call_args.kwargs["env"])
            self.assertNotIn("CODEX_API_KEY", run.call_args.kwargs["env"])

    def test_device_states_are_actionable_without_exposing_identifiers(self):
        cases = [("", None, "not_connected", None), ("private unauthorized\n", None, "unauthorized", None), ("private offline\n", None, "offline", None), ("private device\n", None, "ready", "private"), ("private device\nsecond device\n", None, "multiple", None), ("private device\nsecond device\n", "second", "ready", "second"), ("private device\n", "absent", "not_connected", None)]
        for rows, selected, expected, serial in cases:
            with self.subTest(expected=expected), patch.object(o, "find_adb", return_value="/tools/adb"), patch.object(o.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "List of devices attached\n" + rows, "")) as run:
                public, actual = o.device_status(selected)
                self.assertEqual(public["state"], expected)
                self.assertEqual(actual, serial)
                self.assertNotIn("private", json.dumps(public))
                self.assertEqual(run.call_args.args[0], ["/tools/adb", "devices"])
                if expected != "ready":
                    self.assertTrue(public["steps"])
        with patch.object(o, "find_adb", return_value=None):
            self.assertEqual(o.device_status()[0]["state"], "adb_missing")
        with patch.object(o, "find_adb", return_value="adb"), patch.object(o.subprocess, "run", side_effect=OSError("private")):
            self.assertEqual(o.device_status()[0]["state"], "adb_error")

    def test_doctor_reports_missing_device_without_blocking_model_setup(self):
        from phonedive import cli

        o.save_selection("codex")
        output = io.StringIO()
        state = dict(state="not_connected", connected=False, steps=["Connect USB"], count=0, selected=False)
        with patch("sys.argv", ["phonedive", "doctor", "--json"]), patch.object(o, "device_status", return_value=(state, None)), patch.object(o, "codex_status", return_value=dict(state="ready", reason="ChatGPT")), patch.object(cli, "server", side_effect=RuntimeError("missing")), redirect_stdout(output):
            cli.main()
        result = json.loads(output.getvalue())
        self.assertTrue(result["configured"])
        self.assertEqual(result["device"]["state"], "not_connected")
        self.assertFalse(result["projection"]["ready"])

    def test_setup_source_is_explicit_and_login_is_never_automatic(self):
        from phonedive import cli

        with patch("sys.argv", ["phonedive", "setup", "--source", "codex"]), patch.object(o, "codex_status", return_value=dict(reason="Sign in with official CLI")), patch.object(o, "launch_codex_login") as login, patch.object(cli, "server", return_value="verified.jar"), redirect_stdout(io.StringIO()):
            cli.main()
        login.assert_not_called()
        self.assertEqual(o.load_settings()["source"], "codex")


class BridgeSetupTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {"PHONEDIVE_SETTINGS": str(Path(self.tmp.name) / "native.json"), "PHONEDIVE_CONFIG_DIR": self.tmp.name}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        keys = patch.object(o, "existing_key", return_value="")
        keys.start()
        self.addCleanup(keys.stop)
        self.b = Bridge()
        self.events = []
        self.b.publish = lambda kind, **fields: self.events.append(dict(kind=kind, **fields))

    async def test_no_phone_can_select_and_refresh_without_api_or_voice(self):
        with patch.object(o, "codex_status", return_value=dict(installed=True, authenticated=True, auth_kind="chatgpt", state="ready", reason="ready")):
            await self.b.command(dict(kind="configure", source="codex", consent=True))
            await self.b.command(dict(kind="refresh_setup"))
            await self.b.refresh_task
        self.assertIsNone(self.b.device)
        self.assertTrue(self.b.configured)
        self.assertEqual(self.b.engine, "codex")
        self.assertEqual(self.b.key, "")
        self.assertFalse(self.events[-1]["voice"]["available"])
        self.assertEqual(o.load_settings()["source"], "codex")

    async def test_explicit_selection_required_and_no_fallback(self):
        await self.b.command(dict(kind="configure", source="openai"))
        self.assertEqual(self.b.source, "")
        self.assertFalse(o.settings_path().exists())
        await self.b.command(dict(kind="configure", source="openai", consent=True))
        self.assertEqual(self.b.source, "openai")
        self.assertFalse(self.b.configured)
        await self.b.command(dict(kind="configure", source="codex", consent=True))
        self.b.codex = dict(state="api_key", authenticated=True, auth_kind="api_key")
        self.assertFalse(self.b.configured)
        self.assertEqual(self.b.source, "codex")

    async def test_keychain_pending_and_late_legacy_key_keep_conversation(self):
        await self.b.command(dict(kind="setup", key_pending=True))
        self.assertTrue(self.events[-1]["busy"])
        conversation = Mock()
        self.b.conversation = conversation
        await self.b.command(dict(kind="setup", key="test-private", key_pending=False))
        self.assertIs(self.b.conversation, conversation)
        conversation.configure.assert_called_once_with("test-private")
        self.assertFalse(self.events[-1]["busy"])
        self.assertNotIn("test-private", json.dumps(self.events))

    async def test_login_failure_recovers_and_can_retry(self):
        with patch.object(o, "codex_status", return_value=dict(installed=True, authenticated=False, state="signed_out")), patch.object(o, "launch_codex_login", side_effect=OSError("secret")) as launch:
            for _ in range(2):
                await self.b.command(dict(kind="login_codex", consent=True))
                await self.b.login_task
                self.assertFalse(self.b.busy)
            self.assertEqual(launch.call_count, 2)
        self.assertEqual(self.b.source, "codex")
        self.assertNotIn("secret", json.dumps(self.events))

    async def test_already_authenticated_login_selects_without_reopening(self):
        with patch.object(o, "codex_status", return_value=dict(installed=True, authenticated=True, state="ready", auth_kind="chatgpt")), patch.object(o, "launch_codex_login") as launch:
            await self.b.command(dict(kind="login_codex", consent=True))
            await self.b.login_task
            launch.assert_not_called()
        self.assertTrue(self.b.configured)
        self.assertFalse(self.b.busy)

    async def test_login_wait_has_a_recoverable_timeout(self):
        with patch.object(o, "codex_status", return_value=dict(installed=True, authenticated=False, state="signed_out")), patch.object(o, "launch_codex_login", return_value=True), patch("phonedive.native_bridge.asyncio.sleep", new=AsyncMock()):
            await self.b.command(dict(kind="login_codex", consent=True))
            await self.b.login_task
        self.assertFalse(self.b.busy)
        self.assertFalse(self.b.configured)
        self.assertIn("刷新或重试", self.events[-1]["text"])

    async def test_device_diagnostics_retry_until_one_authorized_device(self):
        self.b.ready = True
        original_sleep = asyncio.sleep
        async def tick(_):
            await original_sleep(0)
        async def commands():
            await self.b.stop.wait()
        self.b.commands = commands
        replies = iter([(dict(state="unauthorized"), None), (dict(state="multiple"), None), (dict(state="ready"), "private")])
        def phone(*args):
            self.b.stop.set()
            raise RuntimeError("offline test stopped before hardware")
        with patch.object(o, "codex_status", return_value=dict(state="missing")), patch.object(o, "device_status", side_effect=lambda serial: next(replies)) as devices, patch("phonedive.native_bridge.server", return_value="verified.jar"), patch("phonedive.native_bridge.Phone", side_effect=phone) as create, patch("phonedive.native_bridge.Video") as video, patch("phonedive.native_bridge.asyncio.sleep", side_effect=tick):
            await asyncio.wait_for(self.b.run(), 2)
        self.assertEqual(devices.call_count, 3)
        create.assert_called_once_with("private", "")
        video.assert_not_called()
        self.assertNotIn("private", json.dumps(self.events))

    async def test_missing_projection_component_gives_setup_action_before_lease(self):
        self.b.ready = True
        original_sleep = asyncio.sleep
        async def tick(_):
            await original_sleep(0)
        async def commands():
            await self.b.stop.wait()
        self.b.commands = commands
        def missing():
            self.b.stop.set()
            raise RuntimeError("run phonedive setup first")
        with patch.object(o, "codex_status", return_value=dict(state="missing")), patch.object(o, "device_status", return_value=(dict(state="ready"), "private")), patch("phonedive.native_bridge.server", side_effect=missing), patch("phonedive.native_bridge.Phone") as phone, patch("phonedive.native_bridge.asyncio.sleep", side_effect=tick):
            await self.b.run()
        phone.assert_not_called()
        self.assertEqual(self.b.device_info["state"], "setup_required")
        self.assertIn("phonedive setup", self.b.device_info["steps"][0])

    async def test_source_change_pauses_before_reconnect(self):
        self.b.device = Mock()
        self.b.conversation = Mock()
        await self.b.command(dict(kind="configure", source="codex", consent=True))
        self.b.conversation.pause.assert_called_once()
        self.b.device.touch.interrupt.assert_called_once()
        self.assertTrue(self.b.reconfigure.is_set())
        self.b.codex = dict(state="ready")
        await self.b.command(dict(kind="text", text="must not reach previous provider"))
        self.b.conversation.update.assert_not_called()
        self.assertEqual(self.events[-1]["kind"], "error")

    async def test_corrected_nonempty_api_key_refresh_rebuilds_existing_client(self):
        self.b.source = "openai"
        self.b.key = self.b.keys["openai"] = "old-private"
        self.b.device = Mock()
        self.b.conversation = Mock()
        with patch.object(o, "existing_key", side_effect=lambda name: "new-private" if name == "openai" else ""), patch.object(o, "codex_status", return_value=dict(state="missing")):
            await self.b.command(dict(kind="refresh_setup"))
            await self.b.refresh_task
        self.assertEqual(self.b.key, "new-private")
        self.b.conversation.pause.assert_called_once()
        self.b.conversation.configure.assert_not_called()
        self.assertTrue(self.b.reconfigure.is_set())
        await self.b.command(dict(kind="text", text="must wait"))
        self.b.conversation.update.assert_not_called()
        self.assertNotIn("private", json.dumps(self.events))

    async def test_voice_dependency_is_checked(self):
        self.b.voice_installed = False
        self.b.audio_key = "private"
        self.b.status()
        self.assertFalse(self.events[-1]["voice"]["available"])
        self.b.conversation = Mock()
        await self.b.command(dict(kind="speak"))
        self.assertFalse(self.b.mic)
        self.assertEqual(self.events[-1]["kind"], "error")

    async def test_standard_main_respects_isolated_directory_without_legacy_voice_key(self):
        from phonedive import native_bridge

        self.b.run = AsyncMock()
        loop = asyncio.get_running_loop()
        with patch.dict(os.environ, {"PHONEDIVE_CONFIG_DIR": self.tmp.name}), patch.object(native_bridge, "Bridge", return_value=self.b), patch.object(Path, "read_text", side_effect=AssertionError("must not read legacy credentials")), patch.object(loop, "add_signal_handler"):
            await native_bridge.main()
        self.b.run.assert_awaited_once()
        self.assertEqual(self.b.audio_key, "")

    async def test_slow_setup_refresh_does_not_hold_manual_or_close_commands(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def slow():
            entered.set()
            await release.wait()
            return dict(state="ready")
        self.b.conversation = Mock()
        self.b.device = Mock()
        with patch.object(o, "codex_status", side_effect=lambda: None), patch.object(self.b, "refresh_setup", side_effect=slow):
            command = asyncio.create_task(self.b.command(dict(kind="refresh_setup")))
            try:
                await entered.wait()
                await asyncio.sleep(0)
                self.assertTrue(command.done(), "refresh must release the command reader")
                await self.b.command(dict(kind="key", code=3))
                self.b.conversation.takeover.assert_called_once()
                await self.b.command(dict(kind="close"))
                self.assertTrue(self.b.stop.is_set())
            finally:
                release.set()
                await asyncio.gather(command, return_exceptions=True)
                job = getattr(self.b, "refresh_task", None)
                if job:
                    await asyncio.gather(job, return_exceptions=True)

    async def test_repeated_refresh_shares_one_probe(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def slow():
            entered.set()
            await release.wait()
        with patch.object(self.b, "refresh_setup", side_effect=slow) as probe:
            await self.b.command(dict(kind="refresh_setup"))
            await entered.wait()
            first = self.b.refresh_task
            for _ in range(20):
                await self.b.command(dict(kind="refresh_setup"))
            self.assertIs(self.b.refresh_task, first)
            self.assertEqual(probe.call_count, 1)
            release.set()
            await first
            await self.b.command(dict(kind="refresh_setup"))
            self.assertIsNot(self.b.refresh_task, first)
            await self.b.refresh_task
            self.assertEqual(probe.call_count, 2)

    async def test_refresh_result_preserves_new_source_and_is_discarded_after_close(self):
        for close in (False, True):
            with self.subTest(close=close):
                entered, release = asyncio.Event(), asyncio.Event()
                async def delayed(function, *args):
                    if function is o.codex_status:
                        entered.set()
                        try:
                            await release.wait()
                        except asyncio.CancelledError:
                            # Model an already-running read-only CLI finishing
                            # after its awaiting task has been cancelled.
                            await release.wait()
                        return dict(state="ready", authenticated=True, auth_kind="chatgpt")
                    return function(*args)
                self.b.stop.clear()
                self.b.codex = dict(state="checking")
                self.b.source = "openai"
                with patch("phonedive.native_bridge.asyncio.to_thread", side_effect=delayed):
                    await self.b.command(dict(kind="refresh_setup"))
                    await entered.wait()
                    await self.b.command(dict(kind="configure", source="codex", consent=True))
                    if close:
                        await self.b.command(dict(kind="close"))
                    boundary = len(self.events)
                    release.set()
                    await asyncio.gather(self.b.refresh_task, return_exceptions=True)
                self.assertEqual(self.b.source, "codex")
                self.assertEqual(o.load_settings()["source"], "codex")
                if close:
                    self.assertEqual(self.b.codex["state"], "checking")
                    self.assertEqual(len(self.events), boundary)
                    previous = self.b.refresh_task
                    await self.b.command(dict(kind="refresh_setup"))
                    self.assertIs(self.b.refresh_task, previous)
                else:
                    self.assertEqual(self.events[-1]["selected"], "codex")
                self.assertTrue(self.b.refresh_task.done())

    async def test_run_joins_pending_refresh_on_exit(self):
        entered = asyncio.Event()
        async def slow():
            entered.set()
            await asyncio.Event().wait()
        async def commands():
            await entered.wait()
            self.b.stop.set()
        self.b.commands = commands
        with patch.object(self.b, "refresh_setup", side_effect=slow):
            await asyncio.wait_for(self.b.run(), 1)
        self.assertTrue(self.b.refresh_task.done())
        self.assertTrue(self.b.refresh_task.cancelled())

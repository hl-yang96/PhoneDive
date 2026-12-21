import importlib.util
import time
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "mobile_input",
    Path(__file__).parents[1] / "bench/live/phone-compare/mobile_input.py",
)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class MobileFenceTests(unittest.TestCase):
    def test_split_action_cannot_close_on_old_pixels(self):
        expected = 'note "evidence"\nwait 1000\n'
        stream = expected + 'done "no results"'
        for i in range(len(stream)):
            gate = bridge.ActionFence()
            self.assertEqual(gate.feed(stream[:i]) + gate.feed(stream[i:]), expected)
            self.assertTrue(gate.discarded)

    def test_first_action_and_terminal_answer(self):
        gate = bridge.ActionFence()
        self.assertEqual(gate.feed("click 1 2\nclick 3 4"), "click 1 2\n")
        self.assertTrue(gate.discarded)
        gate = bridge.ActionFence()
        self.assertEqual(gate.feed('done "confirmed"'), 'done "confirmed"')
        self.assertFalse(gate.discarded)

    def test_clock_scoped_to_paired_calls(self):
        msgs = [{"role": "system", "content": "base"}]
        self.assertIs(bridge.with_clock(msgs, None), msgs)
        changed = bridge.with_clock(msgs, time.monotonic() + 20)
        self.assertIn("停止动作", changed[-2]["content"])
        self.assertEqual(len(msgs), 1)

    def test_unknown_focus_is_not_a_search_target(self):
        xml = b'<?xml version="1.0"?><hierarchy><node package="p" class="android.widget.EditText" password="false" enabled="true" focused="true" resource-id="search" bounds="[15,80][310,127]" text="not shared"/></hierarchy>'
        focus = bridge.search_focus(xml, "p", 900)
        self.assertEqual(focus["role"], "AXTextField")
        self.assertNotIn("not shared", str(focus))
        for raw in [
            b"",
            xml.replace(b"false", b"true"),
            xml.replace(b"search", b"other"),
            xml.replace(b"127", b"777"),
        ]:
            self.assertIsNone(bridge.search_focus(raw, "p", 900))
        self.assertIsNone(bridge.search_focus(xml, "other", 900))

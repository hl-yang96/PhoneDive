import unittest

from phonedive.agent import focused_text_matches


class ReadbackTest(unittest.TestCase):
    def test_exact_edit(self):
        row = '<node class="android.widget.EditText" text="伊宁" package="app" focused="true" enabled="true" password="false"/>'

        def matches(nodes):
            raw = (
                '<?xml version="1.0"?><hierarchy>'
                + nodes
                + "</hierarchy>UI hierarchy dumped"
            ).encode()
            return focused_text_matches(raw, "app", "伊宁")

        self.assertTrue(matches(row))
        for altered in (
            row * 2,
            row.replace("伊宁", "伊宁机场"),
            row.replace('focused="true"', 'focused="false"'),
            row.replace("app", "other"),
            row.replace('password="false"', 'password="true"'),
            row.replace("EditText", "TextView"),
            "",
        ):
            self.assertFalse(matches(altered))
        self.assertFalse(focused_text_matches(b"", "app", "伊宁"))


class AdaptiveReadbackTest(unittest.IsolatedAsyncioTestCase):
    async def test_adaptive_overlap_and_conflict(self):
        from threading import Barrier
        from types import SimpleNamespace
        from unittest.mock import Mock

        from phonedive.agent import Android

        d = object.__new__(Android)
        d.slow_readbacks = {}
        d.p = SimpleNamespace(package="a")
        d.event = Mock()
        d.focus = Mock(return_value="win")
        d._visual_readback = Mock(return_value=False)
        d._focused_readback = Mock(return_value=True)
        for _ in range(2):
            self.assertTrue(await d.verify_input("win", "text"))
        rendezvous = Barrier(2, timeout=2)
        d._visual_readback = lambda text: (rendezvous.wait(), True)[1]
        d._focused_readback = lambda pkg, text: (rendezvous.wait(), False)[1]
        self.assertFalse(await d.verify_input("win", "text"))
        d.event.assert_any_call("readback_parallel")
        d._visual_readback = Mock(return_value=True)
        d._focused_readback = Mock(side_effect=AssertionError)
        d.p.package = "b"
        self.assertTrue(await d.verify_input("win", "text"))
        d.focus.side_effect = ["win", "other"]
        with self.assertRaisesRegex(RuntimeError, "input focus changed"):
            await d.verify_input("win", "text")


class QueryReadbackTest(unittest.TestCase):
    def test_recheck_only_separated_symbol_and_never_strip_letters(self):
        from unittest.mock import patch

        from PIL import Image

        from phonedive.agent import visual_query

        im = Image.new("RGB", (450, 1000), "white")

        def check(token):
            return visual_query(
                im, [{"text": token, "bounds": [40, 60, 170, 90]}], "安贞", "vision"
            )

        with patch(
            "phonedive.agent.inspect_screen",
            return_value=[{"text": "安贞", "bounds": [10, 1, 60, 30]}],
        ) as inspect:
            for other in ("Q安贞", "•安贞门", "•安贞…", "安贞门", "安贞•"):
                self.assertFalse(check(other))
            inspect.assert_not_called()
            self.assertTrue(check("●安贞"))
            inspect.return_value = []
            self.assertFalse(check("•安贞"))
            self.assertTrue(check("安贞"))

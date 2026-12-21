import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

with patch.object(
    sys, "path", [str(Path(__file__).parents[1] / "bench/live"), *sys.path]
):
    from journey_notes import EDITOR, check_empty, contains, itinerary


class NotesTest(unittest.TestCase):
    def test_new_only(self):
        phone = SimpleNamespace(window="window " + EDITOR)
        n = ET.fromstring(
            '<node class="android.widget.EditText" focused="true" text=""/>'
        )
        check_empty(phone, n)
        n.set("text", "原文")
        with self.assertRaises(RuntimeError):
            check_empty(phone, n)
        n.set("text", "")
        phone.window = "window some.app/.Other"
        with self.assertRaises(RuntimeError):
            check_empty(phone, n)

    def test_readback(self):
        n = ET.fromstring('<node text="行程 旧文"/>')
        self.assertFalse(contains(n, "行程 北京"))
        self.assertTrue(contains(n, "行程\n旧文"))
        body = "北京国贸到赛里木湖" * 23
        self.assertTrue(itinerary(body))
        self.assertFalse(itinerary("北京国贸"))
        self.assertFalse(itinerary(body + " https://example.com"))

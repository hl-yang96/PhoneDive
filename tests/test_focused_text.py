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

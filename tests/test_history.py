import unittest
import xml.etree.ElementTree as ET

from phonedive.history import target


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.xml = ET.fromstring("""<hierarchy><node text="历史搜索"/><node package="app" bounds="[0,180][980,260]">
        <node package="app" bounds="[30,190][350,242]" text="新词"/>
        <node package="app" bounds="[372,184][430,253]" content-desc="删除" clickable="true" enabled="true"/>
        </node><node text="旧词"/></hierarchy>""")

    def check_entry(self):
        return target(self.xml, "app", "新词", ["旧词", "新词"], (1000, 2000))

    def test_button(self):
        self.assertEqual(self.check_entry(), (401, 218))

    def test_no_delete_all(self):
        self.xml[1][1].set("content-desc", "清空搜索历史")
        with self.assertRaises(RuntimeError):
            self.check_entry()

    def test_multiple_entries(self):
        ET.SubElement(self.xml[1], "node", text="旧词")
        with self.assertRaises(RuntimeError):
            self.check_entry()

    def test_incomplete_history(self):
        self.xml.remove(self.xml[2])
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            self.check_entry()

    def test_header_is_never_a_row(self):
        self.xml[1].set("text", "搜索历史")
        with self.assertRaisesRegex(RuntimeError, "group"):
            self.check_entry()

    def test_off_row(self):
        self.xml[1][1].set("bounds", "[372,91][430,160]")
        with self.assertRaises(RuntimeError):
            self.check_entry()

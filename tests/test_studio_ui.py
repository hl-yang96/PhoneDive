"""Optional real-browser checks. Set PHONEDIVE_UI_TEST=1 with Chrome and Playwright."""

import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.getenv("PHONEDIVE_UI_TEST"), "opt in with PHONEDIVE_UI_TEST")
class StudioBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(channel="chrome")
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1160, "height": 760})
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(2000)
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.set_content(
            (ROOT / "src/phonedive/studio.html").read_text(encoding="utf-8")
        )
        self.page.evaluate(
            "()=>{window.calls=[];window.bridge=async (...args)=>{calls.push(args)}}"
        )

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_task_and_stop(self):
        p = self.page
        p.evaluate("providers(false,false)")
        self.assertTrue(p.is_visible("#warning"))
        self.assertTrue(p.is_disabled("#go"))
        p.evaluate("providers(true,true)")
        p.fill("#task", "  只读  ")
        p.keyboard.press("Control+Enter")
        p.keyboard.press("Control+Enter")
        p.evaluate("update({count:2,log:'下一页'})")
        p.keyboard.press("Escape")
        self.assertEqual(p.evaluate("calls"), [["run", "只读", "api", True], ["stop"]])
        p.evaluate("update({done:'**完成** <img src=bad>',status:'已停止'})")
        self.assertEqual(p.inner_text("#result b"), "完成")
        self.assertEqual(p.locator("#result img").count(), 0)
        self.assertTrue(p.is_visible("#copy"))
        p.click("#activity")
        self.assertEqual(p.inner_text("#count"), "2")
        self.assertIn("下一页", p.inner_text("#log"))
        p.click("#sample")
        self.assertTrue(p.is_enabled("#go"))
        self.assertEqual(len(p.evaluate("calls")), 2)

    def test_voice_and_layout(self):
        p = self.page
        p.evaluate("providers(false,true);enableVoice(2)")
        self.assertFalse(p.is_visible("#live"))
        p.keyboard.press("Control+Space")
        p.evaluate("update({transcript:'读屏',listening:false,done:'ok'})")
        self.assertEqual(p.input_value("#task"), "读屏")
        self.assertEqual(
            p.evaluate("calls"), [["voice", "codex", True, True, False], ["end_voice"]]
        )
        p.evaluate("enableVoice(2,true)")
        p.click("#live")
        p.evaluate("update({turnStart:1,utterance:'查询'})")
        p.click("#stop")
        p.evaluate(
            "update({turnResult:'结果',turnStatus:'已停止',turn:1,utterance:'查询'})"
        )
        p.keyboard.press("Escape")
        p.evaluate("update({liveEnd:true})")
        self.assertEqual(p.evaluate("calls.slice(-2)"), [["interrupt"], ["stop"]])
        for width in [390, 800, 1160]:
            p.set_viewport_size({"width": width, "height": 730})
            self.assertTrue(p.evaluate("document.body.scrollWidth<=innerWidth"))

    def test_early_single_app_requires_visible_opt_in(self):
        p = self.page
        p.evaluate("providers(true,false);enableVoice(1,true)")
        self.assertFalse(p.is_visible("#earlyBox"))
        p.evaluate("enableVoice(1,true,true)")
        self.assertTrue(p.is_visible("#earlyBox"))
        self.assertFalse(p.is_checked("#early"))
        p.check("#early")
        p.click("#live")
        self.assertEqual(p.evaluate("calls.at(-1)"), ["live", "api", True, True])

    def test_offline_replay(self):
        import runpy

        html = runpy.run_path(str(ROOT / "demo.py"))["build"]()
        p = self.page
        p.goto("about:blank")
        requests = []
        p.on("request", lambda r: requests.append(r.url.split(":")[0]))
        p.set_content(html)
        p.click("#jump")
        self.assertEqual(p.inner_text("#count"), "47")
        self.assertIn("19:30", p.inner_text("#result"))
        p.evaluate("seek(71.1)")
        self.assertTrue(p.is_visible("#log"))
        self.assertEqual(p.inner_text("#count"), "22")
        self.assertGreater(p.evaluate("$('screen').naturalWidth"), 0)
        self.assertEqual(p.evaluate("typeof window.bridge"), "undefined")
        self.assertFalse(set(requests) - {"data"})

    def test_pause_and_resume(self):
        p = self.page
        p.evaluate("providers(true,false);lock(true);update({canTake:true})")
        p.click("#take")
        p.evaluate("update({handoff:true,done:'paused'})")
        self.assertEqual(p.inner_text("#take"), "交还并继续")
        p.click("#take")
        p.evaluate("update({handoff:false,resuming:true})")
        self.assertEqual(p.evaluate("calls"), [["takeover"], ["resume"]])
        self.assertTrue(p.is_disabled("#go"))

    def test_local_picker_keeps_checked_apps_when_searching(self):
        p = self.page
        p.set_content((ROOT / "src/phonedive/picker.html").read_text())
        p.evaluate(
            """()=>{window.chosen=null;pick({current:'桌面',apps:Array.from({length:10},(_,i)=>['org.test'+i,'应用'+i])}).then(a=>window.chosen=a)}"""
        )
        self.assertTrue(p.is_disabled("#confirm"))
        p.fill("#search", "应用8")
        p.check("input[value='org.test8']")
        p.fill("#search", "")
        for i in range(6):
            p.check(f"input[value='org.test{i}']")
        self.assertTrue(p.is_disabled("input[value='org.test7']"))
        p.uncheck("input[value='org.test0']")
        self.assertFalse(p.is_disabled("input[value='org.test7']"))
        p.click("#confirm")
        self.assertEqual(
            p.evaluate("window.chosen"), [f"org.test{i}" for i in (1, 2, 3, 4, 5, 8)]
        )
        self.assertEqual(p.evaluate("window.calls"), [])

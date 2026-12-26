"""No desktop permission, hardware, network or model access is used by these tests."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image
from phonedive.mirroring import MirroredPhone, MirrorVideo
from phonedive.native_bridge import Bridge


class MirrorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.events=[]
        self.v=MirrorVideo()
        self.v.serial=16
        self.v.request=lambda op,**params:self.events.append((op,params))
        self.v.latest=lambda:(1,0,Image.new("RGB",(395,804)))
        self.phone=MirroredPhone(self.v)
        self.phone.load()

    async def test_touch_gestures_and_keys(self):
        touch=self.phone.touch
        size=(395,804)
        self.assertTrue(await touch.gesture(size,(4,5),double=True))
        self.assertTrue(await touch.gesture(size,(30,430),(30,260)))
        for code in (3,187,84,4):
            touch.key(code)
        self.assertEqual([e[0] for e in self.events],["down","up","down","up","scroll","home","switcher","search","scroll"])
        self.assertTrue(self.events[2][1]["double"])
        self.assertEqual(self.events[4][1]["end"],(30,260))
        self.assertIsNone(self.phone.p)
        self.assertEqual(self.phone.window(),"ScreenContinuity/16")
        self.v.error=ConnectionError()
        self.assertFalse(self.phone.window())
        self.assertFalse(await touch.gesture(size,(20,33)))

    async def test_takeover_cancels_queued_release(self):
        t=self.phone.touch
        task=asyncio.create_task(t.gesture((395,804),(50,40),hold=.06))
        await asyncio.sleep(.012)
        t.interrupt()
        self.assertFalse(await task)
        self.assertEqual([e[0] for e in self.events],["down","up"])

    def test_text_is_ephemeral(self):
        self.v.clipboard("文字")
        self.assertFalse(self.events)
        self.v.edit_shortcut("paste")
        self.assertEqual(self.events,[("type",dict(text="文字"))])
        self.assertEqual(self.v.staged,"")

    async def test_explicit_switch_and_single_session_configuration(self):
        with patch("phonedive.native_bridge.setup.existing_key",return_value=""),patch("phonedive.native_bridge.setup.initial_selection",return_value=("",None,"none")),patch("phonedive.native_bridge.setup.save_selection") as write,patch("phonedive.native_bridge.emit"):
            b=Bridge()
            await b.command(dict(kind="platform",target="iphone"))
            self.assertFalse(b.iphone)
            await b.command(dict(kind="platform",target="iphone",consent=True))
            self.assertTrue(b.iphone and b.reconfigure.is_set())
            await b.command(dict(kind="session_key",source="deepseek",consent=True,key="fixture"))
            self.assertEqual(b.key,"fixture")
            write.assert_called_once_with("deepseek","terra")

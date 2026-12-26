import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from PIL import Image, ImageDraw
from phonedive.target_match import match_target, target_moving
from phonedive.action_trace import ActionTrace
from phonedive.duplex import Frame
from phonedive.native_android import Android, Observation


def fixture():
    im=Image.new("RGB",(576,1280),"white")
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((170,360,330,440),8,fill="steelblue")
    d.text((235,390),"TARGET 23",fill="white")
    d.rectangle((215,460,330,480),fill="navy")
    return im


class PixelMatchTests(unittest.TestCase):
    def test_remote_ad_and_small_toast_do_not_veto_target(self):
        a=fixture(); b=a.copy();d=ImageDraw.Draw(b)
        d.rectangle((0,700,575,1150),fill="red")
        d.rectangle((10,80,420,115),fill="black")
        self.assertEqual(match_target(a,b,(250,400)).state,"same")

    def test_replaced_control_refreshes(self):
        a=fixture();b=a.copy();ImageDraw.Draw(b).rectangle((225,375,280,430),fill="red")
        self.assertEqual(match_target(a,b,(250,400)).state,"refresh")

    def test_unique_translation_updates_actual_coordinate(self):
        a=fixture(); b=Image.new("RGB",a.size,"white");b.paste(a,(9,17))
        r=match_target(a,b,(250,400))
        self.assertEqual((r.state,r.point),("relocated",(259,417)))

    def test_ambiguous_copies_never_relocate(self):
        a=fixture();b=Image.new("RGB",a.size,"white")
        patch=a.crop((190,340,320,460))
        b.paste(patch,(190,270));b.paste(patch,(190,420))
        self.assertEqual(match_target(a,b,(250,400)).state,"refresh")

    def test_flat_target_does_not_match_another_blank_area(self):
        a=Image.new("RGB",(576,1280),"white");b=a.copy()
        ImageDraw.Draw(b).rectangle((220,370,280,430),fill="gray")
        self.assertEqual(match_target(a,b,(250,400)).reason,"flat_target_changed")

    def test_resolution_and_invalid_coordinates_refresh(self):
        a=fixture()
        for point in ((-1,0),(576,0),(float("nan"),0)):
            self.assertEqual(match_target(a,a,point).state,"refresh")
        self.assertEqual(match_target(a,a.resize((288,640)),(250,400)).reason,"resolution")

    def test_own_overlay_at_target_cannot_be_matched_as_app(self):
        a=fixture()
        self.assertEqual(match_target(a,a,(250,400),masks=[(230,380,280,440)]).reason,"own_overlay_at_target")

    def test_remote_overlay_motion_is_ignored(self):
        a=fixture();b=a.copy();ImageDraw.Draw(b).ellipse((430,80,550,140),fill="blue")
        self.assertEqual(match_target(a,b,(250,400),masks=[(430,80,550,140)]).state,"same")
        self.assertFalse(target_moving(a,b,(250,400)))

    def test_local_slide_is_not_yet_stable(self):
        a=fixture();b=Image.new("RGB",a.size,"white");b.paste(a,(0,25))
        self.assertTrue(target_moving(a,b,(250,400)))


class PixelExecutionTests(unittest.IsolatedAsyncioTestCase):
    def device(self, before, current, recent=()):
        video=SimpleNamespace(recent=lambda:recent)
        dev=Android(None,video,text_audit=False)
        dev.touch=Mock(human=False,gesture=AsyncMock(return_value=True))
        dev.capture=AsyncMock(return_value=current)
        dev.inspect=Mock(side_effect=AssertionError("must not enter OCR/tree"))
        return dev,Observation(before,[],"fixture",(),{},pixels=before.image.size)

    async def test_remote_change_dispatches_without_ocr(self):
        a=fixture();b=a.copy();ImageDraw.Draw(b).rectangle((0,800,575,1200),fill="blue")
        dev,shot=self.device(Frame(1,1,a,"fixture/1"),Frame(2,2,b,"fixture/1"))
        self.assertTrue((await dev.act(shot,"T 250 400",lambda:True,Mock())).startswith("已派发"))
        dev.inspect.assert_not_called()

    async def test_relocation_is_used_by_transport(self):
        a=fixture();b=Image.new("RGB",a.size,"white");b.paste(a,(9,17))
        dev,shot=self.device(Frame(1,1,a,"fixture/1"),Frame(2,2,b,"fixture/1"))
        await dev.act(shot,"T 250 400",lambda:True,Mock())
        self.assertEqual(dev.touch.gesture.call_args.args[1],(259,417))

    async def test_only_first_command_is_executed_and_reported(self):
        a=fixture()
        dev,shot=self.device(Frame(1,1,a,"fixture/1"),Frame(2,2,a,"fixture/1"))
        sent=Mock()
        result=await dev.act(shot,"T 250 400 按钮; T 100 900 其他; B;",lambda:True,sent)
        self.assertTrue(result.startswith("已派发"))
        self.assertNotIn("其他",result)
        dev.touch.gesture.assert_awaited_once()
        self.assertEqual(dev.touch.gesture.call_args.args[1],(250,400))

    async def test_window_switch_and_manual_stop_cancel(self):
        a=fixture()
        for window,fresh,reason in (("other/2",True,"window"),("fixture/1",False,"takeover")):
            dev,shot=self.device(Frame(1,1,a,"fixture/1"),Frame(2,2,a,window))
            await dev.act(shot,"T 250 400",lambda:fresh,Mock())
            self.assertEqual(dev.last_rejection,reason)
            dev.touch.gesture.assert_not_awaited()

    async def test_transition_wait_retains_action_until_target_settles(self):
        import time
        a=fixture();moving=Image.new("RGB",a.size,"white");moving.paste(a,(0,15))
        settled=Image.new("RGB",a.size,"white");settled.paste(a,(0,25))
        now=time.monotonic()
        video=SimpleNamespace(recent=lambda:[(1,now-.12,a),(2,now-.06,moving),(3,now,settled)])
        dev=Android(None,video,text_audit=False)
        dev.touch=Mock(human=False,gesture=AsyncMock(return_value=True))
        frames=[Frame(2,now-.06,moving,"fixture/1"),Frame(3,now,settled,"fixture/1"),Frame(4,now+.07,settled,"fixture/1")]
        def capture():
            f=frames.pop(0) if len(frames)>1 else frames[0]
            if f.seq==4:video.recent=lambda:[(3,now,settled),(4,now+.07,settled)]
            return f
        dev.capture=AsyncMock(side_effect=capture)
        result=await dev.act(Observation(Frame(1,now-.12,a,"fixture/1"),[],"fixture",(),{},pixels=a.size),"T 250 400",lambda:True,Mock())
        self.assertTrue(result.startswith("已派发"))
        dev.touch.gesture.assert_awaited_once()


class TraceTests(unittest.TestCase):
    def test_repeated_source_references_one_lossless_frame(self):
        with tempfile.TemporaryDirectory() as root:
            trace=ActionTrace(root)
            frame=Frame(1,2.5,fixture(),"fixture/1")
            trace.record("first",frames={"source":frame})
            trace.record("second",frames={"source":frame})
            trace.close()
            rows=[json.loads(s) for s in (trace.path/"events.jsonl").read_text().splitlines()]
            self.assertEqual(rows[1]["source"]["file"],rows[2]["source"]["file"])
            self.assertEqual(len(list((trace.path/"frames").glob("*.png"))),1)

    def test_export_contains_exact_frames_raw_output_and_completeness(self):
        import zipfile
        with tempfile.TemporaryDirectory() as root:
            trace=ActionTrace(Path(root)/"traces")
            a=fixture();f=Frame(3,2.5,a,"fixture/1")
            trace.record("proposal",raw="T 250 400",request=7)
            trace.record("preflight",request=7,frames={"source":f,"decision":f},match=dict(state="same",reason="target_unchanged"))
            trace.export(Path(root)/"export.zip")
            trace.close()
            rows=[json.loads(s) for s in (trace.path/"events.jsonl").read_text().splitlines()]
            row=rows[-1]
            self.assertEqual(Image.open(trace.path/row["source"]["file"]).tobytes(),a.tobytes())
            self.assertTrue(json.loads((trace.path/"status.json").read_text())["complete"])
            self.assertEqual(rows[1]["raw"],"T 250 400")
            with zipfile.ZipFile(Path(root)/"export.zip") as archive:
                self.assertTrue(any(p.endswith("index.html") for p in archive.namelist()))

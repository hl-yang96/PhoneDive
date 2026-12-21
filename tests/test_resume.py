import time
import unittest
from dataclasses import replace

from PIL import Image, ImageDraw

from phonedive.duplex import Frame, parse, run
from phonedive.resume import Resume, split_visit


class ResumeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        image = Image.new("RGB", (300, 600), "white")
        draw = ImageDraw.Draw(image)
        for y in range(40, 500, 100):
            draw.rectangle((40, y, 175, y + 50), fill="black")
        self.frame = Frame(0, time.monotonic(), image, "list")
        self.fresh = replace(self.frame, seq=2)
        self.r = Resume(self.frame, "T 130 90", "T 130 190")

    def test_parse(self):
        self.assertEqual(split_visit("V 130 90 130 190"), ("T 130 90", "T 130 190"))
        self.assertEqual(split_visit("V 130 90 N"), ("T 130 90", "N"))
        self.assertEqual(
            parse("V 130 90 130 190|one list"), ("V 130 90 130 190", "one list")
        )
        for bad in [
            "V 130 90 130 190|x|y",
            "V 130 90 130 190|" + "x" * 801,
            "V 130 90|note 130 190",
            "V 5 6 7",
            "V 1 2 B",
            "V 3 5 I user",
            "V 1 2 3 4|text",
            "V 1 2 3 4 5 6",
        ]:
            with self.assertRaises(ValueError):
                parse(bad)

    def test_motion(self):
        self.assertTrue(self.r.matches(self.fresh))
        for f in [
            self.frame,
            replace(self.fresh, window="changed"),
            replace(self.fresh, image=self.fresh.image.resize((300, 601))),
        ]:
            self.assertFalse(self.r.matches(f))
        self.assertFalse(
            replace(self.r, origin=replace(self.frame, stamp=0)).matches(self.fresh)
        )
        self.assertFalse(replace(self.r, command="T 130 90").matches(self.fresh))
        self.assertFalse(replace(self.r, command="T 255 190").matches(self.fresh))
        im = self.frame.image.copy()
        ImageDraw.Draw(im).rectangle((129, 189, 135, 195), fill="white")
        self.assertFalse(self.r.matches(replace(self.fresh, image=im)))

    async def test_navigation(self):
        for target, back, changed, expected in [
            ("130 190", "B|seen", False, ["T 130 90", "B", "T 130 190"]),
            ("N", "B|seen", False, ["T 130 90", "B", "N"]),
            ("130 190", "B", False, ["T 130 90", "B"]),
            ("130 190", "B|seen", True, ["T 130 90", "B"]),
        ]:
            await self.check_navigation(target, back, changed, expected)

    async def test_window_changes_after_feedback(self):
        await self.check_navigation(
            "130 190", "B|seen", False, ["T 130 90", "B", "T 130 190"], delayed=True
        )
        await self.check_navigation(
            "130 190", "B|seen", True, ["T 130 90", "B"], delayed=True
        )

    async def check_navigation(self, target, back, changed, expected, delayed=False):
        calls = []
        events = []
        frame = self.frame

        class Session:
            observed = 0

            def latest(self):
                if delayed and len(calls) > self.observed:
                    return replace(
                        frame,
                        seq=len(calls),
                        window="list" if len(calls) == 1 else "detail",
                    )
                win = (
                    "detail"
                    if len(calls) == 1
                    else ("overlay" if changed and calls else "list")
                )
                return replace(frame, seq=len(calls), window=win)

            async def observe(self, base):
                self.observed = len(calls)
                return self.latest()

            async def resume_checked(self, f, reservation):
                return await self.act(f, reservation.command)

            async def act(self, f, cmd):
                calls.append(cmd)
                return True

            async def settle(self):
                pass

            async def valid(self, f, cmd):
                return True

        async def review(*_):
            return "OK"

        async def plan(im, h, b):
            yield (
                f"V 130 90 {target};"
                if not calls
                else (back + ";" if len(calls) == 1 else "F done;")
            )

        result = await run(
            Session(),
            plan,
            "duplex",
            6,
            lambda n, **kw: events.append(n),
            reviewer=review,
            resume=True,
        )
        self.assertEqual(result, "F done")
        self.assertEqual(calls, expected)
        self.assertEqual(events.count("resume_applied"), int(len(expected) == 3))

    async def test_explicit_multiple_returns(self):
        frame = self.frame
        calls = []

        class Session:
            def latest(self):
                return replace(
                    frame,
                    seq=len(calls),
                    window="detail" if len(calls) % 2 and calls[-1] != "N" else "list",
                )

            async def observe(self, base):
                return self.latest()

            async def settle(self):
                pass

            async def valid(self, f, cmd):
                return True

            async def act(self, f, cmd):
                calls.append(cmd)
                return True

            async def resume_checked(self, f, reservation):
                assert reservation.matches(f)
                return await self.act(f, reservation.command)

        async def plan(im, h, b):
            if not calls:
                yield "V 130 90 130 190 130 290 N;"
            elif calls[-1] == "N":
                yield "F done;"
            else:
                yield "B|seen;"

        async def review(*_):
            return "OK"

        self.assertEqual(
            await run(
                Session(),
                plan,
                "duplex",
                10,
                lambda *a, **k: None,
                reviewer=review,
                resume=True,
            ),
            "F done",
        )
        self.assertEqual(
            calls, ["T 130 90", "B", "T 130 190", "B", "T 130 290", "B", "N"]
        )

    def test_long_list_limits(self):
        for s in (
            "V 10 110 10 210 10 310 10 410 N",
            "V 30 100 30 200 30 100",
            "V 30 100 N 30 200",
        ):
            with self.assertRaises(ValueError):
                parse(s)

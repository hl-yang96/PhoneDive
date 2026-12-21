import asyncio
import unittest

from phonedive.hedge import hedged


class HedgeTest(unittest.IsolatedAsyncioTestCase):
    async def test_never_mix_or_repeat(self):
        calls, closed, events = [], [], []

        async def source():
            idx = len(calls)
            calls.append(idx)
            try:
                if not idx:
                    await asyncio.sleep(5)
                yield f"{idx} first"
                yield f"{idx} end"
            finally:
                closed.append(idx)

        result = [
            t async for t in hedged(source, 0.015, lambda s, **k: events.append(s))
        ]
        self.assertEqual(result, ["1 first", "1 end"])
        self.assertEqual(sorted(closed), [0, 1])
        self.assertEqual(events, ["hedge_start", "hedge_winner"])

    async def test_fast_response_never_duplicated(self):
        calls = []

        async def source():
            calls.append(1)
            yield "X "
            await asyncio.sleep(0.02)
            yield "blocked;"

        self.assertEqual(
            [t async for t in hedged(source, 0.01, self.fail)], ["X ", "blocked;"]
        )
        self.assertEqual(len(calls), 1)

    async def test_cancel_both_before_first_output(self):
        closed = []
        both = asyncio.Event()
        started = []

        async def source():
            started.append(1)
            if len(started) == 2:
                both.set()
            try:
                await asyncio.sleep(5)
                yield "T 2 2;"
            finally:
                closed.append(1)

        g = hedged(source, 0.01, lambda *a, **k: None)
        t = asyncio.create_task(anext(g))
        await asyncio.wait_for(both.wait(), 0.5)
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
        self.assertEqual(len(closed), 2)

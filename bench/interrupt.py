"""Live VLM race. A simulated viewer changes while a real request is in flight."""

import asyncio
import json
import sys
import time

import httpx
from PIL import ImageOps
from visual import Catalog

from phonedive.duplex import run, stream


class Switch(Catalog):
    def __init__(self):
        super().__init__(74)
        self.pages[1] = ImageOps.invert(self.pages[1])
        self.sent = []

    async def act(self, origin, cmd):
        if not await self.valid(origin, cmd):
            return False
        self.sent.append((origin.seq, self.idx))
        return await super().act(origin, cmd)

    async def settle(self):
        await asyncio.sleep(0.09)


async def trial(model, mode):
    d = Switch()
    start = time.monotonic()
    events = []

    def log(name, **kw):
        events.append(
            dict(ms=round(1000 * (time.monotonic() - start)), event=name, **kw)
        )

    async def interrupt():
        await asyncio.sleep(0.08)
        d.idx = 1
        log("screen_changed")

    async with httpx.AsyncClient(trust_env=False, timeout=25) as client:

        def plan(im, h, b):
            return stream(
                client,
                model,
                True,
                im,
                "Scroll down by one page using N; and report an offer on the new screen.",
                h,
                b,
                True,
            )

        job = asyncio.create_task(interrupt())
        try:
            await run(d, plan, mode, 2, log)
        except (ValueError, RuntimeError) as exc:
            log("stop", reason=str(exc))
        finally:
            await job
    second = next(
        (e["ms"] for e in events if e["event"] == "observe" and e["epoch"] == 1), None
    )
    switch = next(e["ms"] for e in events if e["event"] == "screen_changed")
    print(
        json.dumps(
            {
                "mode": mode,
                "reobserve_ms": None if second is None else second - switch,
                "events": events,
                "sent": d.sent,
            }
        ),
        flush=True,
    )


async def main(model):
    for mode in ("base", "duplex", "duplex", "base", "base", "duplex"):
        await trial(model, mode)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))

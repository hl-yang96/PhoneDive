"""A local visual-only fixture. The grader never supplies data to the planner."""

import asyncio
import json
import random
import sys
import time

import httpx
from PIL import Image, ImageDraw, ImageFont

from phonedive.duplex import Frame, run, stream


class Catalog:
    def __init__(self, seed):
        self.idx = 0
        self.pages = []
        rng = random.Random(seed)
        self.data = list(zip("ABCDEFGH", rng.sample(range(12, 95), 8)))
        for i in range(4):
            im = Image.new("RGB", (448, 640), "white")
            d = ImageDraw.Draw(im)
            font = ImageFont.truetype("Arial.ttf", 34)
            d.rectangle((0, 0, 448, 110), "#163255")
            d.text((30, 36), f"Offers     {i + 1} / 4", "white", font)
            for j, (name, price) in enumerate(self.data[i * 2 : i * 2 + 2]):
                d.text(
                    (40, 180 + j * 130), f"Item {name}      $ {price}", "black", font
                )
            d.text((28, 520), "Swipe for next page", "#214a89", font)
            self.pages.append(im)
        self.visited = set()

    def latest(self):
        return Frame(self.idx, time.monotonic(), self.pages[self.idx], "catalog")

    async def observe(self, base):
        self.visited.add(self.idx)
        return self.latest()

    async def valid(self, origin, cmd):
        return self.idx == origin.seq

    async def act(self, origin, cmd):
        if cmd not in ("N", "P", "W"):
            raise RuntimeError("unsupported fixture action")
        self.idx = max(0, min(3, self.idx + {"N": 1, "P": -1, "W": 0}[cmd]))
        return True

    async def settle(self):
        await asyncio.sleep(0.09)


async def main(model, mode, seed):
    driver = Catalog(int(seed))
    task = "依次浏览全部四页，每次下翻前记下当前两件商品编号及价格。看完第四页后给出全部八件商品中价格最低的商品编号和价格，答案仅含大写字母、空格和整数。"
    start = time.monotonic()

    def log(name, **kw):
        print(
            json.dumps(dict(t=round(time.monotonic() - start, 4), event=name, **kw)),
            flush=True,
        )

    async with httpx.AsyncClient(trust_env=False, timeout=25) as c:

        def plan(im, h, b):
            return stream(c, model, True, im, task, h, b, True)

        def report(im, h):
            return stream(c, model, True, im, task, h, False, report=True)

        try:
            answer = await run(driver, plan, mode, 7, log, report)
        except (ValueError, RuntimeError, httpx.HTTPError, TimeoutError) as e:
            answer = type(e).__name__ + " " + str(e)
    k, v = min(driver.data, key=lambda t: t[1])
    log(
        "grade",
        answer=answer,
        expected=f"F {k} {v}",
        pages=len(driver.visited),
        success=len(driver.visited) == 4
        and answer in (f"F {k} {v}", f"REPORT {k} {v}"),
    )


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))

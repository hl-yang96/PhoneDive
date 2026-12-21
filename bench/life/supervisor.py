"""Local supervision for the optional three-item cart experiment."""

import asyncio
import re
import sys
import time

from phonedive.agent import protect

TAOBAO = "com.taobao.taobao"


def target(rows, cmd, size=None):
    """Only remove the exact cart label hit. Preserve all neighbouring hazards."""
    _, x, y = cmd.split()
    matches = []
    for row in rows:
        left, top, right, bottom = row["bounds"]
        label = row["text"].replace(" ", "")
        if label == "购物车" and size:
            # Navigation icon directly above the text in the bottom tab bar.
            # Require its neighbours. Do not enlarge an add-to-cart target.
            w, h = size
            tabs = {
                r["text"].strip()
                for r in rows
                if abs(r["bounds"][1] - top) <= h * 0.012
            }
            if (
                top >= h * 0.91
                and right - left <= w * 0.14
                and {"消息", "我的淘宝"} <= tabs
            ):
                top -= round(h * 0.026)
        if left <= int(x) <= right and top <= int(y) <= bottom:
            if re.fullmatch(r"加入购物车|加购|购物车", label):
                matches.append(row)
    if len(matches) != 1:
        return None
    return matches[0]


async def read_decision():
    loop = asyncio.get_running_loop()
    answer = loop.create_future()
    fd = sys.stdin.fileno()

    def read():
        loop.remove_reader(fd)
        if not answer.done():
            answer.set_result(sys.stdin.readline().strip())

    loop.add_reader(fd, read)
    try:
        return await asyncio.wait_for(answer, 18)
    finally:
        loop.remove_reader(fd)


class Supervisor:
    def __init__(self, folder, log):
        self.folder = folder
        self.log = log
        self.approved = set()

    async def check(self, frame, rows, cmd):
        protect(rows, "F")
        label = target(rows, cmd, frame.image.size)
        try:
            protect([r for r in rows if r is not label], cmd)
        except RuntimeError:
            # Private local evidence only. Do not capture a verification page.
            frame.image.save(self.folder / "declined.png")
            _, x, y = cmd.split()
            self.log("cart_refused", seq=frame.seq, x=int(x), y=int(y))
            raise
        if not sys.stdin.isatty():
            raise RuntimeError("interactive supervision required")
        # Never accept input from the agent, a file, or a remote control channel.
        frame.image.save(self.folder / "review.png")
        print("Inspect review.png and the live phone.", frame.seq, cmd, file=sys.stderr)
        print(
            "Enter VIEW for navigation or ADD <unique model> for a verified single item. Otherwise stop.",
            file=sys.stderr,
            flush=True,
        )
        start = time.monotonic()
        try:
            answer = await read_decision()
        finally:
            self.log("supervision", seconds=round(time.monotonic() - start, 3))
        if answer == "VIEW" and (
            not label or label["text"].replace(" ", "") == "购物车"
        ):
            self.log("supervised_view")
        elif (
            label
            and label["text"].replace(" ", "") in {"加入购物车", "加购"}
            and re.fullmatch(r"ADD [\w-]{2,32}", answer)
            and len(self.approved) < 3
            and answer.casefold() not in self.approved
        ):
            self.approved.add(answer.casefold())
            self.log("supervised_add", count=len(self.approved))
        else:
            raise RuntimeError("supervisor stopped")

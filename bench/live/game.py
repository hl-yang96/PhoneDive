"""Public game, fresh mobile Chrome context, visual-only swipes. No DOM or game state access."""

import asyncio
import base64
import io
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

import httpx
from PIL import Image
from playwright.async_api import async_playwright

clock = time.monotonic
TASK = "在真实2048游戏中合成至少128方块，尽量少用时间，保持大方块在角落。达到后立即停手，读出分数和最大方块。不得用撤销、重置、道具、脚本或访问内部状态。"


class Game:
    def __init__(self, root, task=TASK):
        self.task = task
        self.root = root
        self.root.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.n = 0
        self.start = clock()
        self.lock = asyncio.Lock()

    def log(self, name, **kw):
        with (self.root / "trace.jsonl").open("a") as f:
            print(
                json.dumps(dict(t=round(clock() - self.start, 4), event=name, **kw)),
                file=f,
            )

    async def snap(self):
        data = await self.page.screenshot(type="png")
        self.n += 1
        self.im = Image.open(io.BytesIO(data)).convert("RGB")
        file = self.root / f"{self.n:04}.png"
        file.write_bytes(data)
        self.log("frame", seq=self.n)
        return file.name

    async def swipe(self, key):
        if not self.page.url.startswith("https://play2048.co/"):
            raise RuntimeError("left game")
        dx, dy = {"U": (0, -95), "D": (0, 95), "L": (-95, 0), "R": (95, 0)}[key]
        self.log("swipe", key=key)
        for i in range(4):
            await self.cdp.send(
                "Input.dispatchTouchEvent",
                {
                    "type": "touchStart" if i == 0 else "touchMove",
                    "touchPoints": [{"x": 200 + dx * i / 3, "y": 345 + dy * i / 3}],
                },
            )
            await asyncio.sleep(0.011)
        await self.cdp.send(
            "Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []}
        )
        await asyncio.sleep(0.165)

    async def handle(self, r, w):
        try:
            args = "".join(json.loads(await r.readline())).upper()
            if len(args) > 8 or any(c not in "UDLR" for c in args):
                raise ValueError("UDLR only, max 8")
            async with self.lock:
                for key in args:
                    await self.swipe(key)
                out = {"images": [await self.snap()]}
        except Exception as e:  # noqa: BLE001 - report failure to the isolated client
            out = {"error": str(e)}
        w.write(json.dumps(out).encode() + b"\n")
        await w.drain()
        w.close()

    async def codex(self, task=None, *, direct_key=None):
        shutil.copy(Path(__file__).with_name("phone.py"), self.root)
        prompt = (
            task
            or self.task
            + "\n终端 python3 phone.py 截图，python3 phone.py LDRU 可一次连续滑动多次并自动截图，UDLR分别代表上、下、左、右，最多8次。用view_image看返回的PNG。仅可调用上述接口和看图，禁止读其他文件或联网。根据画面自主决策。直接执行，最终回复分数和最大方块。"
        )
        async with await asyncio.start_unix_server(
            self.handle, path=str(self.root / "phone.sock")
        ):
            with (
                tempfile.TemporaryDirectory() as isolated,
                (self.root / "codex.jsonl").open("w") as out,
                (self.root / "stderr").open("w") as err,
            ):
                env = {
                    k: v
                    for k, v in os.environ.items()
                    if k not in ("OPENAI_API_KEY", "PYTHONPATH", "CODEX_API_KEY")
                }
                if direct_key:
                    env = {
                        k: v
                        for k, v in env.items()
                        if k in ("PATH", "HOME", "TMPDIR", "LANG")
                    }
                    env.update(CODEX_HOME=isolated, CODEX_API_KEY=direct_key)
                proc = await asyncio.create_subprocess_exec(
                    "codex",
                    "exec",
                    "--ephemeral",
                    "--no-subagents",
                    "--ignore-user-config",
                    "--skip-git-repo-check",
                    "-s",
                    "workspace-write",
                    "-c",
                    "sandbox_workspace_write.network_access=true",
                    "-m",
                    "gpt-6.1-terra",
                    "-c",
                    'model_reasoning_effort="none"',
                    "--json",
                    "-o",
                    "result.txt",
                    prompt,
                    cwd=self.root,
                    stdout=out,
                    stderr=err,
                    env=env,
                )
                try:
                    await proc.wait()
                finally:
                    if proc.returncode is None:
                        proc.kill()
                        await proc.wait()
            return (self.root / "result.txt").read_text().strip()

    async def play(self):
        from phonedive.gestures import play

        async with httpx.AsyncClient(
            http2=True,
            headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
            timeout=httpx.Timeout(9, connect=7),
        ) as client:
            return await play(client, self, self.task)

    async def run(self, mode):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="chrome", headless=True)
            ctx = await browser.new_context(
                viewport={"width": 400, "height": 800},
                device_scale_factor=1.5,
                is_mobile=True,
                has_touch=True,
            )
            self.page = await ctx.new_page()
            self.cdp = await ctx.new_cdp_session(self.page)
            try:
                await self.page.goto(
                    "https://play2048.co/", wait_until="domcontentloaded", timeout=30000
                )
                await asyncio.sleep(2)
                await self.snap()
                # Only dismiss the tutorial when the expected dark circular close control is visible.
                if (
                    max(self.im.getpixel((517, 13))) < 110
                    and min(self.im.getpixel((545, 17))) > 150
                ):
                    await self.page.touchscreen.tap(350, 12)
                    await asyncio.sleep(0.35)
                await self.snap()
                if mode == "preview":
                    return
                self.start = clock()
                self.log("start", mode=mode, task=self.task)

                def capture(e):
                    asyncio.create_task(
                        self.cdp.send(
                            "Page.screencastFrameAck", {"sessionId": e["sessionId"]}
                        )
                    )
                    (self.root / f"v{clock() - self.start:010.4f}.jpg").write_bytes(
                        base64.b64decode(e["data"])
                    )

                self.cdp.on("Page.screencastFrame", capture)
                await self.cdp.send(
                    "Page.startScreencast",
                    {
                        "format": "jpeg",
                        "quality": 80,
                        "maxWidth": 400,
                        "maxHeight": 800,
                        "everyNthFrame": 2,
                    },
                )
                try:
                    result = await asyncio.wait_for(
                        self.codex() if mode == "codex" else self.play(), 600
                    )
                    self.log("answer", text=result)
                finally:
                    self.log("end")
                    await self.cdp.send("Page.stopScreencast")
                    await self.snap()
            finally:
                await ctx.close()
                await browser.close()
                self.log("reset", context="disposed")


if __name__ == "__main__":
    import argparse

    os.umask(0o077)
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["codex", "stream", "preview"])
    ap.add_argument("root", type=Path)
    ap.add_argument("--goal", choices=["128", "256", "512"], default="128")
    a = ap.parse_args()
    asyncio.run(Game(a.root.resolve(), TASK.replace("128", a.goal)).run(a.mode))

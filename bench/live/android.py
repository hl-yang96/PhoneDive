"""One leased foreground device. Both controllers share a checked, single-action surface."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import signal
import time
from pathlib import Path

import httpx
from game import Game
from turn_game import CODEX_SUFFIX, INSTRUCTIONS, TurnGame, validate_game_action

from phonedive.agent import Android
from phonedive.device import CACHE, Phone, server
from phonedive.duplex import parse, run, stream
from phonedive.record import Recording
from phonedive.reset import acquire_trial
from phonedive.review import check_answer
from phonedive.video import Video


def cli_command(text):
    """Parse without touching the device. Only W accepts a bounded delay."""
    if re.fullmatch(r"W [1-5]", text):
        return "W", "", int(text[-1])
    cmd, result = parse(text)
    return cmd, result, 0


class Real(Game):
    async def handle(self, r, w):
        stage = "input"
        try:
            if self.blocked:
                raise RuntimeError("blocked")
            text = " ".join(json.loads(await r.readline())).strip()
            async with self.lock:
                refused = False
                stale = False
                if text:
                    try:
                        cmd, result, delay = cli_command(text)
                    except ValueError:
                        self.log("syntax_error")
                        w.write(json.dumps({"syntax": True}).encode() + b"\n")
                        await w.drain()
                        w.close()
                        return
                    if delay:
                        await asyncio.sleep(delay)
                    if self.turn_game:
                        validate_game_action(cmd)
                    if cmd.startswith("C "):
                        self.log("calculation")
                        w.write(
                            json.dumps({"value": result, "images": []}).encode() + b"\n"
                        )
                        await w.drain()
                        w.close()
                        return
                    if not self.current or not await self.device.act(self.current, cmd):
                        refused = True
                        stale = bool(
                            self.current
                            and cmd.startswith("T ")
                            and self.device.stale_before_dispatch
                            and not getattr(self.device, "supervised_cart", False)
                        )
                        self.log("reject", op=cmd[0], stale=stale)
                    else:
                        stage = "settle_after_action"
                        self.log("action", op=cmd[0])
                        await self.device.settle()
                stage = "observation"
                self.current = await self.device.observe(True)
                self.n += 1
                name = f"{self.n:04}.png"
                self.current.image.save(self.root / name)
                self.log("frame", seq=self.current.seq)
                out = {"images": [name], "refused": refused, "stale": stale}
                if getattr(self, "deadline", None):
                    out["remaining"] = max(0, int(self.deadline - time.monotonic()))
        except Exception as exc:  # noqa: BLE001 - stop on any controller failure
            self.log("blocked", reason=type(exc).__name__, stage=stage)
            out = {"error": "Stopped: " + type(exc).__name__}
            self.blocked = True
        w.write(json.dumps(out).encode() + b"\n")
        await w.drain()
        w.close()

    async def execute(self, a):
        self.turn_game = a.turn_game
        self.current = None
        self.blocked = False
        p = Phone(a.serial, a.package)
        with p.lease():
            marker = CACHE / (
                "pending-" + hashlib.sha256(a.serial.encode()).hexdigest() + ".json"
            )
            acquire_trial(p, a.state, a.series, marker)
            p.check()
            p.display = p.png().size
            with Video(a.serial, server(), size=1280, control=True) as video:
                args = (p, video, str(CACHE / "vision-v1"), self.log)
                self.device = (
                    TurnGame(*args, steps=a.steps) if a.turn_game else Android(*args)
                )
                self.device.page_backend = a.page_backend
                self.device.refresh_idle = a.refresh_idle
                with Recording(video, self.root / "capture.mp4"):
                    self.start = time.monotonic()
                    self.log(
                        "start",
                        mode=a.mode,
                        turn_game=a.turn_game,
                        step_limit=a.steps,
                        task_hash=hashlib.sha256(a.task.encode()).hexdigest(),
                        page_backend=a.page_backend,
                        refresh_idle=a.refresh_idle,
                        review=a.review,
                        hedge_after=a.hedge_after,
                        resume=a.resume,
                        synthesize=a.synthesize,
                    )
                    try:
                        if a.mode == "codex":
                            prompt = (
                                a.task
                                + "\n已取得设备使用权。只使用终端 python3 phone.py 获取当前画面，用 view_image 读取。python3 phone.py T x y 点击，N 下翻，P 上翻，B 返回，I 搜索词 替换已聚焦搜索栏，W 等待。每次自动截图，坐标使用返回图片的像素。数字计算请使用 python3 phone.py C median 2 4 6 8，操作可选 sum median mean min max product difference。计算器不动手机。条件价和已确认总价分开。请直接完成，禁止访问其他文件、联网、调用别的工具控制设备。只读查询，禁止付款、下单、发送、收藏及任何修改。遇验证、异常或接口阻止立即停止。"
                            )
                            if a.turn_game:
                                prompt = a.task + "\n" + CODEX_SUFFIX
                            answer = await self.codex(prompt)
                        else:
                            async with httpx.AsyncClient(
                                http2=True,
                                headers={
                                    "Authorization": "Bearer "
                                    + os.environ["OPENAI_API_KEY"]
                                },
                                timeout=30,
                            ) as client:

                                def plan(im, h, b):
                                    return stream(
                                        client,
                                        "gpt-6.1-terra",
                                        False,
                                        im,
                                        a.task,
                                        h,
                                        b,
                                        instructions=INSTRUCTIONS
                                        if a.turn_game
                                        else None,
                                        synthesize=a.synthesize,
                                        resume=a.resume,
                                    )

                                async def review(h, answer, images):
                                    return await check_answer(
                                        client,
                                        "gpt-6.1-terra",
                                        a.task,
                                        h,
                                        answer,
                                        images,
                                        synthesize=a.synthesize,
                                    )

                                answer = await run(
                                    self.device,
                                    plan,
                                    "duplex",
                                    a.steps,
                                    self.log,
                                    reviewer=review if a.review else None,
                                    hedge_after=a.hedge_after,
                                    resume=a.resume,
                                )
                        (self.root / "result.txt").write_text(answer)
                    finally:
                        self.log("end")
                        await self.device.stop_precheck()
                        if self.device.audit:
                            await asyncio.gather(
                                self.device.audit, return_exceptions=True
                            )


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["codex", "duplex"])
    ap.add_argument("serial")
    ap.add_argument("package")
    ap.add_argument("out", type=Path)
    ap.add_argument("task")
    ap.add_argument("--state", type=Path, required=True)
    ap.add_argument("--series", type=Path, required=True)
    ap.add_argument("--page-backend", choices=["adb", "scrcpy"], default="adb")
    ap.add_argument("--review", action="store_true")
    ap.add_argument("--refresh-idle", action="store_true")
    ap.add_argument("--steps", type=int, default=55)
    ap.add_argument("--synthesize", action="store_true")
    ap.add_argument(
        "--hedge-after",
        type=float,
        help="seconds to wait for first output before one extra cloud request",
    )
    ap.add_argument("--resume-list", dest="resume", action="store_true")
    ap.add_argument(
        "--turn-game",
        action="store_true",
        help="supervised single-player game, tap and wait only",
    )
    a = ap.parse_args()
    if a.steps < 1:
        ap.error("positive step count required")
    if a.turn_game and (
        a.synthesize or a.review or a.resume or a.hedge_after is not None
    ):
        ap.error("game runs require direct play without list or review options")
    if a.resume and not a.synthesize:
        ap.error("--resume-list requires --synthesize")
    if a.hedge_after is not None and (
        not 0.5 <= a.hedge_after <= 15
        or a.mode != "duplex"
        or getattr(a, "local", False)
    ):
        ap.error("hedging requires cloud duplex, 0.5 to 15 seconds")
    if a.synthesize and (not a.review or a.mode != "duplex"):
        ap.error("--synthesize requires duplex --review")

    # Background shells may ignore SIGINT. Cancel the owner so its recording,
    # child process, and device lock unwind even when run as a background job.
    async def supervised():
        loop = asyncio.get_running_loop()
        owner = asyncio.current_task()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, owner.cancel)
        try:
            await asyncio.wait_for(Real(a.out.resolve()).execute(a), 720)
        finally:
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)

    asyncio.run(supervised())

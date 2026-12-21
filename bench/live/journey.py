"""Supervised, exploratory multi-app benchmark. No in-app navigation scripts."""

import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import httpx
from android import Real
from edge_motion import header_only

from phonedive.agent import Android, CaptureTransition, inspect_screen, protect
from phonedive.device import CACHE, Phone, server
from phonedive.duplex import RULE, run, stream
from phonedive.record import Recording
from phonedive.reset import snapshot
from phonedive.video import Video


class TravelPhone(Android):
    def __init__(self, *args, apps, out):
        super().__init__(*args)
        self.apps = apps
        self.out = out
        self.n = 0
        self.refresh_idle = True
        self.page_backend = "adb"

    async def observe(self, base):
        frame = await super().observe(base)
        self.n += 1
        frame.image.save(self.out / f"seen-{self.n:04}.png")
        self.event("screen", app=self.apps.index(self.p.package), index=self.n)
        return frame

    async def valid(self, f, cmd):
        if await super().valid(f, cmd):
            return True
        if (
            not cmd.startswith("T ")
            or self.pending_resume
            or time.monotonic() - f.stamp >= 22
        ):
            return False
        try:
            current = await asyncio.to_thread(self.fresh)
        except CaptureTransition:
            return False
        if not header_only(f, current, cmd):
            return False
        rows = await asyncio.to_thread(inspect_screen, current.image, self.tool)
        protect(rows, cmd)
        if not await super().valid(current, cmd) or time.monotonic() - f.stamp >= 22:
            return False
        if self.dispatch_frame is None or not header_only(f, self.dispatch_frame, cmd):
            return False
        self.event("header_rechecked")
        return True

    async def settle(self):
        try:
            await super().settle()
        except RuntimeError as err:
            if str(err) != "screen did not settle":
                raise
            self.window = await asyncio.to_thread(self.focus)
            self.event("animation_reobserve")

    async def act(self, f, cmd):
        if cmd in ("A 0", "A 1"):
            protect(await self.audit, cmd)
            if not await self.valid(f, cmd):
                return False
            target = self.apps[int(cmd[-1])]
            if self.p.package == target:
                return False
            component = (
                (
                    await asyncio.to_thread(
                        self.p.adb,
                        "shell",
                        "cmd",
                        "package",
                        "resolve-activity",
                        "--brief",
                        target,
                    )
                )
                .decode()
                .strip()
                .splitlines()[-1]
            )
            if not component.startswith(target + "/"):
                raise RuntimeError("app unavailable")
            self.event("app_switch", target=int(cmd[-1]))
            await asyncio.to_thread(
                self.p.adb,
                "shell",
                "am",
                "start",
                "-W",
                "-a",
                "android.intent.action.MAIN",
                "-c",
                "android.intent.category.LAUNCHER",
                "-f",
                "0x10200000",
                "-n",
                component,
            )
            self.p.package = target
            self.p.window = None
            await asyncio.sleep(0.5)
            await asyncio.to_thread(self.focus)
            return True
        if cmd == "W":
            await asyncio.sleep(0.45)
        return await super().act(f, cmd)


HINT = """当前由你自主在携程、高德两个应用内查资料。不猜坐标，不操作个人资料。A 0 切换到携程，A 1 切换到高德。在首页再按返回会离开应用，请避免。只操作公开查询，禁止进入订单和账户、订购、分享、领券或授权。按屏幕像素点击，先确认日期和城市，注意价格是否属于指定日期。无需搜历史词，自己输入目的地。遇到真实的账号风险警告或强制验证，立即停止并逐字引用原文。普通通知或优惠都不是验证。按机票、住宿、门票、高德四段推进，机票先完成乌鲁木齐晚去晚回和一个备选班次，之后先查住宿和地图，时间充裕才扩展其他城市。机票列表可以使用时间排序。每段查询得到足够事实就推进。勿使用历史记录捷径。酒店只取日期人数相符的列表价，注明优惠限制，避免进入自动播放视频的详情。每段都要完成，不能在查完一项后提前交付。"""
CLI = """只允许用终端 python3 phone.py 获取当前截图，再用 view_image 查看。执行 python3 phone.py T x y 点击，B 返回，I 搜索词 替换聚焦的输入框，N 下一页，P 上一页，W 等待，A 0 或 A 1 切应用。每次自动截图，必须用 view_image 看图再继续。禁止其他命令、读其他文件、联网。直接执行，不输出过程说明。最后回答仅给行程纯文本，资料不足也列出已核实的进展和缺项。"""
RULES = (
    RULE.replace("a single Android app", "two Android apps").split(
        "For read-only navigation"
    )[0]
    + """
A 0; switch to Ctrip. A 1; switch to Amap. Exactly one command per image. Append |facts before ; to record prices, names, dates and other findings before leaving. Avoid repeated taps. Include the next intent in notes when navigating. No purchases, account, permissions or settings. Stop on risk or verification with X reason; After searching each part, give F complete itinerary in Chinese; or clearly mark any missing info. Never invent values. Use ASCII semicolon for actions."""
)


class Journey(Real):
    async def start_run(self, mode, serial, apps, task):
        prior = []
        if os.environ.get("JOURNEY_RESUME"):
            prior = json.loads(Path(os.environ["JOURNEY_RESUME"]).read_text())
            if not isinstance(prior, list) or not all(
                isinstance(x, list)
                and len(x) == 2
                and all(isinstance(a, str) for a in x)
                for x in prior
            ):
                raise ValueError("bad history")
        guidance = HINT
        if os.environ.get("JOURNEY_SUPPLEMENT") == "1":
            guidance = HINT.split("按机票、住宿")[0]
        self.turn_game = False
        self.current = None
        self.blocked = False
        p = Phone(serial, apps[0])
        with p.lease():
            _state, im = snapshot(p, self.root / "initial", {}, [], "public")
            p.display = im.size
            with Video(serial, server(), size=1280, control=True) as video:
                self.device = TravelPhone(
                    p,
                    video,
                    str(CACHE / "vision-v1"),
                    self.log,
                    apps=apps,
                    out=self.root,
                )
                with Recording(video, self.root / "capture.mp4"):
                    self.start = time.monotonic()
                    self.log(
                        "start",
                        mode=mode,
                        task_hash=hashlib.sha256(task.encode()).hexdigest(),
                        model="gpt-6.1-terra",
                        exploratory=True,
                        resumed=len(prior),
                    )
                    try:
                        if mode == "codex":
                            answer = await self.codex(task + guidance + CLI)
                        elif mode == "duplex":
                            async with httpx.AsyncClient(
                                http2=True,
                                headers={
                                    "Authorization": "Bearer "
                                    + os.environ["OPENAI_API_KEY"]
                                },
                                timeout=35,
                            ) as client:

                                def plan(im, h, b):
                                    h = prior + h
                                    (self.root / "progress.json").write_text(
                                        json.dumps(h, ensure_ascii=False)
                                    )
                                    return stream(
                                        client,
                                        "gpt-6.1-terra",
                                        False,
                                        im,
                                        task + guidance,
                                        h,
                                        False,
                                        instructions=RULES,
                                    )

                                answer = await run(
                                    self.device, plan, "duplex", 180, self.log
                                )
                        else:
                            raise ValueError("invalid mode")
                        (self.root / "result.txt").write_text(answer)
                        self.log(
                            "draft",
                            chars=len(answer),
                            blocked=self.blocked or answer.startswith("X "),
                        )
                        if (
                            not self.blocked
                            and not answer.startswith("X ")
                            and (self.root.parent / "notes-consented").is_file()
                        ):
                            from journey_notes import save_new

                            await save_new(
                                self.device,
                                answer.removeprefix("F "),
                                mode,
                                self.root,
                                self.log,
                            )
                    finally:
                        self.log("end")
                        await self.device.stop_precheck()
                        if self.device.audit:
                            await asyncio.gather(
                                self.device.audit, return_exceptions=True
                            )


if __name__ == "__main__":
    os.umask(0o077)
    mode, serial, out, task = sys.argv[1:]
    runner = Journey(Path(out).resolve())
    asyncio.run(
        asyncio.wait_for(
            runner.start_run(
                mode,
                serial,
                ["ctrip.android.view", "com.autonavi.minimap"],
                Path(task).read_text(),
            ),
            1500,
        )
    )

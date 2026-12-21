"""Timed, single-controller real-phone benchmark. Run from the repository root."""

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "live"), str(HERE.parent / "live/phone-compare")]
from android import Real
from protocol import LIMIT, TASKS, VERSION, paired_prompt
from protocol import prompt as build_prompt
from supervisor import TAOBAO, Supervisor

from phonedive.codex_stream import CodexTransport
from phonedive.continuation import api_key
from phonedive.record import Recording
from phonedive.studio import CACHE, MODEL, Console, Phone, StudioDriver, Video, server
from phonedive.voice import LABELS


class Life(Real):
    async def run(self, a):
        spec = TASKS[a.case]
        apps = spec["apps"]
        places = json.loads(a.places.read_text(encoding="utf-8")) if a.places else {}
        if not a.paired:
            task = build_prompt(case=a.case, places=places)
        limit = 300 if a.rental_sprint else LIMIT
        if a.rental_sprint:
            task = (
                spec["goal"]
                + "\n统一起点是携程已填好取还条件的查询表单，不用重填。全程限时5分钟，约4分钟开始交付。优先在携程对比至少三辆，打开配置和保障对比、查看含费总价和可见费用明细，再用高德地图查同条件租车。不要在同一处反复尝试。遇需要登录的平台停止该平台查询，直接交付已查信息。遇风险或验证立即停手。缺项明示。限时内必须交付中文结果。最高保障可在基础总额上按三天加价估算，必须明确是估算。验收项："
                + "、".join(spec["checks"])
            )
        if a.paired:
            apps, task = paired_prompt(
                a.case,
                places,
                unavailable=("com.sankuai.meituan",) if a.meituan_blocked else (),
            )
            limit = 300
        gate = Supervisor(self.root, self.log) if a.case == "soy" else None
        if gate and not (a.supervise_cart and sys.stdin.isatty()):
            raise RuntimeError("Cart requires an interactive supervisor")
        p = Phone(a.serial, apps[0])
        log = self.log

        class Driver(StudioDriver):
            supervised_cart = bool(gate)

            async def valid(self, frame, cmd):
                valid = await super().valid(frame, cmd)
                if a.paired and cmd == "B" and not valid:
                    self.stale_before_dispatch = True
                    log("back_not_posted")
                return valid

            async def check_action(self, frame, rows, cmd):
                if a.case == "rental" and cmd.startswith("T "):
                    from phonedive.agent import protect

                    forbidden = (
                        "立即租",
                        "去租车",
                        "确认租车",
                        "预定",
                        "确认用车",
                        "立即用车",
                        "一键租",
                        "立即预约",
                        "确认预约",
                        "授权",
                        "锁定车辆",
                    )
                    controls = [
                        {**r, "text": "预订"}
                        for r in rows
                        if any(k in r["text"].replace(" ", "") for k in forbidden)
                    ]
                    if controls:
                        protect(controls, cmd)
                if gate and cmd.startswith("D "):
                    raise RuntimeError("wheel disabled in shopping trials")
                if gate and self.p.package == TAOBAO and cmd.startswith("T "):
                    await gate.check(frame, rows, cmd)
                    return
                await super().check_action(frame, rows, cmd)

            async def observe(self, base):
                frame = await super().observe(base)
                log("observation", app=apps.index(self.p.package), seq=frame.seq)
                return frame

        class Runner(Console):
            # Count real usage for discarded model calls when possible.
            # Detached readers can finish, but never issue a command.
            meter_retired = True

            def event(self, kind, **fields):
                log(kind, **fields)
                super().event(kind, **fields)

        with p.lease():
            p.check()
            p.display = p.png().size
            if not (CACHE / "vision-v1").is_file():
                raise ValueError("Launch Studio once before testing")
            with Video(p.serial, server(), size=1280, control=True) as v:
                r = Runner(p, v, None, str(CACHE / "vision-v1"), apps[1:])
                r.driver_class = Driver
                self.device = Driver(p, v, r.tool, self.log)
                self.device.apps = apps
                self.device.refresh_idle = True
                self.device.page_backend = "bounded"
                self.current = None
                self.turn_game = False
                self.blocked = False
                with Recording(v, self.root / "capture.mp4"):
                    self.start = time.monotonic()
                    self.deadline = self.start + limit
                    self.log(
                        "start",
                        case=a.case,
                        mode=a.mode,
                        provider=a.provider,
                        model=MODEL,
                        rescue_enabled=a.evidence_closeout,
                        protocol="paired-300-v1"
                        if a.paired
                        else "rental-300-v1"
                        if a.rental_sprint
                        else VERSION,
                        task_hash=hashlib.sha256(task.encode()).hexdigest(),
                    )
                    try:
                        async with asyncio.timeout(limit):
                            if a.mode == "codex":
                                cli = (
                                    "已取得测试手机使用权。只用终端 python3 phone.py 获取截图（第一步不加任何参数），view_image 查看返回PNG。python3 phone.py T x y 点击，N 下一页，P 上一页，W 等待或 W 2 等两秒，B 返回，I 搜索词 替换已聚焦搜索框，A 0 进入首个App，A 1 第二个，A 2 第三个。每次操作自动截图，必须查看返回图片再继续。不要自己写代码，禁止访问其他文件或联网，禁止读取用户账号资料、付款、下单、发送、设置、登录、标记、授权或领券。只查公开信息，未验证要明确。每轮会显示剩余时间。余时120秒以内优先交付，最晚剩60秒停止操作并立即写出完整答案。不使用历史记录捷径。画面刷新导致的旧点击丢弃可以核对新图后重新判断。遇验证、风险或工具报错 Stopped 立即停止，输出已查到的事实和缺项。现在开始执行，不用再询问。可用App依次为"
                                    + str(apps)
                                )
                                if a.rental_sprint:
                                    cli = cli.replace("余时120秒", "余时60秒").replace(
                                        "最晚剩60秒", "最晚剩35秒"
                                    )
                                answer = await self.codex(
                                    task + "\n" + cli,
                                    direct_key=api_key()
                                    if a.provider == "api"
                                    else None,
                                )
                            elif a.mode == "phonedive":
                                r.timeout = limit
                                await r.execute(task, a.provider, True)
                                answer = ""
                                while not r.messages.empty():
                                    row = r.messages.get_nowait()
                                    if "done" in row:
                                        log("declared", ok=row["status"] == "已完成")
                                        answer = row["done"]
                            else:
                                if a.mode == "freefall":
                                    from ffwrap import runff as controller
                                else:
                                    from lingerwrap import runlinger as controller
                                prompt = (
                                    task
                                    + '\n只通过截图操作手机上的公开信息。不要操作账号、权限、付款、订单、发消息或使用搜索历史捷径。遇验证或风险警告立即停止。Also use type "词" on focused search fields and open "package.name" for switching only among '
                                    + str([(pkg, LABELS.get(pkg)) for pkg in apps])
                                )

                                async def record(_request):
                                    log("api_http_request")

                                client_options = (
                                    {
                                        "headers": {
                                            "Authorization": "Bearer " + api_key()
                                        },
                                        "http2": True,
                                        "timeout": 32,
                                        "event_hooks": {"request": [record]},
                                    }
                                    if a.provider == "api"
                                    else {"transport": CodexTransport(log)}
                                )
                                async with httpx.AsyncClient(
                                    **client_options
                                ) as client:
                                    if a.evidence_closeout:
                                        from closeout import run_with_closeout

                                        answer = await run_with_closeout(
                                            controller,
                                            self.device,
                                            client,
                                            MODEL,
                                            prompt,
                                            task,
                                            log,
                                            self.deadline,
                                            self.root,
                                        )
                                    else:
                                        answer = await controller(
                                            self.device,
                                            client,
                                            MODEL,
                                            prompt,
                                            log,
                                            life=True,
                                            deadline=self.deadline
                                            if a.paired
                                            else None,
                                        )
                            (self.root / "result.txt").write_text(answer)
                    finally:
                        self.log("end", blocked=self.blocked)
                        await self.device.stop_precheck()
                        if self.device.audit:
                            await asyncio.gather(
                                self.device.audit, return_exceptions=True
                            )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["codex", "phonedive", "freefall", "linger"])
    parser.add_argument("case", choices=TASKS)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--apply", required=True, action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--places",
        type=Path,
        help="Private JSON with origin_a, origin_b and destination",
    )
    parser.add_argument("--supervise-cart", action="store_true")
    parser.add_argument("--rental-sprint", action="store_true")
    parser.add_argument("--paired", action="store_true")
    parser.add_argument(
        "--evidence-closeout",
        action="store_true",
        help="On controller stop only, separately charge one read-only evidence review.",
    )
    parser.add_argument(
        "--meituan-blocked",
        action="store_true",
        help="Keep a challenged source out of the paired rental trial",
    )
    parser.add_argument(
        "--provider",
        choices=["api", "codex"],
        help="Paired trials and PhoneDive default to direct OpenAI API.",
    )
    args = parser.parse_args()
    args.provider = args.provider or (
        "api" if args.paired or args.mode == "phonedive" else "codex"
    )
    if args.evidence_closeout and not (
        args.paired and args.mode in ("freefall", "linger") and args.provider == "api"
    ):
        parser.error("closeout requires a paired API desktop port")
    if args.meituan_blocked and not (args.paired and args.case == "rental"):
        parser.error("requires --paired rental")
    if args.paired and (args.rental_sprint or args.case not in ("rental", "date")):
        parser.error("--paired requires date or rental and excludes --rental-sprint")
    if args.provider == "api" and not api_key():
        parser.error(
            "Configure OPENAI_API_KEY or ~/.config/phonedive/openai.key (chmod 600). No Codex fallback."
        )
    if args.rental_sprint and args.case != "rental":
        parser.error("rental sprint requires rental")
    if args.case in ("lake", "date") and args.places is None:
        parser.error("--places is required")
    asyncio.run(Life(args.out.resolve()).run(args))

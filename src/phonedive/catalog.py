"""Run a supervised public catalog task against one preselected foreground app.

Run as phonedive-catalog. The operator must hold the device
lease, check the foreground app, and stop at any unexpected account UI.
Both models receive the task and screenshots. Local recordings are private.
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import time
from pathlib import Path
from unittest.mock import patch

from phonedive.agent import protect
from phonedive.record import Recording

from .bailian import DEEPSEEK, MODELS, Flash, anchors_for_frame
from .deepseek import DeepSeekReview
from .device import Phone, select, server
from .studio import MODEL, Console, StudioDriver, Video, packages, vision_tool


class Driver(StudioDriver):
    visual_evidence = True

    @staticmethod
    def public_rows(rows):
        if any(
            re.search(
                r"\d[＊*]{3}|联系人|证件要求|去支付|订单详情|用车人|\d{11}",
                r["text"].replace(" ", ""),
            )
            for r in rows
        ):
            raise RuntimeError("protected action")

    async def inspect_frame(self, frame):
        rows = await super().inspect_frame(frame)
        self.public_rows(rows)
        return rows

    def annotate(self, frame, rows):
        if not self.scroll_only and os.getenv("PHONEDIVE_LABEL_ANCHORS") == "1":
            frame.image.info["phonedive_anchors"] = anchors_for_frame(frame.image, rows)

    async def audit_candidate(self, frame, base, op):
        checked = await super().audit_candidate(frame, base, op)
        if (
            checked is not None
            and getattr(self, "share_ocr", False)
            and os.getenv("PHONEDIVE_LABEL_ANCHORS") == "1"
            and not self.scroll_only
        ):
            self.annotate(checked, await self.inspect_frame(checked))
        return checked

    async def observe(self, base):
        frame = await super().observe(base)
        rows = await self.audit
        self.public_rows(rows)
        self.annotate(frame, rows)
        self.event("observation", seq=frame.seq, app=0)
        return frame

    async def check_action(self, f, rows, cmd):
        if cmd.startswith("T "):
            protect(
                [
                    {
                        **r,
                        "text": "预订"
                        if re.search(
                            "我的订单|预约|预定|立即租|去租车|立即用车|立即选|去下单|确认用车",
                            r["text"],
                        )
                        else r["text"],
                    }
                    for r in rows
                ],
                cmd,
            )
        if not cmd.startswith(("W", "B", "T ", "N", "P")):
            raise RuntimeError("protected action")
        return await super().check_action(f, rows, cmd)


async def trial(args):
    model = args.actor
    task = args.task.read_text(encoding="utf-8").strip()
    if not task or (args.escalate and model == MODEL):
        raise ValueError("Require task text and a Flash actor for escalation")
    is_ds = model == DEEPSEEK
    env_key = "DEEPSEEK_API_KEY" if is_ds else "DASHSCOPE_API_KEY"
    if args.deepseek_planner and not os.getenv("DEEPSEEK_API_KEY"):
        raise ValueError("Set DEEPSEEK_API_KEY for the planner")
    if model != MODEL and not os.getenv(env_key):
        raise ValueError(f"Set {env_key} for the trial")
    out = args.out
    out.mkdir(mode=0o700, exist_ok=False)

    def log(kind, **kw):
        with (out / "trace.jsonl").open("a", encoding="utf-8") as f:
            print(
                json.dumps(
                    {"t": round(time.monotonic() - start, 4), "event": kind, **kw}
                ),
                file=f,
            )

    class Runner(Console):
        meter_retired = True

        def event(self, kind, **kw):
            log(kind, **kw)
            super().event(kind, **kw)

        def make_actor(self, key):
            if model == MODEL:
                return super().make_actor(key)
            return Flash(
                "https://api.deepseek.com"
                if is_ds
                else os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com"),
                os.environ[env_key],
                model,
                self.event,
                escalate=args.escalate,
                navigation_limit=args.navigation_limit,
                previous_image=args.previous_image,
                pages_only=args.pages_only,
            )

    packages(args.package)
    tool = vision_tool()
    p = Phone(select(args.serial), args.package)
    with (
        p.lease(),
        patch.dict(
            os.environ,
            {
                "PHONEDIVE_ENGINE": "parallel" if args.parallel else "strategy",
                "PHONEDIVE_STAGE": "3",
                "PHONEDIVE_PIPELINE": "1" if args.parallel else "0",
                "PHONEDIVE_BRISK": "1" if args.parallel else "0",
                "PHONEDIVE_PARALLEL_REVIEW": "1" if args.parallel else "0",
                "PHONEDIVE_API_SESSION": "1",
                "PHONEDIVE_PLANNER_MODEL": MODEL,
                "PHONEDIVE_PLANNER_SESSION": "1",
            },
        ),
    ):
        p.check()
        p.display = p.png().size
        with (
            Video(p.serial, server(), size=1280, control=True) as v,
            Recording(v, out / "capture.mp4"),
        ):
            runner = Runner(p, v, None, tool)
            if args.deepseek_planner:
                runner.slow_provider = DeepSeekReview(
                    os.environ["DEEPSEEK_API_KEY"], runner.event
                )
            runner.timeout = 145
            runner.steps = 18
            runner.overlap_review = args.overlap_review

            class ScopedDriver(Driver):
                def __init__(self, *params, **kw):
                    super().__init__(*params, **kw)
                    self.scroll_only = args.pages_only

            runner.driver_class = ScopedDriver
            if not runner.api:
                raise ValueError("OpenAI credentials required for review")
            start = time.monotonic()
            log(
                "start",
                case="catalog",
                parallel=args.parallel,
                mode="phonedive",
                model=model,
                escalation=args.escalate,
                navigation_limit=args.navigation_limit,
                protocol="public-spec-v2",
                overlap_review=args.overlap_review,
                planner=DEEPSEEK if args.deepseek_planner else MODEL,
                previous_image=args.previous_image,
                pages_only=args.pages_only,
                task_hash=hashlib.sha256(task.encode()).hexdigest(),
                provider="api",
            )
            result, status = await runner.execute(task, "api", True)
            log("end", status=status)
            (out / "result.txt").write_text(result, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--parallel",
        action="store_true",
        help="Use the stage 3 observer and serial executor",
    )
    parser.add_argument(
        "--pages-only",
        action="store_true",
        help="Constrain the task to reading a single scrollable list. Block taps and navigation locally.",
    )
    parser.add_argument(
        "--deepseek-planner",
        action="store_true",
        help="Send task-local planning history and final review to DeepSeek Flash",
    )
    parser.add_argument("--serial", required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--actor", choices=sorted(MODELS | {MODEL, DEEPSEEK}), required=True
    )
    parser.add_argument(
        "--previous-image",
        action="store_true",
        help="Legacy fallback when the previous screen has no chat transcript. Committed chat history is retained by default.",
    )
    parser.add_argument(
        "--overlap-review",
        action="store_true",
        help="Draft concurrently with the independent audit on short confirmed detail handoffs. May cost extra on incomplete tasks.",
    )
    parser.add_argument("--escalate", action="store_true")
    parser.add_argument(
        "--navigation-limit",
        type=int,
        help="Hand off after this many committed navigations. Requires --escalate.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        required=True,
        help="Operate this device and send public screens to the selected providers",
    )
    args = parser.parse_args()
    if args.navigation_limit is not None and (
        not args.escalate or args.navigation_limit < 1
    ):
        parser.error("use --escalate with a positive --navigation-limit")
    if args.previous_image and args.actor == MODEL:
        parser.error("--previous-image is only for Flash actors")
    os.umask(0o077)
    asyncio.run(trial(args))


if __name__ == "__main__":
    main()

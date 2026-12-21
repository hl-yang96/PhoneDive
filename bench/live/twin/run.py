"""One supervised Studio API trial on a prepared public page. No resets or retries."""

import argparse
import asyncio
import json
import os
import re
import time
from pathlib import Path

from phonedive import studio
from phonedive.record import Recording


async def trial(args):
    phone = studio.Phone(studio.select(args.serial), args.package)
    tool = studio.CACHE / "vision-v1"
    if not tool.is_file():
        raise SystemExit(
            "Run phonedive-studio once to compile the screen safety check."
        )
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Missing OPENAI_API_KEY")
    task = args.task.read_text().strip()
    if not 0 < len(task) <= 1200:
        raise SystemExit("Expected 1 to 1200 task characters")
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    with phone.lease(), (args.out / "events").open("x") as sink:
        phone.check()
        if not studio.public_window(phone.window):
            raise SystemExit("Start on a public page")

        def log(event, **fields):
            sink.write(
                json.dumps(
                    {"t": round(time.monotonic() - start, 4), "event": event, **fields}
                )
                + "\n"
            )
            sink.flush()

        class Runner(studio.Console):
            def event(self, kind, **fields):
                log(kind, **fields)
                super().event(kind, **fields)

        with studio.Video(phone.serial, studio.server(), size=1280, control=True) as v:
            console = Runner(phone, v, None, str(tool), args.companion)
            phone.check()
            with Recording(v, args.out / "phone.mp4"):
                start = time.monotonic()
                log("start", seq=v.latest()[0])
                await console.execute(task, "api", True)
                log("end", seq=v.latest()[0])
                while not console.messages.empty():
                    msg = console.messages.get_nowait()
                    if "done" in msg:
                        (args.out / "answer.txt").write_text(msg["done"])
                        print(msg["status"])
                await asyncio.sleep(0.7)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--serial")
    ap.add_argument("--package", required=True)
    ap.add_argument("--companion")
    ap.add_argument("--task", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument(
        "--apply",
        action="store_true",
        required=True,
        help="Operate real phone and send images to OpenAI",
    )
    args = ap.parse_args()
    for pkg in (args.package, args.companion):
        if pkg is not None and not re.fullmatch(
            r"[a-zA-Z][a-zA-Z0-9_]*(?:[.][a-zA-Z0-9_]+)+", pkg
        ):
            ap.error("Invalid package")
    if args.companion == args.package:
        ap.error("Duplicate package")
    os.umask(0o077)
    asyncio.run(trial(args))

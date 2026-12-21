import argparse
import asyncio
import hashlib
import json
import os
import time
from pathlib import Path

import httpx

from phonedive.agent import Android
from phonedive.device import CACHE, Phone, server
from phonedive.duplex import run, stream
from phonedive.record import Recording
from phonedive.reset import compare, load, snapshot
from phonedive.review import check_answer
from phonedive.runtime import grid, mask
from phonedive.scan import delta
from phonedive.video import Video


class Driver(Android):
    async def observe(self, base):
        f = await super().observe(base)
        self.n += 1
        f.image.save(self.out / f"{self.n:03}.jpg", quality=91)
        self.event("frame", index=self.n, seq=f.seq)
        return f

    async def act(self, f, cmd):
        if cmd not in ("N", "P", "B", "W") and not cmd.startswith("T "):
            raise RuntimeError("non-browse")
        return await super().act(f, cmd)


async def main():
    parser = argparse.ArgumentParser(
        description="Supervised public browsing comparison. Sends masked screenshots to OpenAI."
    )
    parser.add_argument("mode", choices=["old", "final", "deep", "ff", "linger"])
    parser.add_argument("name", type=Path)
    parser.add_argument("task", choices=["trio", "alt", "hold"])
    parser.add_argument("--serial", required=True)
    parser.add_argument(
        "--reference",
        type=Path,
        required=True,
        help="A private reference run's before directory from the same board",
    )
    parser.add_argument("--apply", action="store_true", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    mode, name, taskfile = (
        args.mode,
        args.name,
        Path(__file__).with_name(args.task + ".task"),
    )
    task = Path(taskfile).read_text().strip()
    p = Phone(args.serial, "com.douban.frodo")
    out = Path(name)
    out.mkdir(mode=0o700)

    def log(kind, **kv):
        with (out / "trace.jsonl").open("a") as h:
            print(
                json.dumps(
                    dict(t=round(time.monotonic() - start, 4), event=kind, **kv)
                ),
                file=h,
            )

    with p.lease():
        ref, screen = load(args.reference)
        state, im = snapshot(p, out / "before", dict(ref.filters), [], "guest")
        if (
            not state.activity.endswith(".MovieListActivity")
            or delta(grid(mask(im)), grid(mask(screen))) > 0.012
        ):
            raise RuntimeError("start mismatch")
        if compare((ref, screen), (state, im))["needs_review"]:
            raise RuntimeError("surface mismatch")
        p.display = im.size
        with Video(p.serial, server(), size=1280, control=True) as video:

            async def measure(request):
                log("http_request", bytes=len(request.content))

            async with httpx.AsyncClient(
                event_hooks={"request": [measure]},
                http2=True,
                headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
                timeout=32,
            ) as client:
                dev = Driver(p, video, str(CACHE / "vision-v1"), log)
                dev.n = 0
                dev.out = out
                dev.refresh_idle = True
                dev.page_backend = "adb"
                model = "gpt-6.1-terra"
                if mode == "ff":
                    from ffwrap import runff
                if mode == "linger":
                    from lingerwrap import runlinger
                with Recording(video, out / "capture.mp4"):
                    start = time.monotonic()
                    log(
                        "start",
                        mode=mode,
                        task_hash=hashlib.sha256(task.encode()).hexdigest(),
                        model=model,
                    )
                    try:
                        if mode == "ff":
                            result = await runff(dev, client, model, task, log)
                        elif mode == "linger":
                            result = await runlinger(dev, client, model, task, log)
                        else:

                            def plan(im, h, b):
                                return stream(
                                    client,
                                    model,
                                    False,
                                    im,
                                    task,
                                    h,
                                    b,
                                    synthesize=True,
                                    meter=log,
                                    resume=True,
                                )

                            async def review(h, answer, images):
                                return await check_answer(
                                    client,
                                    model,
                                    task,
                                    h,
                                    answer,
                                    images,
                                    synthesize=True,
                                    deliberate=mode == "deep",
                                    event=log,
                                )

                            if mode == "old":
                                result = await run(
                                    dev,
                                    plan,
                                    "duplex",
                                    32,
                                    log,
                                    reviewer=review,
                                    resume=True,
                                )
                            else:
                                dev.socket_back = True
                                dev.coalesce_fades = True

                                def tuned(im, h, b):
                                    return stream(
                                        client,
                                        model,
                                        False,
                                        im,
                                        task,
                                        h,
                                        b,
                                        synthesize=True,
                                        meter=log,
                                        resume=True,
                                        handoff=True,
                                        collect=True,
                                    )

                                result = await run(
                                    dev,
                                    tuned,
                                    "duplex",
                                    32,
                                    log,
                                    reviewer=review,
                                    resume=True,
                                    handoff=True,
                                    collect=True,
                                )
                        log("answer", chars=len(result))
                        (out / "answer.txt").write_text(result)
                    finally:
                        log("end")
                        await dev.stop_precheck()
                        if dev.audit:
                            await asyncio.gather(dev.audit, return_exceptions=True)


asyncio.run(asyncio.wait_for(main(), 165))

import argparse
import asyncio
import json
import os
import secrets
import time

import av
import httpx

from phonedive.duplex import Frame, stream
from phonedive.tracks import Request


async def main(path):
    seed = secrets.token_hex(6)
    frames = []
    with av.open(path) as v:
        for f in v.decode(video=0):
            if f.time >= [0.7, 4, 7, 10, 14, 16][len(frames)]:
                frames.append(f.to_image())
            if len(frames) == 6:
                break
    if len(frames) != 6:
        raise ValueError("Video must be longer than 16 seconds")
    async with httpx.AsyncClient(
        http2=True,
        headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
        timeout=28,
    ) as c:
        for lap, order in enumerate([[1, 6, 3], [3, 6, 1]]):
            states = {n: [] for n in order}
            for i, im in enumerate(frames):
                for n in order:
                    r = {"lap": lap, "n": n, "i": i}

                    def event(ev, r=r, **kwargs):
                        r.update(kwargs)

                    req = Request(
                        Frame(i, 0, im, "win"),
                        states[n] if i % n else [],
                        "movie",
                        "",
                        i,
                        event,
                    )
                    parent = req.prepare

                    def prep(body, *a, lap=lap, n=n, parent=parent):
                        body["instructions"] = (
                            f"Evaluation id {seed}-{lap}-{n}\n" + body["instructions"]
                        )
                        parent(body, *a)

                    req.prepare = prep
                    t = time.monotonic()
                    text = ""
                    async for token in stream(
                        c,
                        "gpt-6.1-terra",
                        False,
                        im,
                        "仅观察当前画面，每次不论画面如何均强制输出 W; 只测延迟，不操作。",
                        [("W", "")] * i,
                        True,
                        synthesize=True,
                        resume=True,
                        handoff=True,
                        collect=True,
                        request=req,
                    ):
                        if not text:
                            r["first"] = round(time.monotonic() - t, 4)
                        text += token
                    r["total"] = round(time.monotonic() - t, 4)
                    r["ok"] = text.strip() == "W;"
                    print(json.dumps(r), flush=True)
                    states[n] = req.messages
                    states[n][-1][1].append({"role": "assistant", "content": "W;"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="36 billed requests to OpenAI from a reviewed public recording"
    )
    parser.add_argument("--video", required=True)
    parser.add_argument("--send", action="store_true", required=True)
    args = parser.parse_args()
    asyncio.run(main(args.video))

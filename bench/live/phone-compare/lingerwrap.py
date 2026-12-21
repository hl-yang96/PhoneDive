import asyncio
import base64
import io
import json
import os
import re


async def runlinger(dev, client, model, task, log, *, life=False, deadline=None):
    from mobile_input import ActionFence, with_clock

    from phonedive.tracks import usage

    proc = await asyncio.create_subprocess_exec(
        "node",
        os.path.join(os.path.dirname(__file__), "linger.mjs"),
        os.path.abspath(os.environ["LINGER_CORE"]),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        env={"PATH": os.environ["PATH"]},
        limit=4000000,
    )
    frame = None
    n = 0

    finished = False

    async def send(**data):
        if finished:
            return
        proc.stdin.write(json.dumps(data).encode() + b"\n")
        await proc.stdin.drain()

    async def observe():
        nonlocal frame, n
        n += 1
        frame = await dev.observe(False)
        b = io.BytesIO()
        frame.image.save(b, "JPEG", quality=89)
        w, h = frame.image.size
        return {"w": w, "h": h, "image": base64.b64encode(b.getvalue()).decode()}

    async def ask(obj):
        inputs = []
        for m in obj["messages"]:
            c = m["content"]
            if isinstance(c, list):
                c = [
                    {"type": "input_text", "text": x["text"]}
                    if x["type"] == "text"
                    else {
                        "type": "input_image",
                        "image_url": x["image_url"]["url"],
                        "detail": "high",
                    }
                    for x in c
                ]
            inputs.append({"role": m["role"], "content": c})
        data = {
            "model": model,
            "reasoning": {"effort": "none"},
            "store": False,
            "stream": True,
            "max_output_tokens": 3200 if life else 1200,
            "input": with_clock(inputs, deadline),
        }
        fence = ActionFence() if deadline else None
        first = True
        log("request")
        async with client.stream(
            "POST", "https://api.openai.com/v1/responses", json=data
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data: {"):
                    continue
                e = json.loads(line[6:])
                if e["type"] == "response.output_text.delta":
                    if first:
                        log("first_token")
                        first = False
                    delta = fence.feed(e["delta"]) if fence else e["delta"]
                    if delta:
                        await send(type="delta", id=obj["id"], text=delta)
                elif e["type"] == "response.completed":
                    if fence and fence.discarded:
                        log("stale_tail_dropped")
                    usage(log, "actor", e.get("response", {}))
                    await send(type="completed", id=obj["id"])
                    return
            raise RuntimeError("incomplete response")

    async def reject(obj, reason):
        log("linger_reobserve", reason=reason)
        await send(
            type="reply", ok=False, id=obj["id"], error=reason, frame=await observe()
        )

    calls = []
    try:
        await send(
            **(await observe()),
            model=model,
            life=life,
            task=task
            + '\nYou control the Android phone image directly. Use click X Y, press escape for Android Back, scroll X Y 0 DY for one page, wait, note "facts" before leaving details, and done "full final answer". Only the specified phone inputs. Output only one mobile command per turn. Never combine a tap with typing. Reobserve after each navigation. Coordinates are screenshot pixels.',
        )
        while True:
            pending = asyncio.create_task(proc.stdout.readline())
            try:
                while not pending.done():
                    await asyncio.wait(
                        [pending, *calls], return_when=asyncio.FIRST_COMPLETED
                    )
                    for job in calls[:]:
                        if job.done():
                            calls.remove(job)
                            job.result()
                obj = json.loads(pending.result())
            finally:
                if not pending.done():
                    pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
            kind = obj["type"]
            if kind == "request":
                calls.append(asyncio.create_task(ask(obj)))
            elif kind == "refresh":
                log("linger_refresh")
                await send(type="frame", frame=await observe())
            elif kind == "action":
                if len(obj["cmds"]) != 1:
                    raise RuntimeError("batch denied")
                item = obj["cmds"][0]
                v = item["verb"]
                a = item["args"]
                log("linger_op", op=v, seq=obj.get("seq"), current=n)
                if v in ["note", "done", "say"]:
                    await send(type="reply", ok=True, id=obj["id"])
                    continue
                if obj.get("seq") != n:
                    await reject(obj, "stale frame")
                    continue
                if (
                    v == "click"
                    and item.get("click_count", 1) == 1
                    and re.fullmatch(r"click \d+ \d+( left)?", item["line"])
                ):
                    c = f"T {item['target']['x']} {item['target']['y']}"
                elif v == "press" and item["line"] in ("press esc", "press escape"):
                    c = "B"
                elif v == "scroll" and len(a) == 4 and a[2] == 0 and a[3]:
                    c = "N" if a[3] > 0 else "P"
                elif life and v in ("type", "open"):
                    from mobile_input import convert

                    if len(a) != 1 or not isinstance(a[0], str):
                        raise ValueError("ambiguous phone input")
                    try:
                        c = convert(v, a[0], dev.apps)
                    except ValueError:
                        await reject(obj, "invalid phone input")
                        continue
                elif v == "wait":
                    c = "W"
                    await asyncio.sleep(min(2, int(a[0]) / 1000))
                else:
                    await reject(obj, "unsupported phone input")
                    continue
                ok = await dev.act(frame, c)
                if ok:
                    log("applied", op=c[0])
                    await dev.settle()
                await send(type="reply", ok=ok, id=obj["id"], frame=await observe())
            elif kind == "result":
                finished = True
                # An upstream parse abort can leave a billed SSE stream.
                # No more commands can run. Drain for usage while still on the clock.
                if calls:
                    done, pending_calls = await asyncio.wait(calls, timeout=8)
                    for job in done:
                        job.result()
                    if pending_calls:
                        log("receipt_timeout", count=len(pending_calls))
                log(
                    "linger_result",
                    ok=obj["ok"],
                    error=obj.get("code"),
                    turns=obj.get("turns"),
                    errors=obj.get("errors"),
                )
                return str(obj["ok"]) + " " + str(obj.get("summary"))
            else:
                raise RuntimeError("safety stop")
    finally:
        for a in calls:
            a.cancel()
        await asyncio.gather(*calls, return_exceptions=True)
        if proc.returncode is None:
            proc.terminate()
        await proc.wait()

"""Live, read-only Android benchmark. No answer cache. Scoring is isolated from the planner."""

import base64
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path

import httpx
from PIL import Image
from record import Recording

from phonedive.device import Phone, select, server
from phonedive.model import chunks
from phonedive.runtime import grid, mask, precondition
from phonedive.scan import ready, regions, sheet, sweep
from phonedive.video import Video

clock = time.monotonic
NAMES = ["ANGLE", "Cronet", "SQLite", "TensorFlow", "ZXing"]


def score(result):
    return result == ["1.0", "121.0.6167.71", "3.42.0", "2.9.1", "3.5.2"]


def ask(client, img, names):
    text = (
        "Read only listed visible software versions in order: "
        + ", ".join(names)
        + ". Return only space-separated numeric versions, use - for absent. Ignore v and zxing- prefixes. Terminate with ;"
    )
    b = io.BytesIO()
    img.save(b, "PNG")
    data = "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()
    body = dict(
        model="gpt-6.1-terra",
        store=False,
        stream=True,
        reasoning={"effort": "none"},
        max_output_tokens=96,
        input=[
            dict(
                role="user",
                content=[
                    dict(type="input_text", text=text),
                    dict(type="input_image", image_url=data, detail="high"),
                ],
            )
        ],
    )
    with client.stream("POST", "https://api.openai.com/v1/responses", json=body) as r:
        r.raise_for_status()
        for s in chunks(r.iter_lines()):
            if ";" in s:
                vals = s.strip().rstrip(";").split()
                if len(vals) != len(names) or not all(
                    re.fullmatch(r"[-0-9.]+", x) for x in vals
                ):
                    raise ValueError("malformed result")
                return vals
    raise ValueError("missing result")


def reset(p, v, tool):
    p.check()
    for attempt in range(3):
        p.check()
        start = mask(p.png())
        if header(start, tool):
            break
        if attempt == 2:
            raise RuntimeError("top not verified")
        p.check()
        p.adb("shell", "input", "swipe", "520", "540", "520", "2100", "110")
        time.sleep(1.5)
    ready(v)


def header(im, tool):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "header.png"
        im.crop((0, int(im.height * 0.15), im.width, int(im.height * 0.32))).save(path)
        data = json.loads(subprocess.check_output([tool, str(path)], timeout=6))
        return any("librar" in x["text"].lower() for x in data["items"])


def trial(p, v, client, tool, mode, path):
    ts = clock()
    rows = []
    found = {}
    crops = {}
    steps = 0
    record = {"mode": mode, "calls": [], "pages": rows, "ok": False, "events": []}

    def call(im, names):
        t = clock()
        record["events"].append([round(t - ts, 3), "model"])
        try:
            return ask(client, im, names)
        finally:
            record["calls"].append(round(clock() - t, 3))

    try:
        prev = None
        if mode == "sweep":
            tile = sweep(p, v, tool, path, record, ts, NAMES)
            tile.save(path / "sheet.png")
            found = dict(zip(NAMES, call(tile, NAMES)))
            steps = record["swipes"]
            rows.append(round(clock() - ts, 3))
        for step in range(0 if mode == "sweep" else 7):
            base = ready(v, prev)
            p.check()
            im = base[2]
            if mode == "png":
                im = mask(p.png().resize(im.size, Image.Resampling.BILINEAR))
                p.check()
            im.save(path / f"{step}.png")
            if mode == "batch":
                for k, val in regions(im, tool, NAMES).items():
                    crops.setdefault(k, val)
                if len(crops) == len(NAMES) or step == 6:
                    im2 = sheet(crops, NAMES)
                    im2.save(path / "sheet.png")
                    found = dict(zip(NAMES, call(im2, NAMES)))
            else:
                names = [k for k in NAMES if k not in found]
                found.update(
                    {k: val for k, val in zip(names, call(im, names)) if val != "-"}
                )
            rows.append(round(clock() - ts, 3))
            if len(found) == len(NAMES):
                break
            if step == 6:
                break
            p.check()
            current = v.latest()
            if v.error:
                raise RuntimeError("stream stopped")
            if clock() - current[1] > 0.45:
                new = mask(p.png().resize(im.size, Image.Resampling.BILINEAR))
                p.check()
                current = (current[0], clock(), new)
            else:
                current = (*current[:2], mask(current[2]))
            why = precondition(base, current, None)
            if why:
                raise RuntimeError(why)
            prev = grid(current[2])
            record["events"].append([round(clock() - ts, 3), "swipe"])
            p.send("D", "", im.size)
            steps += 1
        p.check()
        record["answer"] = [found.get(k, "-") for k in NAMES]
        record["ok"] = score(record["answer"])
    except Exception as exc:
        record["error"] = (
            type(exc).__name__ + " " + str(exc)[:85]
            if isinstance(exc, (ValueError, RuntimeError))
            else type(exc).__name__
        )
    record.update(seconds=round(clock() - ts, 3), swipes=record.get("swipes", steps))
    print(record, flush=True)
    (path / "result.json").write_text(json.dumps(record))
    return record


def main():
    serial, tool, folder, *modes = sys.argv[1:]
    if not modes or not set(modes) <= {"png", "batch", "stream", "sweep"}:
        raise ValueError("specify modes")
    p = Phone(select(serial), "com.android.htmlviewer")
    root = Path(folder)
    root.mkdir(exist_ok=False, parents=True, mode=0o700)
    with (
        p.lease(),
        httpx.Client(
            headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
            timeout=15,
        ) as client,
    ):
        p.check()
        p.display = p.png().size
        if p.display != (1080, 2400):
            raise RuntimeError("unexpected fixture size")
        start = clock()
        with Video(p.serial, server(), size=1440) as v:
            print("stream setup", round(clock() - start, 3), flush=True)
            for i, mode in enumerate(modes):
                reset(p, v, tool)
                path = root / f"{i}-{mode}"
                path.mkdir(mode=0o700)
                with (
                    Recording(v, path / "screen.mp4")
                    if os.getenv("PHONEDIVE_RECORD") == "1"
                    else nullcontext()
                ):
                    res = trial(p, v, client, tool, mode, path)
                if res.get("error"):
                    break


if __name__ == "__main__":
    main()

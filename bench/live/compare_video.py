"""Side-by-side, synchronized to task start. Use original frame timestamps at 1x."""

import json
import sys
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

import av
from PIL import Image, ImageDraw, ImageFont


def load(root):
    events = list(map(json.loads, (root / "trace.jsonl").read_text().splitlines()))
    last = next((e["t"] for e in events if e["event"] == "end"), events[-1]["t"])
    motions = [e["t"] for e in events if e["event"] == "swipe"]
    shots = [(0.0, root / "0002.png")] + sorted(
        (float(p.stem[1:]), p) for p in root.glob("v*.jpg")
    )
    answer = next((e["text"] for e in events if e["event"] == "answer"), None)
    return last, motions, [s[0] for s in shots], [s[1] for s in shots], answer


@lru_cache(maxsize=6)
def picture(path):
    with Image.open(path) as im:
        return im.convert("RGB").resize((400, 800))


def render(left, right, out, seconds=None, verified_goal=None):
    runs = [load(left), load(right)]
    duration = seconds or max(r[0] for r in runs)
    if verified_goal and (
        seconds
        or any(
            not r[4] or str(verified_goal) not in r[4] or r[4].startswith("X")
            for r in runs
        )
    ):
        raise ValueError("summary requires both complete, externally verified runs")
    title = ImageFont.truetype("Arial Bold.ttf", 26)
    small = ImageFont.truetype("Arial.ttf", 18)
    rate = 15
    with av.open(str(out), "w", options={"movflags": "+faststart"}) as video:
        stream = video.add_stream("libx264", rate=rate)
        stream.width, stream.height = 864, 962
        stream.pix_fmt = "yuv420p"
        stream.options = {"preset": "veryfast", "crf": "18", "threads": "3"}
        for i in range(int(duration * rate)):
            t = i / rate
            canvas = Image.new("RGB", (864, 962), "#101b2b")
            draw = ImageDraw.Draw(canvas)
            draw.text(
                (20, 14),
                "2048   /   Mobile web     ·     GPT-6.1 Terra     ·     1x",
                font=small,
                fill="#b4c7dd",
            )
            draw.text((735, 14), f"{t:06.1f} s", font=small, fill="white")
            for col, (end, moves, stamps, paths, answer) in enumerate(runs):
                x = 20 + 424 * col
                accent = ("#a5bfff", "#59edc9")[col]
                draw.text(
                    (x, 54), ("Codex CLI", "PhoneDive")[col], font=title, fill=accent
                )
                draw.text(
                    (x + 232, 61),
                    f"{bisect_right(moves, t)} swipes",
                    font=small,
                    fill="white",
                )
                canvas.paste(picture(paths[bisect_right(stamps, t) - 1]), (x, 102))
                draw.rectangle((x, 911, x + 399, 915), fill="#344358")
                draw.rectangle(
                    (x, 911, x + int(399 * min(t / end, 1)), 915), fill=accent
                )
                draw.text(
                    (x, 927),
                    f"Ended at {end:.1f}s" if t >= end else "Running",
                    font=small,
                    fill=accent,
                )
            f = av.VideoFrame.from_image(canvas)
            f.pts = i
            for packet in stream.encode(f):
                video.mux(packet)
        if verified_goal:
            draw.rectangle((0, 0, 863, 961), fill="#101b2b")
            draw.text(
                (42, 65),
                "2048    /    MOBILE WEB    /    GPT-6.1 TERRA",
                font=small,
                fill="#b4c7dd",
            )
            draw.text(
                (42, 145),
                f"Both reached {verified_goal}",
                font=ImageFont.truetype("Arial Bold.ttf", 45),
                fill="white",
            )
            draw.text(
                (42, 216),
                "Task received to final answer  /  wall-clock time",
                font=title,
                fill="#b4c7dd",
            )
            for col, (end, moves, *_) in enumerate(runs):
                y = 320 + col * 167
                accent = ("#a5bfff", "#59edc9")[col]
                draw.text(
                    (42, y), ("Codex CLI", "PhoneDive")[col], font=title, fill=accent
                )
                draw.text(
                    (545, y),
                    f"{end:.2f}s   /   {len(moves)} swipes",
                    font=small,
                    fill="white",
                )
                draw.rounded_rectangle(
                    (42, y + 52, 42 + int(775 * end / duration), y + 86),
                    radius=8,
                    fill=accent,
                )
            draw.text(
                (42, 685),
                f"{runs[0][0] / runs[1][0]:.2f}x",
                font=ImageFont.truetype("Arial Bold.ttf", 68),
                fill="#59edc9",
            )
            draw.text(
                (42, 797),
                "Single pair  /  random boards  /  different API routes",
                font=small,
                fill="#b4c7dd",
            )
            draw.text(
                (42, 837),
                "Chrome touch viewport on Mac  /  no Android performance claim",
                font=small,
                fill="#b4c7dd",
            )
            for j in range(6 * rate):
                f = av.VideoFrame.from_image(canvas)
                f.pts = i + 1 + j
                for packet in stream.encode(f):
                    video.mux(packet)
        for packet in stream.encode():
            video.mux(packet)


if __name__ == "__main__":
    render(
        *map(Path, sys.argv[1:4]),
        seconds=float(sys.argv[4])
        if len(sys.argv) > 4 and not sys.argv[4].startswith("--")
        else None,
        verified_goal=int(sys.argv[5])
        if sys.argv[4:5] == ["--verified-goal"]
        else None,
    )

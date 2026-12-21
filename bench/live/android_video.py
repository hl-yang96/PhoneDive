"""Make a private, real-time comparison only for a verified, matched pair."""

import argparse
import json
from bisect import bisect_right
from math import ceil
from pathlib import Path

import av
from grade import paired
from PIL import Image, ImageDraw, ImageFont
from turn_layout import fit, layout


def render(one, two, output):
    pair = paired(one, two)
    if pair["speedup"] is None:
        raise ValueError("require two complete, reviewed runs with matching resets")
    if output.exists():
        raise FileExistsError(output)
    title = ImageFont.truetype("Arial Bold.ttf", 26)
    label = ImageFont.truetype("Arial.ttf", 17)
    runs = []
    size = None
    for root, side in [(one, "codex"), (two, "duplex")]:
        result = pair[side]
        events = list(
            map(json.loads, (root / "run/trace.jsonl").read_text().splitlines())
        )
        moves = [e["t"] for e in events if e["event"] == "dispatch"]
        path = root / "run/capture.mp4"
        with av.open(str(path)) as src:
            video_stream = src.streams.video[0]
            current_size = (video_stream.width, video_stream.height)
            if size is not None and current_size != size:
                raise ValueError("recording dimensions changed")
            size = current_size
            if (
                abs(src.duration / 1e6 - result["seconds"]) > 0.5
                or src.streams.video[0].average_rate != 15
            ):
                raise ValueError("unmatched recording clock")
        runs.append((path, result, moves))
    fps = 15
    total = max(r[1]["seconds"] for r in runs)
    with (
        av.open(str(runs[0][0])) as left,
        av.open(str(runs[1][0])) as right,
        av.open(str(output), "w", options={"movflags": "+faststart"}) as out,
    ):
        tracks = [iter(v.decode(video=0)) for v in (left, right)]
        frames = [None, None]
        video = out.add_stream("libx264", rate=fps)
        canvas_size, panes = layout(size)
        video.width, video.height = canvas_size
        video.pix_fmt = "yuv420p"
        video.options = {"preset": "veryfast", "crf": "18", "threads": "3"}
        colors = ["#a5bfff", "#59edc9"]
        for i in range(ceil(total * fps) + fps * 6):
            t = i / fps
            canvas = Image.new("RGB", canvas_size, "#101b2b")
            draw = ImageDraw.Draw(canvas)
            draw.text(
                (23, 17),
                "PhoneDive    /    Android USB     /     GPT-6.1 Terra     /     1x",
                font=label,
                fill="#c8d7e9",
            )
            draw.text(
                (video.width - 130, 17),
                f"{min(t, total):06.1f} s",
                font=label,
                fill="white",
            )
            for k, (_, r, moves) in enumerate(runs):
                x, y, width, height = panes[k]
                progress = y + height + 4
                color = colors[k]
                end = r["seconds"]
                draw.text(
                    (x, 57), ["Codex CLI", "PhoneDive"][k], font=title, fill=color
                )
                draw.text(
                    (x + width - 134, 63),
                    f"{bisect_right(moves, t)} inputs",
                    font=label,
                    fill="white",
                )
                if t < total:
                    if t < end:
                        f = next(tracks[k], None)
                        if f is not None:
                            if abs(f.time - t) > 0.05:
                                raise ValueError("frame clock drift")
                            frames[k] = fit(f.to_image(), (width, height))
                    canvas.paste(frames[k], (x, y))
                    draw.rectangle(
                        (x, progress, x + width - 1, progress + 5), fill="#344358"
                    )
                    draw.rectangle(
                        (
                            x,
                            progress,
                            x + int((width - 1) * min(t / end, 1)),
                            progress + 5,
                        ),
                        fill=color,
                    )
                    draw.text(
                        (x, progress + 15),
                        f"Done in {end:.2f}s   /   {r['points']} of {r['possible']} checks"
                        if t >= end
                        else "In progress",
                        font=label,
                        fill=color,
                    )
                else:
                    draw.text(
                        (x, 305),
                        f"{end:.2f} s",
                        font=ImageFont.truetype("Arial Bold.ttf", 58),
                        fill=color,
                    )
                    draw.text(
                        (x, 402),
                        f"{r['points']} / {r['possible']} verified",
                        font=title,
                        fill="white",
                    )
                    draw.rectangle(
                        (x, 470, x + int((width - 2) * end / total), 498), fill=color
                    )
            if t >= total:
                draw.text(
                    (24, 620),
                    f"{pair['speedup']:.2f}x",
                    font=ImageFont.truetype("Arial Bold.ttf", 84),
                    fill=colors[1],
                )
                draw.text(
                    (24, 780),
                    "One matched pair   /   Task start to final answer   /   Different service routes",
                    font=label,
                    fill="white",
                )
                draw.text(
                    (24, 831),
                    "Same phone, sequential trials. Time aligned at task start. Faster side freezes at finish.",
                    font=label,
                    fill="#c8d7e9",
                )
            frame = av.VideoFrame.from_image(canvas)
            frame.pts = i
            for packet in video.encode(frame):
                out.mux(packet)
        for packet in video.encode():
            out.mux(packet)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("codex", "duplex", "output"):
        p.add_argument(arg, type=Path)
    a = p.parse_args()
    render(a.codex, a.duplex, a.output)

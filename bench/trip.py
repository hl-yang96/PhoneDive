"""Screen-only Xiaomi fixture runner. Start on Flight Lab with the OUT tab active."""

import json
import os
import re
import sys
import time
from pathlib import Path

import numpy as np
from digits import calibrate, parse
from PIL import Image

from phonedive.device import Phone, server
from phonedive.paging import page
from phonedive.record import Recording
from phonedive.video import Video

TASK = "2人北京到乌鲁木齐往返，去程9点到16点，返程14点及以后，往返同一北京机场，直飞，算上每人的行李费，给最便宜的前3组。"


def parse_task(task):
    m = re.fullmatch(
        r"(\d+)人北京到乌鲁木齐往返，去程(\d+)点到(\d+)点，返程(\d+)点及以后，往返同一北京机场，直飞，算上每人的行李费，给最便宜的前(\d+)组。",
        task,
    )
    if not m:
        raise ValueError("unsupported task")
    return tuple(map(int, m.groups()))


def select_pairs(rows, params):
    people, low, high, after, k = params
    out = [r for r in rows if r[0] < 2000 and low <= r[4] <= high and not r[5]]
    ret = [r for r in rows if r[0] >= 2000 and r[4] >= after and not r[5]]
    return sorted(
        (people * (sum(a[1:3]) + sum(b[1:3])), a[0], b[0])
        for a in out
        for b in ret
        if a[3] == b[3]
    )[:k]


def check(im):
    if im.size != (576, 1280):
        raise ValueError("fixture portrait only")
    arr = np.asarray(im)
    if abs(arr[280:295, 400:500].mean((0, 1)) - [23, 54, 80]).max() > 12:
        raise ValueError("fixture not visible")


def run(serial, mode, root):
    p = Phone(serial, "com.android.browser")
    root.mkdir(mode=0o700)
    calibrate(Image.open(root.parent / "font.png"))
    start = time.monotonic()

    def log(event, **kw):
        row = dict(t=round(time.monotonic() - start, 3), event=event, **kw)
        print(row, flush=True)
        with (root / "trace.jsonl").open("a") as stream:
            print(json.dumps(row), file=stream)

    params = parse_task(os.getenv("TRIP_TASK", TASK))
    policy = None
    if mode in ("vlm", "hybrid"):
        from policy import VisualPolicy

        policy = VisualPolicy(os.environ["WEIGHTS"])
        log("loaded")
    found = {}
    gaps = 0
    with (
        p.lease(),
        Video(serial, server(), 1280, control=True) as v,
        Recording(v, root / "capture.mp4"),
    ):
        p.check()
        check(v.latest()[2])
        for leg in (1, 2):
            prev = set()
            if leg == 2:
                p.check()
                check(v.latest()[2])
                log("return_tab")
                p.adb("shell", "input", "tap", "465", "467")
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    seq, _, frame = v.latest()
                    check(frame)
                    sample = parse(frame)
                    if sample and sample[0][0] == 2101:
                        log("tab_ready")
                        break
                    v.wait(seq, 0.055)
                else:
                    raise RuntimeError("return tab not acknowledged")
            for turn in range(12):
                p.check()
                log("observe", leg=leg, turn=turn)
                im = (
                    p.png().resize((576, 1280))
                    if mode in ("png", "equalpng")
                    else v.latest()[2]
                )
                check(im)
                im.save(root / f"{leg}-{turn}.png")
                rows = parse(im)
                if not rows or any(x[0] // 1000 != leg for x in rows):
                    raise ValueError("wrong tab or row")
                ids = {x[0] for x in rows}
                overlap = len(ids & prev)
                if prev and not overlap:
                    gaps += 1
                for x in rows:
                    found[x[0]] = x
                log("read", ids=sorted(ids), overlap=overlap)
                if policy and (mode == "vlm" or leg * 1000 + 124 in ids):
                    action = policy.decide(im, leg)
                    log("decision", action=action)
                    if mode == "hybrid" and leg * 1000 + 124 in ids:
                        if action == "N":
                            log("guard_stop", reason="last ID visible")
                        break
                    if action != "N" or ids == prev:
                        break
                elif leg * 1000 + 124 in ids or ids == prev:
                    break
                prev = ids
                p.check()
                check(v.latest()[2])
                log("move")
                if mode == "fling":
                    p.adb("shell", "input", "swipe", "540", "1896", "540", "708", "105")
                    time.sleep(1.30)
                    log("released_and_waited")
                else:
                    log(
                        "settled",
                        **page(
                            v,
                            "N",
                            top=0.295,
                            bottom=0.87,
                            fraction=0.8
                            if mode in ("opt", "hybrid", "equalpng")
                            else 0.615,
                        ),
                    )
        answer = select_pairs(list(found.values()), params)
        (root / "answer.json").write_text(
            json.dumps(dict(rows=found, top=answer, gaps=gaps))
        )
        log("answer", top=answer, count=len(found), gaps=gaps)
    log("end")


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], Path(sys.argv[3]))

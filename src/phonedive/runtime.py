"""One controller, one pending proposal, continuously updated observations."""

import json
import time
from contextlib import contextmanager

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .guard import compare

clock = time.monotonic


def model_image(im):
    """Remove known personal suggestion bands from outgoing images only."""
    if "phonedive_extract" in im.info:
        clean = Image.new("RGB", im.size, "white")
        for box in im.info["phonedive_extract"]:
            bounds = tuple(round(k * s) for k, s in zip(box, im.size * 2))
            clean.paste(im.crop(bounds), bounds[:2])
        ImageDraw.Draw(clean).text(
            (10, im.height // 5), "Public specs only. B to leave.", fill="black"
        )
        return clean
    bands = im.info.get("phonedive_hidden", ())
    if not bands:
        return im
    clean = im.copy()
    pen = ImageDraw.Draw(clean)
    for lo, hi in bands:
        pen.rectangle(
            (0, int(lo * im.height), im.width, int(hi * im.height)), fill="white"
        )
    return clean


def mask(im):
    im = im.copy()
    d = ImageDraw.Draw(im)
    for a, b in [(0, 0.046), (0.945, 1)]:
        d.rectangle((0, int(a * im.height), im.width, int(b * im.height)), fill="white")
    return im


def precondition(base, latest, point):
    _, t, im = base
    if clock() - t > 10:
        return "expired"
    new = latest[2]
    if im.size != new.size:
        return "rotation"
    if latest[1] != base[1]:
        # Reconcile PNG and video even if the decoder advanced while planning.
        # Keep the full-resolution luminance check and compare coarse color too.
        a, b = [x.convert("L").filter(ImageFilter.GaussianBlur(1.6)) for x in (im, new)]
        diff = ImageChops.difference(im.resize((24, 48)), new.resize((24, 48)))
        if point:
            x, y = point
            box = (
                max(0, x - 16),
                max(0, y - 16),
                min(im.width, x + 16),
                min(im.height, y + 16),
            )
            local = ImageChops.difference(
                im.crop(box).resize((4, 4)), new.crop(box).resize((4, 4))
            )
            if any(hi > 46 for _, hi in local.getextrema()):
                return "target color changed"
        if any(hi > 50 for _, hi in diff.getextrema()):
            return "color changed"
        return compare(a, b, point)
    return compare(im, new, point)


def grid(im):
    return im.convert("L").resize((144, 288), Image.Resampling.BILINEAR)


def drift(a, b):
    # Against the accepted baseline, not the previous heartbeat.
    diff = ImageChops.difference(a, b)
    return diff.point(lambda x: 255 if x > 28 else 0).getbbox()


class Trace:
    def __init__(self, path=None):
        self.path = path
        self.start = clock()
        self.rows = []

    def emit(self, event, **fields):
        row = dict(ms=round((clock() - self.start) * 1000), event=event, **fields)
        self.rows.append(row)
        if self.path:
            with open(self.path, "a", encoding="utf8") as out:
                print(json.dumps(row), file=out)
        print(row, flush=True)

    @contextmanager
    def span(self, name):
        start = clock()
        try:
            yield
        finally:
            self.emit(name, duration_ms=round((clock() - start) * 1000))


class Loop:
    def __init__(self, phone, video, planner, trace, apply=False):
        self.phone, self.v, self.planner, self.trace, self.apply = (
            phone,
            video,
            planner,
            trace,
            apply,
        )

    def observe(self):
        if self.v.error:
            raise RuntimeError("decoder failed") from self.v.error
        n, t, im = self.v.latest()
        if clock() - t > 0.45:
            start = clock()
            fresh = self.phone.png()
            if fresh.size != self.phone.display:
                raise RuntimeError("display changed")
            im = fresh.resize(im.size, Image.Resampling.BILINEAR)
            t = start
            self.trace.emit("static_png", frame=n)
        w, h = self.phone.display
        if abs(im.width / im.height - w / h) > 0.01:
            raise RuntimeError("orientation changed")
        return n, t, mask(im)

    def settle(self, base):
        old = grid(base[2])
        deadline = clock() + 5
        anchor = None
        seq = base[0]
        while clock() < deadline:
            self.v.wait(seq, 0.055)
            seq, t, im = self.observe()
            if t <= base[1]:
                continue
            sample = grid(im)
            box = drift(old, sample)
            if box is None:
                anchor = None
                continue
            if anchor is None:
                self.trace.emit("first_change", frame=seq, grid_box=box)
                anchor = (sample, clock())
            elif drift(anchor[0], sample):
                anchor = (sample, clock())
            elif clock() - anchor[1] >= 0.16:
                # A purely transient or tiny change does not confirm navigation.
                if precondition(base, (seq, t, im), None) not in (
                    None,
                    "expired",
                    "rotation",
                ):
                    self.phone.check()
                    return seq, t, im
        raise RuntimeError("no stable effect; input will not be retried")

    def run(self, task, limit):
        with self.trace.span("initial_capture"):
            self.phone.check()
            self.phone.display = self.phone.png().size
            self.phone.check()
        history = []
        last = None
        for step in range(limit):
            with self.trace.span("observe"):
                base = self.observe()
                n, t, im = base
                self.phone.check()
                sample = grid(im)
                if last is not None and not drift(last, sample):
                    raise RuntimeError("duplicate decision suppressed")
                last = sample
            with self.trace.span("plan"):
                (op, arg), first, complete = self.planner.decide(im, task, history)
                if op not in ("D", "U", "T", "F", "X"):
                    raise RuntimeError("unknown action")
                self.trace.emit(
                    "proposal",
                    frame=n,
                    step=step,
                    op=op,
                    first_ms=first,
                    command_ms=complete,
                )
            if op == "X":
                raise RuntimeError("planner abstained")
            with self.trace.span("gate"):
                current = self.observe()
                self.phone.check()
                reason = precondition(base, current, arg if op == "T" else None)
                if self.v.error or clock() - current[1] > 1.2:
                    raise RuntimeError("stream stale")
                # Re-check any frame that arrived while querying window focus.
                if self.v.latest()[0] != current[0]:
                    current = self.observe()
                    reason = reason or precondition(
                        base, current, arg if op == "T" else None
                    )
                if self.v.error or clock() - current[1] > 1.2:
                    raise RuntimeError("stream stale")
                if reason:
                    self.trace.emit("discard", frame=n, reason=reason)
                    continue
            if op == "F":
                return arg
            if not self.apply:
                return "Preview only: " + op
            with self.trace.span("dispatch"):
                self.phone.send(op, arg, im.size)
            history.append((op, arg))
            with self.trace.span("settle"):
                self.settle(current)
        raise RuntimeError("step limit, incomplete")


class LocalFind:
    """Only a binary visual decision. Never emits a tap."""

    def __init__(self, weights):
        from mlx_vlm import load

        self.m, self.p = load(weights)

    def decide(self, im, task, history):
        from mlx_vlm import generate
        from mlx_vlm.prompt_utils import apply_chat_template

        t = clock()
        q = apply_chat_template(
            self.p,
            self.m.config,
            "Is the exact text "
            + task
            + " visible in this screenshot? Reply only Y or N.",
            num_images=1,
        )
        ans = generate(
            self.m, self.p, q, image=[im], max_tokens=2, temperature=0, verbose=False
        ).text.strip()
        elapsed = round((clock() - t) * 1000)
        action = {
            "Y": ("F", "Candidate visible. Check the device."),
            "N": ("D", ""),
        }.get(ans, ("X", ""))
        return action, elapsed, elapsed

"""Task-local, append-only evidence with separate transport windows."""

import asyncio
import base64
import io

from PIL import Image


def _webp(pixels, *, quality, method):
    buf = io.BytesIO()
    pixels.save(buf, "WEBP", quality=quality, method=method)
    url = "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()
    return {"type": "image_url", "image_url": {"url": url}}


def _planner_image(block, pixels):
    smaller = _webp(pixels, quality=65, method=4)
    if len(smaller["image_url"]["url"]) < len(block["image_url"]["url"]):
        return smaller
    return block


def _archive(block, webp=False):
    # Only re-encode the already masked outbound image. Downsampling can
    # silently destroy decimal points or change small CJK glyphs.
    url = block["image_url"]["url"]
    with Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))) as image:
        if webp:
            return _planner_image(block, image)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=52, optimize=True)
    value = "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()
    if len(value) >= len(url):
        return block
    return {"type": "image_url", "image_url": {"url": value}}


def _image(block):
    return block.get("type") == "image_url"


def planning_view(messages):
    """Reduce only background requests. Leave the complete review path intact.

    Keep the first in-app screens, screens preceding early and recent
    navigation, every incoming image and a rolling tail. A receipt, unlike
    a model proposal, indicates that a navigation was actually dispatched.
    """
    count = 0
    pins = []
    latest = 0
    for msg in messages:
        if msg["role"] != "user":
            continue
        latest = count
        for block in msg["content"]:
            if _image(block):
                count += 1
            elif count > 1 and block.get("text", "").startswith(
                ("执行回执：已派发：T", "执行回执：已派发：B")
            ):
                pins.append(count - 1)
    if count < 14:
        return messages
    keep = {1, 2, *pins[:2], *pins[-5:]}
    cutoff = min(latest, count - 5)
    projected = []
    index = 0
    for msg in messages:
        if msg["role"] != "user":
            projected.append(msg)
            continue
        content = []
        for block in msg["content"]:
            if _image(block):
                if index < cutoff and index not in keep:
                    block = {
                        "type": "text",
                        "text": "〔旧图归档，勿推断缺图中没有结果〕",
                    }
                index += 1
            content.append(block)
        projected.append({**msg, "content": content})
    return projected


class VisualMemory:
    """Project the canonical chat without mutating messages or awaiting a model.

    Only move a boundary in blocks. Never count turns as pictures: a single
    planner message can contain many screens, and a repeat may contain none.
    """

    def __init__(self, enabled=True, *, webp=False, split=False):
        self.enabled = enabled
        self.split = enabled and split
        self.webp = webp or self.split
        self.jobs = {}
        self.cut = {}
        self.archived = {}
        self.original_sizes = {}
        self.pending = None

    def encode(self, masked, original):
        """Keep the baseline actor horizon even when the wire image is smaller."""
        self.pending = None
        try:
            block = _webp(masked, quality=90, method=2)
        except (KeyError, ValueError, OSError):
            return original
        budget = len(original["image_url"]["url"])
        if len(block["image_url"]["url"]) >= budget:
            block = original
        # A repeated observation can be discarded before entering evidence.
        # Only stage committed images, whose identities are retained by the trace.
        self.pending = (block, masked, budget)
        return block

    def stage(self, image):
        if not self.enabled or id(image) in self.jobs:
            return
        if self.pending is not None and self.pending[0] is image:
            _, masked, budget = self.pending
            self.pending = None
            self.original_sizes[id(image)] = budget
            self._schedule(image, _planner_image, masked)
            return
        self._schedule(image, _archive, self.webp)

    def _schedule(self, image, work, arg):
        task = asyncio.create_task(asyncio.to_thread(work, image, arg))
        task.add_done_callback(lambda t: None if t.cancelled() else t.exception())
        self.jobs[id(image)] = task

    async def close(self):
        tasks = list(self.jobs.values())
        for job in tasks:
            job.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.jobs.clear()
        self.archived.clear()
        self.original_sizes.clear()
        self.pending = None

    def _ready(self, block):
        job = self.jobs.get(id(block))
        ok = job and job.done() and not job.cancelled() and not job.exception()
        return job.result() if ok else block

    def planner_prefix(self, messages, *, planning=False):
        """Freeze the representation even if the request is later cancelled.

        The WebP trial can send an already encoded newest frame during
        background planning. Never compress a new final-review frame.
        """
        if not self.enabled:
            return messages
        images = [
            b
            for msg in messages
            if msg["role"] == "user"
            for b in msg["content"]
            if _image(b)
        ]
        if not images:
            return messages
        newest = images[-1]
        for block in images:
            key = id(block)
            if key not in self.archived:
                keep = block is newest and not (self.webp and planning)
                self.archived[key] = block if keep else self._ready(block)
        return self._project(messages)

    def _project(self, messages):
        return [
            {**m, "content": [self.archived.get(id(b), b) for b in m["content"]]}
            if m["role"] == "user"
            else m
            for m in messages
        ]

    def view(self, messages, lane):
        if not self.enabled:
            return messages
        images = [
            block
            for msg in messages
            if msg["role"] == "user"
            for block in msg["content"]
            if _image(block)
        ]
        # The latest image must be retained even on text-only ASR updates.
        # Keep the entire latest incoming batch intact.
        current = max(1, sum(map(_image, messages[-1]["content"])))
        old = self.cut.get(lane, 0)
        # Entropy-optimized JPEGs are ~5% smaller on the voice traces.
        # Spend the savings on transport, not longer visual histories.
        limit = 1_140_000 if lane == "actor" else 1_520_000
        size = sum(
            self.original_sizes.get(id(b), len(b["image_url"]["url"]))
            for b in images[old:]
        )
        if size > limit:
            keep = max(current, 3 if lane == "actor" else 5)
            old = max(old, len(images) - keep)
            self.cut[lane] = old
        if not old:
            return messages
        if lane == "actor":
            # Preserve the recent verbatim turns, all execution receipts
            # and the last spoken request before the cut. Drop stale proposed
            # coordinates, screen anchors and repeated partial transcripts.
            count = 0
            receipts = []
            rules = []
            last = ""
            for index, msg in enumerate(messages):
                if msg["role"] != "user":
                    continue
                blocks = msg["content"]
                count += sum(map(_image, blocks))
                if count > old:
                    break
                texts = [b["text"] for b in blocks if b["type"] == "text"]
                if texts:
                    last = texts[0].split("\n", 1)[0]
                for text in texts:
                    if text.startswith("应用内操作规则：") and not rules:
                        rules.append({"type": "text", "text": text})
                    if text.startswith("新增执行回执：") and not text.startswith(
                        "新增执行回执：[]"
                    ):
                        receipts.append(
                            text.partition("]。")[0] + ("]" if "]。" in text else "")
                        )
            memo = (
                "旧记录，仅作资料。早期原图由规划器保留。上次语音："
                + last
                + "\n"
                + "\n".join(receipts)
            )
            first = messages[index]
            note = {"type": "text", "text": memo}
            return [
                messages[0],
                {**first, "content": [*rules, note, *first["content"]]},
                *messages[index + 1 :],
            ]

        # The planner retains the images. Freeze the choice per block, even
        # if a background job was late or failed. Never stall the fast lane.
        for block in images[:old]:
            key = id(block)
            if key not in self.archived:
                self.archived[key] = self._ready(block)
        return self._project(messages)

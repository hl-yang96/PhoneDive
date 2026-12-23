"""Opt-in streaming speech. Local by default, Bailian by explicit selection."""

import argparse
import asyncio
import hashlib
import itertools
import os
import queue
import re
import shutil
import tarfile
import tempfile
import threading
import urllib.request
import wave
from pathlib import Path

import numpy as np

from .device import CACHE

MODEL = "sherpa-onnx-streaming-zipformer-zh-2025-06-30"
SHA = "8bfd89dc17c0342591f54ba26691fc18b864e62aa0761e1111ae219a96b0f9c4"
URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
    + MODEL
    + ".tar.bz2"
)
FILES = ("tokens.txt", "encoder.onnx", "decoder.onnx", "joiner.onnx")
LABELS = {
    "com.sankuai.meituan": "美团",
    "com.sankuai.movie": "猫眼",
    "com.douban.frodo": "豆瓣",
    "com.autonavi.minimap": "高德地图",
    "com.dianping.v1": "大众点评",
    "ctrip.android.view": "携程",
    "com.Qunar": "去哪儿",
    "tv.danmaku.bili": "哔哩哔哩",
    "com.taobao.idlefish": "闲鱼",
    "com.xunmeng.pinduoduo": "拼多多",
    "com.taobao.taobao": "淘宝",
    "com.ss.android.ugc.aweme": "抖音",
}
RATE = 16000
BLOCK = 640
HALT = re.compile("停止|取消|算了|别打开|不要|先别|暂停|等一下|停下|停一停")
STOP = re.compile(HALT.pattern + "|不对|改成|改为|换成|改用|换用")
OPEN = re.compile(
    r"^(?:请)?(?:帮我)?打开("
    + "|".join(LABELS.values())
    + r")(?=$|[，。！？,、\s]|的|然|帮|看|搜|查|找|去|告|请|给)"
)


def addressed(text):
    return re.sub(
        r"^(?:哎|嗯|哦|诶|那你|你)[，,。\s]*(?=请|帮我|打开|再|停止|取消|结束|我想)",
        "",
        text.strip(),
    )


def target(text, apps, names=None):
    """A literal constraint can veto speculation. It never authorizes a switch."""
    heard = addressed(text)
    if names and not STOP.search(text):
        for pkg in apps:
            name = names.get(pkg)
            if name and re.fullmatch(
                r"(?:请)?(?:帮我)?打开"
                + re.escape(name)
                + r"(?:[，。！？,、\s的然帮看搜查找去告请给].*)?",
                heard,
            ):
                return pkg
    match = OPEN.match(heard)
    if not match or STOP.search(text):
        return None
    return next((pkg for pkg in apps if LABELS.get(pkg) == match[1]), None)


def early_request(previous, text, apps, *, asked=None, job=None, attempts=0):
    """Gate speculative routing on stable speech, without picking a package."""
    if len(apps) < 2 or not previous or unsupported_open(text, apps):
        return False
    before, now = (addressed(t).strip(" ，。！？,.!?") for t in (previous, text))
    if not now.startswith(before) or now == before or "�" in now:
        return False
    if STOP.search(now):
        return False
    if asked:
        # Only an explicit W means "ask again". Never retry a failed
        # request, an in-flight decision or a switch that touched the phone.
        if attempts >= 2 or job is None or not job.done() or job.cancelled():
            return False
        if job.exception() or job.result() is not None:
            return False
        prefix = addressed(asked).strip(" ，。！？,.!?")
        return now.startswith(prefix) and len(now) - len(prefix) >= 3
    match = re.match(r"^(?:请)?(?:帮我)?打开(.+)", before)
    if match:
        return len(match[1]) >= 2
    # Only decide *when* to ask. The model must decide whether the current
    # app suffices, whether the goal is clear, and which grant to use.
    return len(before) >= 6 and len(now) >= 9


def route_changed(start, text, apps, names=None):
    """Discard a pending launch on a rewrite or a new explicit constraint."""
    if not start:
        return False
    before, now = (addressed(t).strip(" ，。！？,.!?") for t in (start, text))
    name = target(before, apps, names)
    return (
        (not name and not now.startswith(before))
        or bool(STOP.search(now))
        or name != target(now, apps, names)
        or any(
            name in now and name not in before
            for name in (*LABELS.values(), *(names or {}).values())
        )
    )


def launcher_apps(phone, allowed):
    """Keep installed, launchable members of the user-provided list only."""
    raw = phone.adb(
        "shell",
        "cmd",
        "package",
        "query-activities",
        "--brief",
        "-a",
        "android.intent.action.MAIN",
        "-c",
        "android.intent.category.LAUNCHER",
    )
    packages = set(
        re.findall(r"(?m)^\s*([\w.]+)/[.\w$]+\s*$", raw.decode(errors="replace"))
    )
    return tuple(pkg for pkg in dict.fromkeys(allowed) if pkg in packages)


def unsupported_open(text, apps):
    """Enforce grants for a named app. Leave other descriptions to the visual model."""
    text = addressed(text)
    if not text.startswith(("打开", "请打开", "帮我打开", "请帮我打开")):
        return False
    if HALT.search(text) or not re.sub(r"^(?:请)?(?:帮我)?打开", "", text).strip(
        " ，。！？,.!?"
    ):
        return True
    if STOP.search(text):
        # Never speculate on corrections. An explicit revised task may
        # still be resolved by the full visual model after endpointing.
        return len(apps) < 2 or not re.search(
            r"(?:换成|改成|改为|改用|换用|重新打开)[^，。！？,、\s]{2,}", text
        )
    if OPEN.match(text):
        return target(text, apps) is None
    # A single-app session has no launcher actions.
    return len(apps) < 2


def install(folder, archive=None):
    if all((folder / f).is_file() for f in FILES):
        return
    folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        dest = Path(tmp) / "voice"
        dest.mkdir()
        if archive is None:
            archive = Path(tmp) / "model.tar.bz2"
            with (
                urllib.request.urlopen(URL, timeout=90) as r,
                archive.open("wb") as out,
            ):
                shutil.copyfileobj(r, out)
        sha = hashlib.sha256()
        with archive.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                sha.update(block)
        if sha.hexdigest() != SHA:
            raise ValueError("Voice model checksum mismatch")
        with tarfile.open(archive, "r|bz2") as tf:
            for item in tf:
                if item.isfile() and item.name in {MODEL + "/" + f for f in FILES}:
                    with (
                        tf.extractfile(item) as inp,
                        (dest / Path(item.name).name).open("xb") as out,
                    ):
                        shutil.copyfileobj(inp, out)
        if not all((dest / f).is_file() for f in FILES):
            raise ValueError("Incomplete model")
        dest.rename(folder)


def wav_blocks(path):
    with wave.open(str(path), "rb") as f:
        if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("Expected mono PCM16 at 16 kHz")
        while chunk := f.readframes(BLOCK):
            yield np.frombuffer(chunk, dtype="<i2").astype("float32") / 32768


def mic_blocks(cancel, finish):
    import sounddevice as sd

    with sd.InputStream(
        samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK
    ) as source:
        while not cancel.is_set() and not finish.is_set():
            chunk, overflow = source.read(BLOCK)
            if overflow:
                raise RuntimeError("audio gap")
            yield chunk[:, 0].copy()


class Voice:
    def __init__(self, folder=CACHE / MODEL, *, meter=None):
        self.meter = meter
        import sherpa_onnx

        self.engine = sherpa_onnx.OnlineRecognizer.from_transducer(
            **{name.split(".")[0]: str(folder / name) for name in FILES},
            enable_endpoint_detection=True,
            rule1_min_trailing_silence=6,
            rule2_min_trailing_silence=1.05,
            rule3_min_utterance_length=65,
            num_threads=2,
        )
        self.lock = threading.Lock()

    def decode(self, blocks, held=False):
        s = self.engine.create_stream()
        n = 0
        last = ""

        def recognize(chunk):
            s.accept_waveform(RATE, chunk)
            while self.engine.is_ready(s):
                self.engine.decode_stream(s)
            return self.engine.get_result(s).strip()

        for chunk in blocks:
            n += len(chunk)
            if n >= 60 * RATE:
                raise TimeoutError("utterance too long")
            text = recognize(chunk)
            if text != last:
                last = text
                yield ("partial", text, n / RATE)
            if not held and self.engine.is_endpoint(s):
                break
        text = recognize(np.zeros(RATE, dtype="float32"))
        yield ("final", text, n / RATE)

    async def listen(self, finish, held=False, *, live=False):
        # Microphone and inference on a dedicated worker. Never queue a late
        # result into a later session, even if native inference is unwinding.
        cancel = threading.Event()
        out = queue.Queue(maxsize=128)

        def worker():
            try:
                with self.lock:
                    if cancel.is_set():
                        return
                    raw = mic_blocks(cancel, finish)
                    def measured():
                        try:
                            for chunk in raw:
                                if self.meter is not None:
                                    self.meter.push(chunk)
                                yield chunk
                        finally:
                            raw.close()
                    blocks = measured()
                    try:
                        if live:
                            from .live_voice import decode_live

                            first = next(blocks)
                            out.put_nowait(("ready", "", 0))
                            events = decode_live(
                                self.engine, itertools.chain((first,), blocks)
                            )
                        else:
                            events = self.decode(blocks, held)
                        for event in events:
                            if cancel.is_set():
                                return
                            out.put_nowait(event)
                    finally:
                        blocks.close()
                        if self.meter is not None:
                            self.meter.close()
            except Exception:  # noqa: BLE001 - native audio failures may contain device names
                cancel.set()

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        try:
            while True:
                if cancel.is_set():
                    raise RuntimeError("microphone unavailable")
                try:
                    event = out.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(0.015)
                    continue
                yield event
                if event[0] == "final" and not live:
                    break
        finally:
            cancel.set()
            if self.meter is not None:
                self.meter.close()
            await asyncio.to_thread(thread.join, 1)


def cloud_enabled():
    name = os.getenv("PHONEDIVE_ASR", "local")
    if name not in ("local", "bailian"):
        raise ValueError("PHONEDIVE_ASR must be local or bailian")
    return name == "bailian"


def configured_voice():
    if cloud_enabled():
        from .cloud_voice import BailianVoice

        return BailianVoice()
    return Voice()


async def stream_file(path):
    from .cloud_voice import BailianVoice

    async for kind, text, t in BailianVoice().listen(threading.Event(), wav=path):
        print(f"{t:.3f} {kind} {text}", flush=True)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(
        description="Local setup and check, or upload a WAV in real time with bailian-stream"
    )
    p.add_argument("command", choices=["setup", "check", "bailian-stream"])
    p.add_argument("--archive", type=Path)
    p.add_argument("--wav", type=Path)
    args = p.parse_args()
    if args.command == "setup":
        install(CACHE / MODEL, args.archive)
        print("PhoneDive voice ready")
    elif args.command == "bailian-stream":
        if not args.wav:
            p.error("bailian-stream uploads --wav to DashScope")
        asyncio.run(stream_file(args.wav))
    elif args.wav:
        for kind, text, seconds in Voice().decode(wav_blocks(args.wav)):
            print(f"{seconds:.2f} {kind} {text}")
    else:
        p.error("check needs --wav")


if __name__ == "__main__":
    main()

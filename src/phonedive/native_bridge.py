"""Local stdin/stdout link to the macOS application. No listening sockets."""

import asyncio
import base64
import contextlib
import io
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

from .device import Phone, select, server
from .native_android import Android
from .native_session import Conversation
from .video import Video


@contextlib.contextmanager
def shared(serial):
    helper = os.environ.get("PHONEDIVE_LEASE")
    if not helper:
        yield
        return
    args = [
        "--device",
        serial,
        "--owner",
        os.environ["PHONEDIVE_OWNER"],
        "--task",
        f"native-{os.getpid()}",
    ]
    lease = json.loads(subprocess.check_output([helper, "acquire", *args]))["lease"]
    try:
        yield
    finally:
        subprocess.run(
            [helper, "release", *args, "--lease", lease],
            stdout=subprocess.DEVNULL,
            check=True,
        )


def emit(kind, **fields):
    print(
        json.dumps(
            dict(kind=kind, **fields), ensure_ascii=False, separators=(",", ":")
        ),
        flush=True,
    )


def preview(image):
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=84)
    return base64.b64encode(buf.getvalue()).decode()


class Bridge:
    def __init__(self):
        self.device = self.conversation = self.voice = None
        self.mic = False
        self.stop = asyncio.Event()
        self.key = os.environ.pop("DEEPSEEK_API_KEY", "")
        self.audio_key = os.environ.pop("DASHSCOPE_API_KEY", "")
        self.direct = os.environ.get("PHONEDIVE_ENGINE") == "live-video"
        self.gpt_live = self.direct or os.environ.get("PHONEDIVE_ENGINE") == "gpt-live"
        engine = os.environ.get("PHONEDIVE_ENGINE")
        self.engine = engine if engine in ("astra", "sol", "terra") else None
        if self.engine or self.gpt_live:
            from .gpt_live import api_key

            self.key = api_key()
            if self.gpt_live:
                self.audio_key = self.key
        self.ready = False

    def publish(self, kind, **fields):
        if self.stop.is_set():
            return
        try:
            emit(kind, **fields)
        except BrokenPipeError:
            # The window may already be gone. Finish closing voice, model
            # connections and the phone lease without attempting a reconnect.
            self.stop.set()

    async def command(self, msg):
        kind = msg["kind"]
        if kind == "setup":
            if not self.gpt_live and not self.engine:
                self.key = msg.get("key") or self.key
            if self.key and self.conversation:
                self.conversation.configure(self.key)
                self.publish("configured")
            self.ready = True
            return
        c = self.conversation
        if kind in ("end", "close"):
            self.mic = False
            if self.voice:
                self.voice.cancel()
            if c:
                c.pause()
                self.device.touch.interrupt()
            if kind == "close":
                self.stop.set()
                return
            self.publish("mic", on=False)
            # A queued speak must see a finished listener. Otherwise it can
            # report a hot microphone while the only reader is shutting down.
            if self.voice:
                await asyncio.gather(self.voice, return_exceptions=True)
                self.voice = None
            return
        if not c:
            self.publish("error", text="正在连接手机")
            return
        if kind == "speak":
            if not self.audio_key or not c.client:
                self.publish("error", text="请先配置语音和模型密钥")
                return
            if self.direct and not self.mic and self.voice:
                c.pause()
                self.voice.cancel()
                await asyncio.gather(self.voice, return_exceptions=True)
                self.voice = None
            self.mic = True
            self.publish("mic", on=True)
            self.begin_listening()
        if kind == "text":
            if self.direct:
                c.text(msg["text"])
                self.begin_listening()
            else:
                c.update(msg["text"], True, typed=True)
        if kind in ("mouse", "key"):
            if kind == "key" or msg.get("phase") == "down":
                label = "唤醒屏幕" if msg.get("code") == 224 else "导航"
                c.takeover("鼠标" if kind == "mouse" else label)
            self.device.mouse(msg)

    def begin_listening(self):
        if self.voice and not self.voice.done():
            return

        if self.direct:
            self.voice = asyncio.create_task(self.run_direct(self.conversation))
            return

        def source():
            if self.gpt_live:
                from .gpt_live import LiveVoice

                return LiveVoice(self.key, self.publish)
            from .cloud_voice import BailianVoice

            return BailianVoice(key=self.audio_key)

        self.voice = asyncio.create_task(self.conversation.listen(source))

    async def run_direct(self, c):
        while not self.stop.is_set():
            self.publish("video", on=True)
            try:
                await c.stream(voice=self.mic)
            except Exception as exc:  # noqa: BLE001 - reconnect only while the user is listening
                self.publish(
                    "error", text="Live 视频连接中断", reason=type(exc).__name__
                )
            finally:
                self.publish("video", on=False)
            if not self.mic:
                return
            self.publish("listening", text="重新连接 Live 视频")
            await asyncio.sleep(1)

    async def commands(self):
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader()
        transport, _ = await loop.connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(reader), sys.stdin
        )
        try:
            while line := await reader.readline():
                try:
                    await self.command(json.loads(line))
                except Exception:  # noqa: BLE001 - keep independent session channels alive
                    self.publish("error", text="控制暂时不可用，请检查连接")
        finally:
            transport.close()
            self.stop.set()

    async def connected(self, phone, v):
        d = Android(phone, v, edge=720 if self.engine == "terra" else None)
        self.device = d
        if self.direct:
            from .live_direct import Direct

            c = Direct(d, self.publish, self.key)
        else:
            c = Conversation(
                d,
                self.publish,
                self.key,
                gpt_live=self.gpt_live,
                engine=self.engine,
                delta=self.engine
                and os.environ.get("PHONEDIVE_ASTRA_DELTA", "1") == "1",
                fast=self.engine and os.environ.get("PHONEDIVE_ASTRA_FAST") == "1",
            )
        self.conversation = c
        actor = None if self.direct else asyncio.create_task(c.run())
        prepare = asyncio.create_task(asyncio.to_thread(d.load))
        seq = -1
        try:
            self.publish("connected", text="Android", configured=bool(self.key))
            if self.mic:
                self.begin_listening()
            while not self.stop.is_set():
                if v.error:
                    raise ConnectionError()
                if prepare and prepare.done():
                    prepare.result()
                    prepare = None
                    self.publish("catalog", count=len(d.names))
                frame = v.latest()
                if frame and seq != frame[0]:
                    seq = frame[0]
                    pic = frame[2]
                    self.publish(
                        "frame",
                        width=pic.width,
                        height=pic.height,
                        image=await asyncio.to_thread(preview, pic),
                    )
                await asyncio.sleep(0.032)
        finally:
            self.conversation = self.device = None
            with contextlib.suppress(OSError):
                d.touch.interrupt()
            jobs = [j for j in (actor, self.voice, prepare) if j]
            for j in jobs:
                j.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            if not self.direct:
                await c.close()

    async def run(self):
        commands = asyncio.create_task(self.commands())
        try:
            while not self.stop.is_set():
                if not self.ready:
                    await asyncio.sleep(0.04)
                    continue
                try:
                    serial = await asyncio.to_thread(
                        select, os.getenv("PHONEDIVE_SERIAL")
                    )
                    p = Phone(serial, "")
                    with shared(serial), p.lease():
                        v = Video(
                            serial, server(), size=1280, control=True, stay_awake=True
                        )
                        await asyncio.to_thread(v.__enter__)
                        try:
                            await self.connected(p, v)
                        finally:
                            await asyncio.to_thread(v.close)
                except Exception as exc:  # noqa: BLE001 - isolate device or model failure from the session
                    if self.stop.is_set():
                        break
                    self.publish(
                        "disconnected",
                        text="等待安卓设备 · 自动重连",
                        reason=type(exc).__name__,
                    )
                    await asyncio.sleep(1)
        finally:
            commands.cancel()
            await asyncio.gather(commands, return_exceptions=True)


async def main():
    bridge = Bridge()
    if not bridge.gpt_live and not bridge.audio_key:
        path = Path.home() / ".bailian/config.json"
        with contextlib.suppress(OSError, ValueError, KeyError):
            bridge.audio_key = json.loads(path.read_text())["api_key"]
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, bridge.stop.set)
    await bridge.run()


if __name__ == "__main__":
    asyncio.run(main())

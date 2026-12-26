"""Local stdin/stdout link to the macOS application. No listening sockets."""

import asyncio
import base64
import contextlib
import io
import importlib.util
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

from .device import Phone, server
from . import onboarding as setup
from .audio_meter import AudioLevelFeed, WINDOW_SECONDS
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
        self.iphone = False
        self.stop = asyncio.Event()
        self.keys = {name: setup.existing_key(name) for name in ("deepseek", "openai")}
        self.legacy_key = ""
        self.session_keys = {}
        self.source, engine, self.selection_origin = setup.initial_selection(bool(self.keys["deepseek"]))
        self.key = self.keys.get(self.source, "")
        self.audio_key = os.environ.pop("DASHSCOPE_API_KEY", "")
        self.bailian_key = self.audio_key
        self.set_engine(engine)
        self.codex = dict(installed=False, authenticated=False, state="checking", auth_kind="none", reason="正在检查本机 Codex")
        self.device_info = dict(state="checking", connected=False, count=0, selected=False, steps=[])
        self.reconfigure = asyncio.Event()
        self.login_task = None
        self.refresh_task = None
        self.busy = False
        self.key_pending = False
        self.setup_text = ""
        self.voice_installed = importlib.util.find_spec("sounddevice") is not None
        self.audio_generation = 0
        self.audio_feed = None
        self.ready = False

    def set_engine(self, engine):
        self.direct = engine == "live-video"
        self.gpt_live = self.direct or engine == "gpt-live"
        self.engine = engine if engine in ("astra", "sol", "terra", "codex") else None
        self.audio_key = self.key if self.gpt_live else self.bailian_key

    @property
    def configured(self):
        return self.codex.get("state") == "ready" if self.source == "codex" else bool(self.source and self.key)

    def status(self, text=None):
        if text is not None:
            self.setup_text = text
        sources = []
        for name, title in (("codex", "Codex · ChatGPT 账号"), ("openai", "OpenAI API"), ("deepseek", "DeepSeek API")):
            configured = self.codex.get("state") == "ready" if name == "codex" else bool(self.keys[name])
            reason = self.codex.get("reason", "") if name == "codex" else "使用已有环境变量或 ~/.config/phonedive/" + name + ".key；API 按服务商规则计费。"
            sources.append(dict(id=name, title=title, available=self.codex.get("installed", False) if name == "codex" else True, configured=configured, recommended=name == "codex", reason=reason))
        voice = bool((self.key if self.gpt_live else self.audio_key) and self.voice_installed)
        self.publish("setup_status", selected=self.source, selection_origin=self.selection_origin, engine=self.engine or ("live-video" if self.direct else "gpt-live" if self.gpt_live else ""), configured=self.configured, sources=sources, codex=self.codex, device=self.device_info, voice=dict(available=voice, reason="" if voice else "语音为可选项：安装 .[voice] 并配置 DASHSCOPE_API_KEY；无需语音也可直接输入文字。"), busy=self.busy or self.key_pending, text=self.setup_text)

    async def refresh_setup(self):
        codex = await asyncio.to_thread(setup.codex_status)
        if self.stop.is_set():
            return
        self.codex = codex
        # Key files may have been configured while the window stayed open.
        for name in self.keys:
            self.keys[name] = self.session_keys.get(name) or setup.existing_key(name) or (self.legacy_key if name == "deepseek" else "")
        if self.source in self.keys:
            key = self.keys[self.source]
            if key != self.key:
                previous = self.key
                self.key = key
                if previous and self.conversation:
                    # A configured client retains its original credential.
                    # Stop it before accepting input with the replacement.
                    self.conversation.pause()
                    self.device.touch.interrupt()
                    self.mic = False
                    self.reset_audio()
                    if self.voice:
                        self.voice.cancel()
                    self.reconfigure.set()
                    self.publish("mic", on=False)
                elif key and self.conversation:
                    self.conversation.configure(key)
        self.status()

    def request_setup_refresh(self):
        # A slow official CLI must not hold up manual control or stop. Share
        # one probe between settings, login and periodic diagnostics.
        if self.refresh_task is None or self.refresh_task.done():
            async def check():
                try:
                    await self.refresh_setup()
                except asyncio.CancelledError:
                    raise
                except Exception:  # noqa: BLE001 - never expose CLI diagnostics
                    self.status("暂时无法刷新配置，请稍后重试")
            self.refresh_task = asyncio.create_task(check())
        return self.refresh_task

    async def configure_source(self, source, engine="terra"):
        if source not in setup.SOURCES or engine not in setup.API_ENGINES:
            self.status("请选择支持的模型来源")
            return
        await asyncio.to_thread(setup.save_selection, source, engine)
        changed = source != self.source or (source == "openai" and engine != (self.engine or ("live-video" if self.direct else "gpt-live")))
        self.source = source
        self.key = self.keys.get(source, "")
        self.set_engine("codex" if source == "codex" else engine if source == "openai" else None)
        if changed:
            self.mic = False
            self.reset_audio()
            if self.conversation:
                self.conversation.pause()
                self.device.touch.interrupt()
            if self.voice:
                self.voice.cancel()
            self.reconfigure.set()
            self.publish("mic", on=False)
        self.status("")

    async def login_codex(self):
        try:
            await asyncio.shield(self.request_setup_refresh())
            if self.codex.get("state") == "ready":
                self.status("已启用本机 Codex 的 ChatGPT 登录")
                return
            opened = await asyncio.to_thread(setup.launch_codex_login)
            if not opened:
                self.status("无法打开官方登录，请在终端运行 codex login 后刷新。")
                return
            self.status("请在官方 Codex 登录窗口完成 ChatGPT 授权；完成后会自动启用。")
            for _ in range(60):
                await asyncio.sleep(2)
                await asyncio.shield(self.request_setup_refresh())
                if self.codex.get("state") == "ready" or self.stop.is_set():
                    if self.codex.get("state") == "ready":
                        self.status("已启用本机 Codex 的 ChatGPT 登录")
                    break
            else:
                self.status("登录仍未完成，可完成官方授权后刷新或重试。")
        except (OSError, ValueError, subprocess.SubprocessError):
            self.status("未能打开官方登录，可重试或在终端运行 codex login 后刷新。")
        finally:
            self.busy = False
            self.status()

    def publish(self, kind, **fields):
        if self.stop.is_set():
            return
        try:
            emit(kind, **fields)
        except BrokenPipeError:
            # The window may already be gone. Finish closing voice, model
            # connections and the phone lease without attempting a reconnect.
            self.stop.set()

    def reset_audio(self):
        self.audio_generation += 1
        if self.audio_feed is not None:
            self.audio_feed.close()
        self.audio_feed = None
        self.publish("audio_level", levels=[], ready=False, generation=self.audio_generation)

    def new_audio_feed(self):
        self.reset_audio()
        feed = AudioLevelFeed()
        self.audio_feed = feed
        return feed

    def publish_audio(self):
        feed = self.audio_feed
        if feed is None or not self.mic or self.stop.is_set():
            return
        generation = self.audio_generation
        ready, levels, changed = feed.take()
        if (levels or changed) and feed is self.audio_feed and generation == self.audio_generation:
            self.publish("audio_level", levels=levels, ready=ready, generation=generation)

    async def audio_events(self):
        while not self.stop.is_set():
            self.publish_audio()
            await asyncio.sleep(WINDOW_SECONDS)

    async def command(self, msg):
        if self.stop.is_set():
            return
        kind = msg["kind"]
        if kind == "setup":
            self.key_pending = bool(msg.get("key_pending", False))
            if not self.source and msg.get("key"):
                self.source = "deepseek"
            if self.source == "deepseek":
                self.key = msg.get("key") or self.key
                self.legacy_key = self.key
                self.keys["deepseek"] = self.key
            if self.key and self.conversation:
                self.conversation.configure(self.key)
                self.publish("configured")
            self.ready = True
            self.status()
            return
        if kind == "session_key":
            source = msg.get("source")
            key = msg.get("key")
            if (msg.get("consent") is not True or source not in self.keys or not isinstance(key, str)
                    or not 1 <= len(key.strip()) <= 8192 or not key.strip().isprintable()):
                return
            await self.command({"kind":"end"})
            self.keys[source] = self.session_keys[source] = key.strip()
            await self.configure_source(source)
            self.reconfigure.set()
            return
        if kind == "platform":
            target = msg.get("target")
            if target not in ("android", "iphone") or msg.get("consent") is not True:
                return
            self.iphone = target == "iphone"
            await self.command({"kind": "end"})
            self.reconfigure.set()
            self.publish("disconnected", text="正在切换设备")
            return
        if kind == "refresh_setup":
            self.request_setup_refresh()
            return
        if kind in ("configure", "login_codex"):
            if msg.get("consent") is not True:
                self.status("请明确选择模型来源后继续")
                return
            await self.configure_source("codex" if kind == "login_codex" else msg.get("source"), msg.get("engine", "terra"))
            if kind == "login_codex" and not self.busy:
                self.busy = True
                self.status()
                self.login_task = asyncio.create_task(self.login_codex())
            return
        c = self.conversation
        if kind in ("end", "close"):
            self.mic = False
            self.reset_audio()
            if self.voice:
                self.voice.cancel()
            if c:
                c.pause()
                self.device.touch.interrupt()
            if kind == "close":
                self.stop.set()
                for job in (self.refresh_task, self.login_task):
                    if job:
                        job.cancel()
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
        if kind in ("text", "speak") and self.reconfigure.is_set():
            self.publish("error", text="正在切换模型来源，请稍后重新输入")
            return
        if kind == "speak":
            if not (self.key if self.gpt_live else self.audio_key) or not self.voice_installed or not c.client:
                self.publish("error", text="请先配置语音识别和模型来源；也可直接输入文字")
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
            if not self.configured:
                self.status("请先在设置中选择并配置模型来源")
                return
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

                return LiveVoice(self.key, self.publish, meter=self.new_audio_feed())
            from .cloud_voice import BailianVoice

            return BailianVoice(key=self.audio_key, meter=self.new_audio_feed())

        self.voice = asyncio.create_task(self.conversation.listen(source))

    async def run_direct(self, c):
        while not self.stop.is_set():
            self.publish("video", on=True)
            try:
                if self.mic:
                    await c.stream(voice=True, meter=self.new_audio_feed())
                else:
                    await c.stream(voice=False)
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

    async def iphone_session(self):
        from .mirroring import MirrorVideo, MirroredPhone
        v = MirrorVideo()
        try:
            await asyncio.to_thread(v.start)
            if not self.iphone or self.reconfigure.is_set():
                return
            self.device_info = dict(state="connected", connected=True, count=1, selected=True, steps=[])
            self.status()
            await self.connected(None, v, override=MirroredPhone(v, edge=720 if self.engine=="terra" else None))
        except Exception as error:
            if not self.iphone or self.stop.is_set():
                return
            self.publish("disconnected", text="等待 iPhone 镜像")
            hint = "请在系统设置允许屏幕录制与辅助功能。" if str(error)=="permission" else "保持一个竖屏镜像窗口可见，完成连接后重新检测。"
            self.device_info = dict(state="mirror", connected=False, count=0, selected=False, steps=[hint])
            self.status()
            await asyncio.sleep(1.3)
        finally:
            await asyncio.to_thread(v.close)

    async def connected(self, phone, v, override=None):
        pure_vision = os.environ.get("PHONEDIVE_PURE_VISION") == "1"
        d = override or Android(
            phone,
            v,
            edge=720 if self.engine == "terra" else None,
            text_audit=not pure_vision,
        )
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
            self.publish("connected", text="iPhone 镜像" if override else "Android", configured=self.configured)
            if self.mic:
                self.begin_listening()
            while not self.stop.is_set() and not self.reconfigure.is_set():
                if v.error:
                    raise ConnectionError(str(v.error))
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
            self.reset_audio()
            with contextlib.suppress(OSError):
                d.close()
            jobs = [j for j in (actor, self.voice, prepare) if j]
            for j in jobs:
                j.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            if not self.direct:
                await c.close()

    async def run(self):
        commands = asyncio.create_task(self.commands())
        async def diagnostics():
            while not self.stop.is_set():
                await asyncio.shield(self.request_setup_refresh())
                await asyncio.sleep(10)
        checks = asyncio.create_task(diagnostics())
        audio = asyncio.create_task(self.audio_events())
        try:
            while not self.stop.is_set():
                if not self.ready:
                    await asyncio.sleep(0.04)
                    continue
                try:
                    self.reconfigure.clear()
                    if self.iphone:
                        await self.iphone_session()
                        continue
                    self.device_info, serial = await asyncio.to_thread(setup.device_status, os.getenv("PHONEDIVE_SERIAL"))
                    self.status()
                    if not serial:
                        await asyncio.sleep(2)
                        continue
                    try:
                        jar = server()
                    except (OSError, RuntimeError):
                        self.device_info.update(state="setup_required", connected=False, steps=["投屏组件尚未安装或校验失败。请在安装 PhoneDive 的同一环境运行 phonedive setup，然后点击重新检测。"])
                        self.status()
                        await asyncio.sleep(2)
                        continue
                    if self.iphone or self.reconfigure.is_set():
                        continue
                    p = Phone(serial, "")
                    with shared(serial), p.lease():
                        v = Video(
                            serial, jar, size=1280, control=True, stay_awake=True
                        )
                        await asyncio.to_thread(v.__enter__)
                        try:
                            if not self.iphone and not self.reconfigure.is_set():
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
                    self.device_info = dict(state="reconnecting", connected=False, count=0, selected=False, steps=["连接暂时中断，正在重新检查 USB 与设备授权状态。若未安装投屏组件，请先运行 phonedive setup。"])
                    self.status()
                    await asyncio.sleep(1)
        finally:
            self.reset_audio()
            jobs = [j for j in (commands, checks, audio, self.login_task, self.refresh_task) if j]
            for j in jobs:
                j.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)


async def main():
    bridge = Bridge()
    # An explicit configuration directory is an isolated setup. Do not read
    # credentials from the user's unrelated legacy Bailian configuration.
    if not bridge.gpt_live and not bridge.audio_key and not os.getenv("PHONEDIVE_CONFIG_DIR"):
        path = Path.home() / ".bailian/config.json"
        with contextlib.suppress(OSError, ValueError, KeyError):
            bridge.audio_key = json.loads(path.read_text())["api_key"]
            bridge.bailian_key = bridge.audio_key
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, bridge.stop.set)
    await bridge.run()


if __name__ == "__main__":
    asyncio.run(main())

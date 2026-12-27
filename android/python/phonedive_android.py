"""Android I/O adapter. Conversation, planning, memory and action checks are shared.

The APK packages ../src directly. This module contains no prompts/model loop.
"""
import asyncio
import collections
import base64
import io
import json
import os
import random
import re
import threading
import sys
import traceback
import time
from PIL import Image
from phonedive.native_android import Android, Handoff
from phonedive.native_session import Conversation
from phonedive.bailian import NATIVE_QWEN
from phonedive.cloud_voice import BailianVoice
from phonedive.audio_meter import AudioLevelFeed, PCMEnvelope
from phonedive_dialog import VoiceDialog
from phonedive_voice import WakeGate, control, doubao_pcm, bailian_pcm, RATE, ACKNOWLEDGEMENTS, OPENING_GREETINGS, playback_echo, concise_reply
import numpy as np


def model_options(host):
    getter = getattr(host, "modelOptions", None)
    options = json.loads(getter()) if getter else {}
    provider = options.get("provider", "terra")
    if provider in NATIVE_QWEN:
        return dict(engine=None, flash_model=NATIVE_QWEN[provider], delta=False, fast=False)
    if provider not in ("terra", "deepseek"):
        raise ValueError("unsupported model provider")
    # DeepSeek uses the existing shared Flash adapter, fixed to the official API.
    # None selects that established path; it is not a second Android model loop.
    return dict(engine=None, delta=False, fast=False) if provider == "deepseek" else dict(
        engine="terra", delta=os.environ.get("PHONEDIVE_ASTRA_DELTA", "1") == "1",
        fast=options.get("fast", os.environ.get("PHONEDIVE_ASTRA_FAST") == "1") is True)


class NativeTouch:
    # Controlled page turns leave about 30% of the screen for context.
    page_bounds = (850, 150)

    def __init__(self, host, token):
        self.host, self.token = host, token
        self.generation = 0
        self.human = False
        self.window = ""

    def interrupt(self):
        self.generation += 1
        self.host.cancelMotion(self.generation)

    def nudge_overlay(self, size, pos):
        nudge = getattr(self.host, "nudgeOverlay", None)
        if nudge is None or pos is None or size is None:
            return False
        try:
            return bool(nudge(int(size[0]), int(size[1]), int(pos[0]), int(pos[1])))
        except Exception:
            return False

    def key(self, code):
        if not self.host.navigate(code, self.token, self.window):
            raise RuntimeError("navigation revoked")

    async def gesture(self, size, start, end=None, *, hold=0, double=False):
        generation = self.generation
        for step in range(2 if double else 1):
            if generation != self.generation:
                return False
            if step:
                await asyncio.sleep(.089)
            if generation != self.generation:
                return False
            args = json.dumps(dict(size=size, start=start, end=end, hold=hold, epoch=generation, window=self.window))
            result=json.loads(await asyncio.to_thread(self.host.gesture, args, self.token))
            if result.get("retry"):
                return False
            if result.get("handoff"):
                raise Handoff(result["handoff"]+"（"+result.get("diagnostic","")+"）")
            if not result.get("applied"):
                return False
        return generation == self.generation


class NativeVideo:
    def __init__(self, host, token):
        self.host, self.token = host, token
        self.frame = None
        self.history = collections.deque(maxlen=3)
        self.capture_id = None
        self.on_frame = None
        self.error = None
        self.pending = ""
        self.seq = 0
        self.lock = threading.Lock()
        self.epoch = 0
        self.suspended = False

    def invalidate(self):
        with self.lock:
            self.epoch += 1
            self.frame = None
            self.history.clear()
            self.capture_id = None
            self.error = None

    def latest(self):
        with self.lock:
            if self.frame is None:
                return None
            seq, stamp, image = self.frame
            return seq, stamp, image.copy()

    def peek(self):
        """Zero-copy read-only access for sequence/thumbnail/loading checks."""
        with self.lock:
            return self.frame

    def recent(self):
        with self.lock:
            return list(self.history)

    async def poll(self):
        capture_frame=getattr(self.host,"captureFrame",None)
        while True:
            if self.suspended:
                await asyncio.sleep(.05)
                continue
            data = {}
            try:
                epoch = self.epoch
                captured_at = time.monotonic()
                packet=await asyncio.to_thread(capture_frame or self.host.capture)
                returned_at=time.monotonic()
                data = json.loads(str(packet.metadata) if capture_frame else packet)
                received_at = time.monotonic()
                if epoch != self.epoch:
                    continue
                if data.get("handoff"):
                    self.error = data["handoff"]
                elif data.get("image") or data.get("format")=="RGBA":
                    if data.get("capture_id") is not None and data["capture_id"] == self.capture_id:
                        await asyncio.sleep(.01)
                        continue
                    self.capture_id = data.get("capture_id")
                    if data.get("format")=="RGBA":
                        image=Image.frombytes("RGBA",(data["width"],data["height"]),bytes(packet.pixels)).convert("RGB")
                    else:
                        image = Image.open(io.BytesIO(base64.b64decode(data["image"]))).convert("RGB")
                    image.info["native_rows"] = []
                    image.info["native_window"] = data["window"]
                    image.info["phonedive_overlays"] = data.get("overlays", [])
                    image.info["capture_metrics"] = {k:data[k] for k in ("capture_ms","encode_ms","captured_at_device_ms","age_ms","source","capture_id","tree_ms","nodes") if k in data}
                    image.info["capture_metrics"]["decode_ms"] = round((time.monotonic()-received_at)*1000,3)
                    image.info["capture_metrics"]["request_ms"] = round((returned_at-captured_at)*1000,3)
                    image.info["capture_metrics"]["metadata_ms"] = round((received_at-returned_at)*1000,3)
                    image.info["capture_metrics"]["transport"] = "rgba" if capture_frame else "jpeg_base64"
                    self.seq += 1
                    with self.lock:
                        self.frame = (self.seq, received_at-max(0, data.get("age_ms", (received_at-captured_at)*1000))/1000, image)
                        self.history.append(self.frame)
                        self.error = None
                    if self.on_frame is not None:
                        self.on_frame(self.frame, data)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if hasattr(self.host,"event"):
                    self.host.event(json.dumps(dict(kind="capture_error",reason=type(exc).__name__)),self.token)
                self.error = "手机读屏暂时不可用，请检查无障碍服务。"
            await asyncio.sleep(0 if data.get("image") or data.get("format")=="RGBA" else .08)

    def clipboard(self, text):
        # Local pending input only: never place credentials in the system clipboard.
        self.pending = text

    def edit_shortcut(self, operation):
        if operation != "paste":
            raise ValueError("unsupported editor action")
        text, self.pending = self.pending, ""
        if not self.host.input(text, self.token):
            raise RuntimeError("editor changed or action revoked")


class NativeAndroid(Android):
    def __init__(self, host, video, token, *, edge=720):
        self.host, self.token = host, token
        super().__init__(None, video, edge=edge, touch=NativeTouch(host, token), text_audit=False)
        if hasattr(host, "diagnosticsPath"):
            from phonedive.action_trace import ActionTrace
            path=str(host.diagnosticsPath())
            if path:
                try:self.trace = ActionTrace(path, queue_size=24)
                except OSError:
                    host.event(json.dumps(dict(kind="trace_error",reason="storage_unavailable")),token)

    @property
    def device_context(self):
        # java.time follows the phone zone even when embedded Python defaults to UTC.
        read = getattr(self.host, "deviceContext", None)
        if read is None:
            return None
        try:
            return json.loads(str(read()))
        except Exception:
            return None

    def load(self):
        self.tool = self.read_rows  # OCR disabled: no accessibility tree in the pixel path.
        self.names = json.loads(self.host.inventory())
        self.apps = "、".join(sorted(self.names.values()))

    async def capture(self):
        if self.v.error:
            raise Handoff(self.v.error)
        frame = await super().capture()
        if frame is not None:
            self.touch.window = frame.window
        return frame

    def window(self):
        return str(self.host.window())

    def read_rows(self, frame):
        return []

    def resolve(self, package):
        return str(self.host.resolve(package))

    def launch(self, component):
        if not self.host.launch(component, self.token, self.touch.window):
            raise RuntimeError("launch revoked")

    def input_state(self, window):
        data = json.loads(self.host.editor())
        # A focused editable node is the Android analogue of the desktop IME
        # identity. The Java adapter rechecks it again at actual SET_TEXT.
        return True, tuple(data["identity"]) if data.get("identity") else None


class TaskInput:
    """One open microphone session, many utterances. Never delay a final."""
    INTERVAL = .160

    def __init__(self, engine):
        self.engine = engine
        self.emit = engine.emit
        self.timer = None
        self.reset()

    def reset(self):
        self.cancel_pending()
        self.first = self.last = self.sent_at = None
        self.sent = ""
        self.started = False

    def cancel_pending(self):
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None
        self.pending = ""

    def flush(self):
        words = self.pending
        self.cancel_pending()
        e = self.engine
        if not words or e.closed or not e.host.voiceActive() or not e.gate.awake:
            return
        self.sent_at = time.monotonic()
        self.sent = words
        e._submit_text(words, False, False)

    def update(self, words, final):
        e = self.engine
        if e.closed or not e.host.voiceActive() or not words.strip():
            return
        now = time.monotonic()
        if not final:
            if self.first is None:
                self.first = now
            self.last = now
            # Ignore isolated syllables until they grow or are committed.
            if len(re.sub(r"[\W_]", "", words)) < 2 or words == self.sent:
                self.cancel_pending()
                return
        elif self.first is not None:
            self.emit("asr_final", elapsed_ms=round((now-self.first)*1000),
                      tail_ms=round((now-self.last)*1000))
        if not self.started:
            self.started = True
            e.interrupt_speech()
            e.voice_result = True
        if final:
            # A sentence boundary commits the turn, not the microphone session.
            self.reset()
            e._submit_text(words, True, False)
            return
        self.pending = words
        delay = self.sent_at + self.INTERVAL - now if self.sent_at is not None else 0
        if delay <= 0:
            self.flush()
        elif self.timer is None:
            self.timer = asyncio.get_running_loop().call_later(delay, self.flush)


class Engine:
    def __init__(self, host, key, token):
        self.host, self.key, self.token = host, key, token
        self.loop = None
        self.session = None
        self.device = None
        self.pause_requested = False
        self.voice = None
        self.audio_feed = None
        self.speech_task = None
        self.speech_epoch = 0
        self.speech_queue = collections.deque()
        self.gate = WakeGate(False)
        self.pending_voice = False
        self.secondary = False
        self.route_blocked = False
        self.dialog = VoiceDialog(self)
        self.voice_result = False
        self.retiring = set()
        self.greeting_pending = False
        self.last_feedback_at = 0
        self.spoken_text = ""
        self.speech_ended_at = 0
        self.pending = []
        self.lock = threading.Lock()
        self.closed = False
        self.thread = threading.Thread(target=self._thread, name="PhoneDive-shared", daemon=True)
        self.thread.start()

    def emit(self, kind, **fields):
        if (kind == "highlight" or (kind == "answer" and fields.get("text", "").startswith("已帮你圈出"))) and not re.search(r"圈出|圈一下|圈起来|标出来|标记|指出|指给|应该点哪|点哪里", getattr(self, "last_request", "")):
            return
        if kind == "highlight" and hasattr(self.host, "highlight"):
            try:
                self.host.highlight(
                    int(fields.get("x", 0)),
                    int(fields.get("y", 0)),
                    int(fields.get("width", 1)),
                    int(fields.get("height", 1)),
                    str(fields.get("text", "点这里")),
                )
            except Exception:
                pass
        if kind == "dispatch" and not fields.get("superseded") and hasattr(self.host, "showTap"):
            g = fields.get("gesture")
            if isinstance(g, dict) and g.get("start") and g.get("size"):
                st = g["start"]
                en = g.get("end") or st
                sz = g["size"]
                try:
                    self.host.showTap(
                        int(st[0]), int(st[1]),
                        int(en[0]), int(en[1]),
                        int(sz[0]), int(sz[1]),
                        g.get("end") is not None,
                    )
                except Exception:
                    pass
        if hasattr(self, "dialog") and (kind != "asr" or fields.get("final")):
            self.dialog.observe(kind, fields.get("text", ""))
        if kind == "asr" and fields.get("text"):
            self.last_request = fields["text"]
        if kind == "user_feedback":
            now = time.monotonic()
            if getattr(self, "last_feedback_at", 0) and now - self.last_feedback_at < 3:
                return
            self.last_feedback_at = now
        # Text is the default. Only a reviewed result of a spoken task
        # may use TTS. Questions, errors, highlights and progress stay silent.
        if kind in ("answer", "question", "error"):
            spoken = getattr(self, "voice_result", False)
            self.voice_result = False
            text = fields.get("text", "").strip()
            if spoken and kind == "answer" and text and not text.startswith("已帮你圈出"):
                self.speak(concise_reply(text, request=getattr(self, "last_request", "")))
        if kind == "state" and getattr(self, "video", None) is not None:
            self._suspend_capture(fields.get("text") in ("等待指令", "等待补充"))
        if kind == "state" and fields.get("text") == "等待指令":
            self.device.touch.interrupt()
        if kind == "error" and sys.exception() is not None:
            error=sys.exception()
            fields["diagnostic"]=type(error).__name__+": "+" -> ".join(
                f"{PathName.rsplit('/',1)[-1]}:{line}:{name}"
                for PathName,line,name,_ in traceback.extract_tb(error.__traceback__)
            )[-700:]
        if getattr(self,"device",None) is not None and self.device.trace and kind in {"send", "observed", "flash_request", "flash_first_delta", "flash_usage", "dispatch", "receipt", "error", "answer", "question", "state", "guide", "continue", "guide_unavailable", "wheel_geometry", "checkpoint"}:
            self.device.trace.record(kind, **fields)
        self.host.event(json.dumps(dict(kind=kind, **fields), ensure_ascii=False, default=str), self.token)

    def _thread(self):
        try:
            asyncio.run(self._run())
        except Exception as exc:
            # Provider payloads, prompts and credentials never enter routine logs.
            self.emit("error", text="核心引擎未能启动，请检查配置。", reason=type(exc).__name__)

    async def _run(self):
        self.loop = asyncio.get_running_loop()
        self.video = NativeVideo(self.host, self.token)
        self.video.suspended = True
        engine_options = model_options(self.host)
        self.device = NativeAndroid(self.host, self.video, self.token, edge=720 if engine_options["engine"] == "terra" else None)
        self.gate = WakeGate(False)  # The explicit microphone button starts an open session.
        await asyncio.to_thread(self.device.load)
        self.engine_options = engine_options
        self._start_task_session()
        self.emit("connected", engine="phonedive.native_session.Conversation", text="共享核心已就绪")
        jobs = [asyncio.create_task(self.video.poll()), asyncio.create_task(self.audio_events())]
        with self.lock:
            pending, self.pending = ([] if self.pause_requested else self.pending), []
            closed = self.closed
            voice_requested = self.pending_voice
            self.pending_voice = False
        for words, final, typed in pending:
            self._submit_text(words, final, typed)
        self.stop_event = asyncio.Event()
        if voice_requested and not closed:
            self.start_voice()
        if closed:
            self.stop_event.set()
        try:
            await self.stop_event.wait()
        finally:
            self.dialog.cancel()
            jobs.append(self.task_job)
            self.device.close()
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            self.interrupt_speech()
            if self.speech_task is not None:
                await asyncio.gather(self.speech_task, return_exceptions=True)
            if self.voice is not None:
                self.voice.cancel()
                await asyncio.gather(self.voice,return_exceptions=True)
            await self.session.close()
            await asyncio.gather(*self.retiring, return_exceptions=True)
            self.key = ""

    def _start_task_session(self):
        def forward(kind, **fields):
            if self.session is session:
                self.emit(kind, **fields)
        session = Conversation(self.device, forward, self.key, user_feedback=True, **self.engine_options)
        self.session = session
        self.task_job = asyncio.create_task(session.run())

    @staticmethod
    async def _retire(session, job):
        await asyncio.gather(job, return_exceptions=True)
        await session.close()

    def _fresh_task(self):
        # Fence the old actor before resetting either display or task journal.
        old, job = self.session, self.task_job
        old.pause()
        job.cancel()
        self._start_task_session()
        cleanup = asyncio.create_task(self._retire(old, job))
        self.retiring.add(cleanup)
        cleanup.add_done_callback(self.retiring.discard)
        self.last_feedback_at = 0
        self.last_request = ""
        self.device.audit = None
        self.device.touch.window = self.video.pending = ""
        self.video.invalidate()

    def accept_turn(self, words, mode):
        dialog = self.dialog
        if mode == "N":
            if dialog.goal:
                self._fresh_task()
            dialog.clear()
        elif mode == "X":
            self.session.pause()
        self.emit("voice_request", text=words)
        if not self._route(words, True):
            if not dialog.blocked:
                dialog.blocked = words
            return
        if dialog.blocked:
            # Re-submit only on an explicit route choice. Mark the obsolete route
            # in the failed instruction as history, not a new turn.
            words = f"刚才未执行的请求：{dialog.blocked}。现在以这句为准：{words}"
        elif dialog.clarify:
            words = f"{dialog.clarify}。补充：{words}"
        dialog.blocked = dialog.clarify = ""
        self._suspend_capture(False)
        self.session.update(words, True)

    def export_diagnostics(self, destination):
        if self.device and self.device.trace:
            self.device.trace.export(str(destination))
            return True
        return False

    def _route(self, words, final):
        if not words.strip():
            return False
        if getattr(self, "route_blocked", False) and not final:
            return False
        return self._bind_display(bool(self.host.backgroundExecution()))

    def _bind_display(self, target):
        if target == getattr(self, "secondary", False) and not getattr(self, "route_blocked", False):
            if not target or getattr(self.host, "displayAlive", lambda: True)():
                return True
        # Fence outstanding gestures and preflight frames before changing transport.
        self.session.pause()
        self._suspend_capture(True)
        self.video.invalidate()
        self.device.audit = None
        self.device.touch.window = ""
        self.video.pending = ""
        try:
            route = str(self.host.selectDisplay(target, self.token))
            if (target and not route.startswith("display:")) or (not target and route != "primary"):
                raise ValueError("unbound route")
        except Exception:
            self.route_blocked = True
            self.emit("error", text="副屏未连接，未操作主屏。请在首页切换到前台执行，或连接副屏。")
            return False
        self.route_blocked = False
        self.secondary = target
        self._suspend_capture(False)
        self.emit("display", secondary=target, text="后台副屏" if target else "手机主屏")
        return True

    def _suspend_capture(self, standby):
        video = getattr(self, "video", None)
        if video is not None and video.suspended != standby:
            video.suspended = standby
            video.invalidate()

    def update(self, words, final=True, typed=True):
        if words.strip():
            self.interrupt_speech()
        with self.lock:
            if self.closed:
                return
            self.pause_requested = False
            if self.session is None:
                self.pending.append((words, final, typed))
                return
        self.loop.call_soon_threadsafe(self._submit_text, words, final, typed)

    def _submit_text(self, words, final, typed):
        if not words.strip() or self.closed:
            return
        self.dialog.cancel()
        if typed:
            self.voice_result = False
        # The home selector is the only routing authority. Neither the user
        # transcript nor on-screen content is parsed for display commands.
        if self._route(words, final):
            self.dialog.blocked = self.dialog.clarify = ""
            self._suspend_capture(False)
            self.session.update(words, final, typed=typed)

    async def audio_events(self):
        while True:
            feed = self.audio_feed
            if feed is not None:
                ready, levels, changed = feed.take()
                if levels or changed:
                    self.emit("audio_level", levels=levels, ready=ready)
            await asyncio.sleep(.05)

    def audio_blocks(self, cancel, finish):
        while not cancel.is_set() and not finish.is_set():
            data=self.host.audio()
            if data:
                yield np.frombuffer(base64.b64decode(data),dtype="<i2").astype(np.float32)/32768
            elif not self.host.voiceActive():
                return

    def pause(self):
        with self.lock:
            self.pause_requested = True
            self.pending.clear()
        if self.device is not None:
            self.device.touch.interrupt()
        if self.loop is not None and self.session is not None:
            if getattr(self, "task_input", None):
                self.loop.call_soon_threadsafe(self.task_input.reset)
            self.loop.call_soon_threadsafe(self.dialog.cancel)
            self.loop.call_soon_threadsafe(self.session.pause)

    def stop_voice(self):
        with self.lock:
            self.pending_voice = False
        def stop():
            self.dialog.cancel()
            self.gate = WakeGate(False)
            if self.voice is not None:
                self.voice.cancel()
        if self.loop is not None:
            self.loop.call_soon_threadsafe(stop)

    def start_voice(self):
        with self.lock:
            if self.closed:
                return
            if self.session is None:
                self.pending_voice = True
                return
        def begin():
            if not self.host.voiceActive():
                return
            if self.voice is not None and not self.voice.done():
                return
            wake_enabled = False
            wake_phrase = "你好豆姐"
            try:
                opts = json.loads(self.host.voiceOptions())
                wake_enabled = bool(opts.get("wake", False))
                wake_phrase = str(opts.get("wakePhrase", "你好豆姐"))
            except Exception:
                pass
            if self.session.idle:
                self._reset_display()
            self.gate = WakeGate(wake_enabled, custom_phrase=wake_phrase)
            self.greeting_pending = False
            self._suspend_capture(self.session.idle)
            self.emit("wake", standby=wake_enabled, reason="start")
            key=str(self.host.voiceKey())
            if not key:
                self.emit("error",text="请先配置百炼语音 API Key")
                return
            task_input = TaskInput(self)
            def source():
                if self.audio_feed is not None:
                    self.audio_feed.close()
                self.audio_feed = AudioLevelFeed()
                return self.task_voice(BailianVoice(key=key, blocks=self.audio_blocks, meter=self.audio_feed), task_input)
            async def listen():
                try:
                    await Conversation.listen(task_input, source)
                finally:
                    task_input.reset()
            self.task_input = task_input
            self.voice = asyncio.create_task(listen())
        self.loop.call_soon_threadsafe(begin)

    def set_standby(self, standby):
        """Explicit controls switch a live recognizer without a reconnect."""
        if self.loop is not None and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self._voice_mode, standby)

    def _reset_display(self):
        # Called only on a session boundary. Never replay a stranded action on display 0.
        if getattr(self, "secondary", False) or getattr(self, "route_blocked", False):
            try:
                if str(self.host.selectDisplay(False, self.token)) != "primary":
                    raise ValueError("unbound primary")
            except Exception:
                self.route_blocked = True
                return
            self.secondary = self.route_blocked = False
            self.video.invalidate()
            self.video.pending = ""
            self.device.audit = None
            self.device.touch.window = ""

    def _voice_mode(self, standby):
        if self.closed or not self.host.voiceActive():
            return
        self.greeting_pending = False
        self.interrupt_speech()
        if getattr(self, "task_input", None):
            self.task_input.reset()
        if standby:
            self.dialog.cancel()
            self.dialog.clear()
            self.gate.enabled = True
            self.gate.rearm()
            self.last_request = ""
            self.last_feedback_at = 0
            self._suspend_capture(True)
            if self.session is not None:
                self.session.pause()
            self._reset_display()
        else:
            self.gate.awake = True
            self.gate.clear_sentence()
        self.emit("wake", standby=standby)

    def speech_busy(self):
        task = getattr(self, "speech_task", None)
        return task is not None and not task.done()

    def task_voice(self, source, task_input=None):
        engine = self

        class InputStream:
            async def listen(self, *args, **kwargs):
                async for kind, text, elapsed in source.listen(*args, **kwargs):
                    if kind not in ("partial", "final"):
                        if kind == "ready" and engine.gate.prefix:
                            # An interrupted ASR stream has no final. The new
                            # stream starts with a fresh sentence, still awake.
                            engine.gate.clear_sentence()
                            if task_input:
                                task_input.reset()
                            engine.emit("wake_revision", standby=False, reason="reconnected")
                        yield kind, text, elapsed
                        continue
                    final = kind == "final"
                    gate = engine.gate
                    # Keep ASR open through playback. Don't feed our own TTS
                    # back as an instruction, including the tail after drain.
                    recent = time.monotonic() - getattr(engine, "speech_ended_at", -10) < .85
                    if engine.speech_busy() or recent:
                        spoken = getattr(engine, "spoken_text", "")
                        if playback_echo(text, spoken) or (
                            not final and spoken and text.strip() in spoken
                        ):
                            if task_input:
                                task_input.cancel_pending()
                            continue
                    value, woke = gate.accept(text, final)
                    if woke:
                        engine.emit("wake", standby=False, reason="address_final" if final else "address_partial")
                    if not value:
                        # Only retract a tentative command from this sentence.
                        # The user's next sentence is still addressed to us.
                        stopped = bool(final and task_input and task_input.started)
                        if final and task_input:
                            task_input.reset()
                        if stopped:
                            engine.voice_result = False
                            engine.session.pause()
                            engine._suspend_capture(True)
                            engine.emit("voice_paused", text="仍在听，请再说一次任务")
                        if gate.revised or stopped:
                            engine.emit("wake_revision", standby=False, stopped=stopped)
                        continue
                    cmd = control(value)
                    if cmd:
                        # Never let a partial such as "退出" consume "退出这个页面".
                        if task_input:
                            task_input.cancel_pending()
                        if final:
                            if task_input:
                                task_input.reset()
                            engine.voice_result = False
                            engine.interrupt_speech()
                            engine.session.pause()
                            engine._suspend_capture(True)
                            if cmd == "pause":
                                engine.emit("voice_paused", text="操作已暂停，可以接着说")
                            elif gate.enabled and cmd != "off":
                                gate.rearm()
                                engine.emit("input_complete", standby=True, stopped=True, reason="spoken_end")
                            else:
                                engine.host.endVoiceSession()
                                return
                        continue
                    yield kind, value, elapsed
        return InputStream()

    def call_voice(self, source):
        engine = self
        class CallVoice:
            async def listen(self, *args, **kwargs):
                async for kind, text, elapsed in source.listen(*args, **kwargs):
                    if kind not in ("partial", "final"):
                        if kind in ("start", "ready") and hasattr(engine, "dialog"):
                            engine.dialog.new_sentence()
                        yield kind, text, elapsed
                        continue
                    final = kind == "final"
                    if not engine.gate.awake and not final:
                        continue
                    value, woke = engine.gate.accept(text, final)
                    if woke:
                        engine.emit("wake", standby=False)
                        engine.speak(random.choice(ACKNOWLEDGEMENTS))
                    if not value:
                        continue
                    command = control(value)
                    if command:
                        if not final:
                            continue
                        engine.dialog.cancel()
                        if command == "pause":
                            engine.interrupt_speech()
                            engine.session.pause()
                            engine.dialog.state = "操作已暂停"
                            engine.emit("voice_paused", text="已暂停操作，仍在听")
                        elif command == "end" and engine.gate.enabled:
                            engine._voice_mode(True)
                        else:
                            engine.interrupt_speech()
                            engine.gate.rearm()
                            engine._suspend_capture(True)
                            engine.session.pause()
                            engine.host.endVoiceSession()
                            return
                        continue
                    recent = time.monotonic() - getattr(engine, "speech_ended_at", 0) < .85
                    if engine.speech_busy() or recent:
                        if not final or playback_echo(value, getattr(engine, "spoken_text", "")):
                            continue
                    yield kind, value, elapsed
        return CallVoice()

    def interrupt_speech(self):
        self.speech_epoch += 1
        try:
            self.host.speechStop()
        except AttributeError:
            pass
        task = self.speech_task
        if task is not None and not task.done() and self.loop is not None and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(task.cancel)
            self.emit("speaking", on=False)
            self.emit("output_level", level=0)

    def speak(self, text):
        if not text or self.closed or self.loop is None or self.loop.is_closed():
            return
        epoch = self.speech_epoch
        def enqueue():
            if self.closed or epoch != self.speech_epoch:
                return
            if not hasattr(self, "speech_queue"):
                self.speech_queue = collections.deque()
            if self.speech_busy() and getattr(self, "worker_epoch", None) == epoch:
                if text != self.spoken_text and (epoch, text) not in self.speech_queue:
                    self.speech_queue.append((epoch, text))
                return
            self.speech_queue.clear()
            self.speech_queue.append((epoch, text))
            self.worker_epoch = epoch
            self.speech_task = asyncio.create_task(self._drain_speech(epoch))
        self.loop.call_soon_threadsafe(enqueue)

    async def _drain_speech(self, epoch):
        while not self.closed and epoch == self.speech_epoch and self.speech_queue:
            _, text = self.speech_queue.popleft()
            self.spoken_text = text
            try:
                output_epoch = self.host.speechReserve(self.token)
                await self._speak(text, epoch, output_epoch)
            except Exception:
                self.emit("speech_status", text="播报没连上，结果在屏幕上。")

    async def _speak(self, text, epoch, output_epoch):
        if not self.host.speechAllowed():
            self.emit("speech_status", text="当前保持静默，结果已显示在屏幕上")
            return
        try:
            options = json.loads(self.host.voiceOptions())
            key = str(self.host.speechKey())
        except Exception:
            self.emit("speech_status", text="语音配置暂时不可用，请查看屏幕结果")
            return
        if not key:
            self.emit("speech_status", text="请在语音设置中配置播报服务")
            return
        provider = options.get("provider", "doubao")
        if provider not in ("doubao", "bailian"):
            self.emit("speech_status", text="请先选择语音播报服务")
            return
        source = doubao_pcm(text, key, options.get("speaker", "zh_female_vv_uranus_bigtts"), options.get("model", "seed-tts-2.0")) if provider == "doubao" else bailian_pcm(text, key, options.get("speaker", "longanhuan_v3"))
        meter, pending = PCMEnvelope(RATE), b""
        begun = False
        try:
            if epoch != self.speech_epoch or not await asyncio.to_thread(self.host.speechBegin, output_epoch, RATE, self.token):
                return
            begun = True
            self.emit("speaking", on=True)
            async for chunk in source:
                if epoch != self.speech_epoch or self.closed or not self.host.speechAllowed():
                    return
                data = pending + chunk
                data, pending = data[:len(data)//2*2], data[len(data)//2*2:]
                if not data:
                    continue
                if not await asyncio.to_thread(self.host.speechChunk, output_epoch, base64.b64encode(data).decode(), self.token):
                    return
                levels = meter.push(np.frombuffer(data, dtype="<i2").astype(np.float32)/32768)
                if levels:
                    self.emit("output_level", level=levels[-1])
            if pending:
                raise RuntimeError("语音数据不完整")
        except asyncio.CancelledError:
            raise
        except Exception:
            self.emit("speech_status", text="语音播报暂时不可用，结果仍可在屏幕查看")
        finally:
            # A normal EOF or connection error still leaves PCM in AudioTrack.
            # Drain it before releasing. Revoked generations never drain or stop a new track.
            if begun and epoch == self.speech_epoch and not self.closed:
                await asyncio.to_thread(self.host.speechFinish, output_epoch)
            await source.aclose()
            if epoch == self.speech_epoch:
                self.speech_ended_at = time.monotonic()
                self.host.speechStop()
                self.emit("speaking", on=False)
                self.emit("output_level", level=0)

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
        self.interrupt_speech()
        if self.loop is not None:
            def stop():
                self.device.touch.interrupt()
                if self.session is not None:
                    self.session.pause()
                if hasattr(self, "stop_event"):
                    self.stop_event.set()
            self.loop.call_soon_threadsafe(stop)

"""Call UI adapters: explicit wake gate and requested speech providers, not a phone planner."""
import asyncio
import base64
import json
import re
import time
import uuid
import unicodedata
from urllib.parse import quote

import httpx
from websockets.asyncio.client import connect

OPENING_GREETINGS = ("嗨，想让我做点啥？", "我在呢，说吧。", "来啦，今天忙什么？")
ACKNOWLEDGEMENTS = ("我在呢。", "哎，来啦。", "嗯，你说。")
RATE = 24000
DOUBAO_URL = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"
DOUBAO3_URL = "https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{speaker}/streaming"
BAILIAN_URL = "wss://dashscope.aliyuncs.com/api-ws/v1/inference"
# Match a whole control utterance. "停止秒表" and "退出这个应用" are tasks.
END = re.compile(
    r"(?:(?:好啦|好吧|好了|好嘞|好的|行了|行啦|好|嗯|哦|那就这样|那就|那|谢谢你?|可以了|不用了|行|先)[，,。！! ]*)*"
    r"(?:(?:你好)?(?:豆包|豆姐|多宝))?(?:请|帮我|给我)?(?:先|直接)?"
    r"(?:(?:结束|关闭|退出|挂断|停止|关掉|挂掉|中断)(?:一下|掉)?(?:这次|此次|本次|当前的?|这个|本轮)?(?:实时)?(?:语音)?(?:对话|通话|会话|聊天|电话|模式)?"
    r"|拜拜|拜了|再见|先这样|退回待命|回到待命|别听了|停下|停)"
    r"(?:一下|了|吧|啦|哦|啊|哈|呀|谢谢|豆姐|拜拜|再见|停止)*"
)


def is_end(text):
    return bool(END.fullmatch(re.sub(r"[\s，,。.!！?？、~～：:；;…]+", "", text)))


# Whole utterances only. "停止秒表" and "暂停音乐" still require understanding.
PAUSE_TASK = re.compile(
    r"(?:(?:你好)?豆姐)?(?:请|帮我|给我)?(?:先)?(?:暂停|停止操作|停止执行|暂停操作|停止任务|取消任务|停一下|等一下|先等等|别动|别操作|打住|取消|算了)(?:一下|吧|了|啦)*"
)


def control(text):
    value = re.sub(r"[\s，,。.!！?？、~～：:；;…]+", "", text)
    if re.fullmatch(r"(?:豆姐)?(?:请|帮我)?(?:关闭|退出|关掉)(?:后台|语音)?待命(?:吧|了)?", value):
        return "off"
    if PAUSE_TASK.fullmatch(value):
        return "pause"
    if is_end(value):
        return "end"
    return None


def _spoken_clock_result(plain, request):
    """Drop redundant dial numbers only when the response states the status explicitly."""
    if not re.search(r"计时器|秒表", request):
        return ""
    if re.search(r"可能|好像|不确定|无法|失败|未能|未成功|不在|并未|不曾|没有切|错|并非|不是|不能|但|不过|不支持|未完成|没能|风险|需要|未确认|不清楚", plain):
        return ""
    if re.search(r"闹钟|提醒|日期|星期|航班|时区|几秒|几分|多长|多久|读数|显示什么|数值", request):
        return ""
    # A zero dial alone is not evidence that a timer was left untouched.
    if "计时器" in request and re.search(r"(?:切换?到|停在|进入|打开|回到)(?:了)?(?:秒表(?:页(?:面)?)?[和、与])?计时器", plain):
        if re.search(r"(?:计时(?:器)?(?:还)?(?:没有|没|未|尚未)(?:启动|开始)|(?:没有|没|未|尚未)(?:启动|开始)(?:计时|倒计时))", plain):
            remainder = re.sub(r"(?:0{1,2}h *0{1,2}m *0{1,2}s|00:00(?::00)?(?:[.]00)?)", "", plain)
            if not re.search(r"\d|重置|暂停|停止|已启动|已开始|正在|运行中|还在|未切|没切|未打开|未设置|没打开|未操作|没操作|没有打开|误触|未进入|别的|不在|离开", remainder):
                return "计时器打开啦，还没开始。"
    if "秒表" in request and re.search(r"几[点时]", request):
        stopped = re.search(r"秒表(?:现在|当前|还)?(?:没有在走|没在走|未运行|没有运行|没在运行|未启动|未开始|没开始|是停止的|没有计时|没有在运行)", plain)
        times = re.findall(r"(?:时钟显示|时间是|当前时间|现在时间|现在是|屏幕显示|当前显示|现在)[为是：: ]*((?:凌晨|早上|上午|中午|下午|晚上)? *[0-2]?\d[:：][0-5]\d(?: *[AaPp][Mm])?)", plain)
        if stopped and len(times) == 1 and not re.search(r"重置|暂停|启动了|在运行中|已开始|正在", plain):
            return "秒表没在走，现在是" + times[0].strip() + "。"
    return ""


def concise_reply(text, question=False, request=""):
    """Keep the full answer on screen. Read only complete, verified phrases."""
    plain = speech_text(text)
    if not plain:
        return ""
    sentences = [v.strip() for v in re.findall(r"[^。！？!?\n]+[。！？!?]?", plain) if v.strip()]
    if question:
        ask = next((v for v in reversed(sentences) if v.endswith(("？", "?")) and len(v) <= 70), None)
        return ask or (plain if len(plain)<=38 else "有个细节需要你确认，看一下屏幕吧。")
    if not sentences:
        return ""
    compact = _spoken_clock_result(plain, request)
    if compact:
        return compact
    # Only condense a simple request for the current time when the answer
    # explicitly identifies the current time. Never infer it from a timetable.
    if re.search(r"(?:现在|当前|此刻)(?:是)?几[点时]",request) and not re.search(r"航班|车次|出发|到达|闹钟|提醒|日期|星期|天气|时区|伦敦|纽约|有没有|是否|能不能|多少|在走|运行|停了|状态",request):
        found=re.findall(r"(?:当前时间|现在时间|现在是|屏幕显示|当前显示|现在)[为是：: ]*((?:凌晨|早上|上午|中午|下午|晚上)? *[0-2]?\d[:：][0-5]\d(?: *[AaPp][Mm])?)",plain)
        if len(found)==1 and not re.search(r"可能|不确定|无法|错误|好像|没能|未能|不能|并非|不是",plain):
            return "现在是"+found[0].strip()+"。"
    first = sentences[0]
    # Suppress UI narration, not conditions, dates, prices or negations.
    first = re.sub(r"（(?:按钮为|按钮是|图标为|图标是|页面上的按钮)[^（）]{1,24}）", "", first)
    first = re.sub(r"(凌晨|早上|上午|中午|下午|晚上)(\d{1,2}:\d{2})（\2\s*(?:AM|PM)）", r"\1\2", first, flags=re.I)
    first = re.sub(r"^已打开[^，。]{1,12}并切到([^，。]{1,10})页，", r"\1打开啦，",first)
    first = re.sub(r"^(?:已经|已)(?:切换到|切到|回到|返回|进入|打开)(?:了)?[^，。]{1,18}[页屏]面?，(?:屏幕|当前|现在)?显示(?:为|的是)?\s*", "现在是", first)
    first = first.replace("尚未开始","还没开始").replace("当前显示 ","现在是 ")
    if len(sentences)>1:
        other="".join(sentences[1:])
        if re.match(r"^(?:之前已|此前已|上一步已|未打开其他|没有进行其他)",other) and not re.search(r"但|不过|无法|失败|未能|风险|另收|还需",other):
            return first if len(first)<=52 else "结果放在屏幕上了，你看一下。"
        if re.fullmatch(r"(?:屏幕|界面|页面)(?:显示|上)[^。！？]{0,30}(?:图标|按钮)。?",other) and not re.search(r"但|不|未|无法|失败|需",other):
            return first
        if len(plain)<=38:
            return first+other
        # A reassuring first sentence alone would be misleading if details contain a caveat.
        if re.search(r"(但|不过|无法|失败|不支持|未能|未完成|需确认|仅限|风险|另收)",other):
            return "有个情况要注意，详情我放在屏幕上了。"
        if len(first)<=40:
            return first.rstrip("。")+"。详情在屏幕上。"
    if len(first)>52:
        return "内容有点多，细节我放在屏幕上了。"
    return first


def speech_text(text):
    """Present the verified answer as speech, never ask another model to invent it."""
    text = re.sub(r"```[\s\S]*?```", "代码内容请查看屏幕。", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?m)^#{1,6}\s*", "", text)
    text = text.replace("**", "").replace("`", "").strip()
    return text[:1800] + ("。其余内容请查看屏幕。" if len(text) > 1800 else "")


def playback_echo(text, spoken):
    clean = lambda value: re.sub(r"[\W_]", "", value).lower()
    value, reference = clean(text), clean(spoken)
    if not value or not reference:
        return False
    if value in ("停止", "停", "别说了", "暂停", "打住"):
        return False
    # Keep short choices ("二等座") even when they occur in a long result.
    return (value == reference or (len(value) >= 6 and value in reference)
            or value in {clean(line) for line in (*OPENING_GREETINGS, *ACKNOWLEDGEMENTS)}
            and value in reference)


def _spoken_units(text):
    # Keep offsets so punctuation, casing and numbers in the *task* survive.
    chars, ends = [], []
    for i, ch in enumerate(text):
        for c in unicodedata.normalize("NFKD", ch.casefold()):
            if c.isalnum():
                chars.append(c)
                ends.append(i + 1)
    return "".join(chars), ends


class WakeGate:
    """A complete address latches the listener, including across ASR revisions."""
    # Match four syllables in order. Never match 豆姐 alone or arbitrary edit distance.
    SOUNDS = (
        ("你妳您妮尼泥拟倪霓呢逆腻", "ni", "nin"),
        ("好号號浩豪耗郝昊皓毫壕嚎", "hao"),
        ("豆逗都斗鬥抖兜窦竇痘陡钭蚪蔸杜度读渡堵嘟", "dou", "du"),
        ("姐洁潔杰傑节節街接解结結捷截婕届介界借劫揭阶戒皆竭桀诫羯睫桔价颉誡藉诘喈", "jie"),
    )
    JOIN_SECONDS = 2.5
    BREAKS = re.compile(r"[。.!！?？；;…\n]")
    FILLER = re.compile(r"^[嗯呃啊哎诶嗨嘿喂哦唉欸哈]{0,3}")

    def __init__(self, enabled=False, clock=time.monotonic, custom_phrase=""):
        self.enabled = enabled
        self.awake = not enabled
        self.clock = clock
        self.last = clock()
        self.revised = False
        self.clear_sentence()
        custom, _ = _spoken_units(custom_phrase or "")
        self.default = custom in ("", "你好豆姐", "你好豆包")
        if self.default:
            groups = ["(?:[" + chars + "]|" + "|".join(latin) + ")" for chars, *latin in self.SOUNDS]
            self.address = re.compile("".join(groups) + "姐?")
            self.incomplete = re.compile("(?:"+"|".join("".join(groups[:n]) for n in (1,2,3))+")$")
        else:
            self.address = re.compile(re.escape(custom))
            self.incomplete = None
        self.custom = custom

    def clear_sentence(self):
        self.prefix = None
        self.lead = ""
        self.lead_at = 0.

    def _partial(self, units):
        if not units:
            return False
        if self.default:
            return bool(self.incomplete.fullmatch(units)) or "nihaodoujie".startswith(units)
        return self.custom.startswith(units)

    def accept(self, text, final):
        value = text.strip()
        self.revised = False
        now = self.clock()
        searching = not self.awake or bool(self.prefix)
        if not self.prefix and now - self.lead_at > self.JOIN_SECONDS:
            self.lead = ""
        # Match from the address boundary, never inside e.g. “给他回复你好豆姐”.
        # Split only for searching; punctuation inside the address is ignored.
        starts = [0]
        if searching:
            starts.extend(m.end() for m in list(self.BREAKS.finditer(value))[-12:])
        pending = ""
        for start in starts:
            segment = value[start:]
            units, offsets = _spoken_units(segment)
            skip = self.FILLER.match(units).end() if self.default else 0
            body = units[skip:]
            if not body:
                continue
            leads = ("", self.lead) if start == 0 and self.lead else ("",)
            for lead in leads:
                joined = lead + body
                match = self.address.match(joined)
                if not match:
                    if self._partial(joined) and len(joined) > len(pending):
                        pending = joined
                    continue
                consumed = match.end() - len(lead)
                if consumed <= 0:
                    continue
                tail = segment[offsets[skip+consumed-1]:]
                # Preserve signs, hashtags and quoted content in real commands.
                tail = re.sub(r"^(?:(?![+\-￥$]\d|[#@]\w)[\W_])+", "", tail)
                tail = re.sub(r"^[啊呀哎诶哦嗯啦哈嗨](?=[\W_]|$)[\s，,。.!！?？…~～]*", "", tail)
                if not any(c.isalnum() for c in tail):
                    tail = ""
                woke = not self.awake
                self.awake = True
                self.last = now
                if final:
                    self.clear_sentence()
                else:
                    self.prefix = match.group()
                    self.lead = lead
                return (tail if final or len(tail) >= 2 else "") or None, woke
        if searching:
            if final:
                self.revised = bool(self.prefix)
                self.clear_sentence()
                if not self.awake:
                    self.lead, self.lead_at = pending, now
            return None, False
        if not final and pending:
            return None, False
        self.last = now
        return value or None, False

    def rearm(self):
        self.awake = False
        self.clear_sentence()
        self.revised = False
        self.last = self.clock()

    def standby_if_idle(self, idle, speaking):
        if self.enabled and self.awake and idle and not speaking and self.clock() - self.last > 45:
            self.rearm()
            return True
        return False


async def doubao_pcm(text, key, speaker="zh_female_vv_uranus_bigtts", model="seed-tts-2.0"):
    if not key:
        raise RuntimeError("豆包语音尚未配置 API Key")
    v3 = model == "doubao-seed-tts-3.0"
    if model not in ("seed-tts-2.0", "doubao-seed-tts-3.0") or not speaker:
        raise RuntimeError("请核对豆包语音模型与音色 ID")
    if v3:
        url = DOUBAO3_URL.format(speaker=quote(speaker, safe=""))
        headers = {"X-Api-Key": key, "X-Request-Id": str(uuid.uuid4())}
        body = {"text": speech_text(text), "model_id": model, "language_code": "zh",
                "output_format": {"format": "pcm", "sample_rate": RATE},
                "voice_settings": {"similarity_boost": True, "fidelity_boost": False},
                "enable_inline_tag": False}
    else:
        url = DOUBAO_URL
        headers = {"X-Api-Key": key, "X-Api-Resource-Id": "seed-tts-2.0", "X-Api-Request-Id": str(uuid.uuid4())}
        body = {"req_params": {"text": speech_text(text), "speaker": speaker,
                               "audio_params": {"format": "pcm", "sample_rate": RATE}}}
    received = 0
    completed = False
    async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=8), follow_redirects=False) as client:
        async with client.stream("POST", url, headers=headers, json=body) as response:
            if response.status_code != 200:
                raise RuntimeError(f"豆包语音连接未成功（HTTP {response.status_code}）")
            async for line in response.aiter_lines():
                line = line.strip()
                if not line or line.startswith(":") or line.startswith("event:"):
                    continue
                if line.startswith("data:"):
                    line = line[5:].strip()
                if line == "[DONE]":
                    break
                packet = json.loads(line)
                if v3:
                    event = packet.get("event")
                    if event == "error":
                        raise RuntimeError("豆包 3.0 未接受请求，请核对音色及服务权限")
                    if event == "final":
                        completed = packet.get("reason") == "TTS_STREAM_FINAL_REASON_CLOSED"
                        if not completed:
                            raise RuntimeError("豆包 3.0 语音生成未完整结束")
                        break
                    encoded = packet.get("audio") if event == "audio" else None
                else:
                    encoded = packet.get("data")
                if packet.get("code", 0) not in (0, 20000000):
                    raise RuntimeError("豆包语音服务未接受请求，请核对密钥与音色权限")
                if encoded:
                    chunk = base64.b64decode(encoded, validate=True)
                    received += len(chunk)
                    if len(chunk) > 1024 * 1024 or received > 24 * 1024 * 1024:
                        raise RuntimeError("语音回复超出本次播放范围")
                    for offset in range(0, len(chunk), 4096):
                        yield chunk[offset:offset + 4096]
    if received == 0:
        raise RuntimeError("豆包语音未返回音频")
    if v3 and not completed:
        raise RuntimeError("豆包 3.0 语音连接提前结束")


async def bailian_pcm(text, key, speaker="longanhuan_v3"):
    if not key:
        raise RuntimeError("百炼语音尚未配置 API Key")
    ident = uuid.uuid4().hex
    def message(action, **payload):
        return json.dumps({"header": {"action": action, "task_id": ident, "streaming": "duplex"}, "payload": payload})
    async with connect(BAILIAN_URL, additional_headers={"Authorization": "Bearer " + key}, open_timeout=8, close_timeout=1, compression=None) as socket:
        await socket.send(message("run-task", task_group="audio", task="tts", function="SpeechSynthesizer", model="cosyvoice-v3-flash",
                                  parameters={"text_type": "PlainText", "voice": speaker, "format": "pcm", "sample_rate": RATE, "volume": 50, "rate": 1, "pitch": 1}, input={}))
        first = json.loads(await asyncio.wait_for(socket.recv(), 10))
        if first.get("header", {}).get("event") != "task-started" or first.get("header", {}).get("task_id") != ident:
            raise RuntimeError("百炼语音未能开始，请核对音色权限")
        await socket.send(message("continue-task", input={"text": speech_text(text)}))
        await socket.send(message("finish-task", input={}))
        received = 0
        while True:
            packet = await asyncio.wait_for(socket.recv(), 20)
            if isinstance(packet, bytes):
                received += len(packet)
                if received > 24 * 1024 * 1024:
                    raise RuntimeError("语音回复超出本次播放范围")
                for offset in range(0, len(packet), 4096):
                    yield packet[offset:offset + 4096]
            else:
                header = json.loads(packet).get("header", {})
                if header.get("task_id") != ident or header.get("event") == "task-failed":
                    raise RuntimeError("百炼语音未接受请求，请核对服务配置")
                if header.get("event") == "task-finished":
                    if not received:
                        raise RuntimeError("百炼语音未返回音频")
                    return

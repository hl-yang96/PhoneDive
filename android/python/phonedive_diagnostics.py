"""On-device diagnostics. Speech probes use a file sink, never audio output."""
import base64
import io
import json
from PIL import Image, ImageDraw
import numpy as np
from phonedive.target_match import match_target


def speech_probe(key, speaker, model, destination, text):
    """Exercise the shipped provider and report timing without opening a speaker."""
    import asyncio
    import time
    import wave
    from pathlib import Path
    from phonedive_voice import doubao_pcm, RATE
    report = {"model": model, "speaker": speaker, "pcm_bytes": 0, "sink": "file / no playback"}
    async def run():
        started = time.monotonic()
        with wave.open(str(destination), "wb") as output:
            output.setnchannels(1); output.setsampwidth(2); output.setframerate(RATE)
            async for chunk in doubao_pcm(text, key, speaker, model):
                if not report["pcm_bytes"]:
                    report["first_pcm_ms"] = round((time.monotonic() - started) * 1000, 1)
                report["pcm_bytes"] += len(chunk)
                output.writeframesraw(chunk)
        report["total_ms"] = round((time.monotonic() - started) * 1000, 1)
        report["audio_seconds"] = report["pcm_bytes"] / (RATE * 2)
    asyncio.run(run())
    Path(str(destination)).with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return json.dumps(report, ensure_ascii=False)


def benchmark(host, destination):
    data=json.loads(host.capture())
    image=Image.open(io.BytesIO(base64.b64decode(data["image"]))).convert("RGB")
    cases=[]
    # Actual captured app pixels, unchanged / remote toast / translated target.
    remote=image.copy()
    ImageDraw.Draw(remote).rectangle((0,image.height-100,image.width,image.height),fill="blue")
    shifted=Image.new("RGB",image.size,"white");shifted.paste(image,(9,17))
    for name,after in (("same",image),("remote",remote),("translation",shifted)):
        for y in (.22,.37,.52,.67):
            for x in (.18,.36,.54,.72):
                point=(int(x*image.width),int(y*image.height))
                result=match_target(image,after,point)
                cases.append(dict(case=name,**result.dict()))
    values=np.asarray([c["elapsed_ms"] for c in cases])
    report=dict(source="actual Android process / captured fixture + synthetic changes",count=len(cases),
                median_ms=float(np.median(values)),p95_ms=float(np.percentile(values,95)),max_ms=float(values.max()),
                cases=cases)
    with open(str(destination),"w",encoding="utf8") as f:json.dump(report,f,ensure_ascii=False,indent=2)
    return json.dumps({k:v for k,v in report.items() if k!="cases"})


def frame_rate_probe(host, destination, duration=8):
    """Use the actual shipped NativeVideo decoder, not an ADB screenshot loop."""
    import asyncio
    import time
    from phonedive_android import NativeVideo
    samples=[]
    async def run():
        video=NativeVideo(host,0)
        def received(frame,data):
            now=time.monotonic()
            metrics=frame[2].info.get("capture_metrics",{})
            samples.append(dict(t=now,seq=frame[0],capture_id=data.get("capture_id"),source=data.get("source"),
                capture_ms=data.get("capture_ms"),encode_ms=data.get("encode_ms"),decode_ms=metrics.get("decode_ms"),
                request_ms=metrics.get("request_ms"),metadata_ms=metrics.get("metadata_ms"),transport=metrics.get("transport"),
                capture_interval_ms=data.get("capture_interval_ms"),
                frame_age_ms=(now-frame[1])*1000,size=frame[2].size))
        video.on_frame=received
        job=asyncio.create_task(video.poll())
        try:await asyncio.sleep(float(duration))
        finally:
            job.cancel();await asyncio.gather(job,return_exceptions=True)
        if video.frame:
            from pathlib import Path
            video.frame[2].save(str(Path(str(destination)).with_suffix(".png")))
    asyncio.run(run())
    if len(samples)<3:raise RuntimeError("insufficient fresh frames")
    # Exclude initialization; use first-to-last fresh frame rather than loop count.
    measured=[s for s in samples if s["t"]>=samples[0]["t"]+.5]
    if len(measured)<2:raise RuntimeError("insufficient measured frames")
    interval=measured[-1]["t"]-measured[0]["t"]
    producer_fps=None
    if measured[0]["source"]=="media_projection":
        producer_fps=(int(measured[-1]["capture_id"].split(":")[-1])-int(measured[0]["capture_id"].split(":")[-1]))/interval
    def stats(key):
        values=[s[key] for s in measured if s.get(key) is not None]
        return dict(median=float(np.median(values)),p95=float(np.percentile(values,95)),maximum=float(max(values))) if values else None
    report=dict(source=measured[0]["source"],fresh_frames=len(measured),period_s=interval,
        decoded_fps=(len(measured)-1)/interval,capture_ms=stats("capture_ms"),encode_ms=stats("encode_ms"),
        decode_ms=stats("decode_ms"),frame_age_ms=stats("frame_age_ms"),size=measured[0]["size"],
        request_ms=stats("request_ms"),metadata_ms=stats("metadata_ms"),transport=measured[0].get("transport"),
        producer_fps=producer_fps,
        capture_interval_ms=measured[0].get("capture_interval_ms"),
        definition="Actual on-device NativeVideo RGB delivery. Frame age uses system capture callback timestamp; excludes compositor latency before callback and model inference.",samples=samples)
    with open(str(destination),"w",encoding="utf8") as f:json.dump(report,f,ensure_ascii=False,indent=2)
    return json.dumps({k:v for k,v in report.items() if k!="samples"})


def model_probe(key, fast, provider="terra"):
    """User-triggered synthetic voice turn. No microphone, screenshot or dispatch."""
    import asyncio
    import time
    from phonedive.gpt_live import LiveController, VISION
    from phonedive.bailian import native_flash, DEEPSEEK, NATIVE_QWEN
    from phonedive_dialog import failure_reason, NOTICES

    async def test():
        result = {}
        def usage(kind, **fields):
            if kind in ("openai_usage", "flash_usage"):
                result.update(fields)
        model = {"deepseek": DEEPSEEK, **NATIVE_QWEN, "terra": None}[provider]
        client = (native_flash(model, key, usage) if model
                  else LiveController(key, usage, engine="terra", fast=bool(fast)))
        try:
            started = time.monotonic()
            prompt = [{"role":"system","content":"只返回 OK"},
                      {"role":"user","content":[{"type":"text","text":"连接测试"}]}]
            raw = await asyncio.wait_for(client.complete_messages(prompt, -1, max_tokens=128), 6)
            ms = round(1000 * (time.monotonic() - started))
            if not raw.strip():
                return "模型返回空内容。"
            if model:
                return f"{model} · 连接成功 · {ms} ms"
            if not (result.get("model") or "").startswith(VISION):
                return "未能确认返回的模型"
            tier = {"fast": "fast 快速", "default": "default 标准"}.get(result.get("tier"), "未确认档位")
            return f"Terra · {tier} · 连接成功 · {ms} ms"
        except Exception as exc:
            return NOTICES[failure_reason(exc)]
        finally:
            await client.close()
    return asyncio.run(test())


def timing_summary(directory, now_ms):
    """Local aggregates only. Never render untrusted request content."""
    from collections import Counter, defaultdict
    from datetime import datetime
    from pathlib import Path
    import statistics
    import time

    def clock(elapsed):
        return datetime.fromtimestamp(time.time() - (now_ms - elapsed) / 1000).strftime("%H:%M:%S")

    model_names = {"qwen4-35b-a3b":"千问 4 35B", "qwen":"千问", "qwen3.8-flash":"千问", "deepseek":"DeepSeek",
                   "deepseek-flash":"DeepSeek", "terra":"Terra"}
    labels = {"actor":"快轨", "planner":"慢轨", "review":"复核", "memory":"记忆"}
    samples = defaultdict(list)
    failures = Counter()
    requests, lanes, slow = {}, {}, []
    start = last = None
    model = "未知"
    previous = None

    def add(name, duration, end, detail=""):
        if duration < 0:
            return
        samples[name].append(duration)
        if duration >= 2000:
            slow.append(f"{clock(end)}  {name}  {duration/1000:.1f} 秒 {detail}")

    for file in ("performance.previous.jsonl", "performance.jsonl"):
        path = Path(str(directory)) / file
        if not path.is_file():
            continue
        with path.open(encoding="utf8", errors="replace") as log:
            for line in log:
                try:
                    row = json.loads(line)
                    t, k = int(row["t_ms"]), row["kind"]
                except (ValueError, KeyError, TypeError):
                    continue
                if t > now_ms:
                    continue
                if last is not None and t < last - 1000:
                    requests.clear()
                    lanes.clear()
                    previous = None
                start = t if start is None else start
                last = t
                rid = row.get("request")
                if k in ("model_config","session_stop"):
                    requests.clear()
                    lanes.clear()
                    previous = None
                    if k == "model_config":
                        model = model_names.get(row.get("provider"),"未知")
                elif k == "send":
                    lanes[rid] = labels.get(row.get("lane"),"其他")
                    requests[rid] = t
                elif k == "flash_request":
                    requests[rid] = t
                elif k in ("flash_usage","openai_usage") and rid is not None:
                    model = model_names.get(row.get("model"), model)
                    sent = requests.pop(rid, None)
                    if sent is not None:
                        lane = "单次分流请求" if rid < 0 else lanes.pop(rid,"其他")
                        add(model+" "+lane, t-sent, t)
                elif k == "voice_route":
                    add(model+" 分流总计",row.get("elapsed_ms",0),t)
                    if row.get("failure"):
                        reason = {"format":"格式","network":"网络","timeout":"超时","balance":"余额"}.get(row["failure"],"其他")
                        failures[model+" "+reason] += 1
                    if "queue_ms" in row:
                        add("分流排队",row["queue_ms"],t)
                elif k == "tts_first":
                    add("播报首包",row["elapsed_ms"],t)
                elif k == "asr_final":
                    add("首段转写到定稿",row["elapsed_ms"],t)
                    add("末次转写到定稿",row["tail_ms"],t)
                elif k in ("answer","question","error"):
                    previous = None
                elif k == "dispatch":
                    if previous is not None:
                        add("连续动作间隔",t-previous,t)
                    previous = t
    if start is None:
        return "暂无本机耗时记录"
    lines = [f"本机记录约 {clock(start)} – {clock(last)}", "阶段 · 次数 · 中位 / 最长（毫秒）"]
    for name, values in samples.items():
        lines.append(f"{name} · {len(values)} · {statistics.median(values):.0f} / {max(values):.0f}")
    lines += [f"{k}异常 {v} 次" for k,v in failures.items()]
    if slow:
        lines += ["","最近较慢的阶段（结束时间）", *reversed(slow[-30:])]
    lines += ["","首段至定稿包含用户说话时间，末次转写也可能和定稿同时到达。各阶段可能重叠，请勿相加。动作间隔可包含等待用户的时间。只统计保留的记录，缺失的阶段不代表耗时为零。"]
    return "\n".join(lines)

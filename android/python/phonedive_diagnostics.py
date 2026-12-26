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

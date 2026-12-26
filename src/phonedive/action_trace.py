"""Local, exportable action evidence. Image encoding never runs on dispatch.

Explicitly enabled on Android debug builds or via PHONEDIVE_TRACE_DIR. No
credentials, HTTP headers or microphone recordings are accepted here.
"""
import base64
import json
import os
from pathlib import Path
import queue
import threading
import time
import uuid


class ActionTrace:
    def __init__(self, root, *, queue_size=12, retention_bytes=512*1024*1024):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/(time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8])
        self.path.mkdir()
        (self.path/"frames").mkdir()
        self.queue=queue.Queue(queue_size)
        self.dropped=0
        self.errors=0
        self.last_error=None
        self.count=0
        self.bytes=0
        self.limit=retention_bytes
        self.lock=threading.Lock()
        self.io_lock=threading.RLock()
        self.rows=[]
        self.frame_files={}
        self.closed=False
        # Retain whole sessions; never delete individual evidence frame pairs.
        sessions=sorted((p for p in self.root.iterdir() if p.is_dir() and p!=self.path),key=lambda p:p.name,reverse=True)
        total=0
        import shutil
        for p in sessions:
            total+=sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
            if total>retention_bytes:
                shutil.rmtree(p)
        (self.path/"README.txt").write_text("Local debug evidence. Contains screen content and model action text.\nCompare exact source/decision frames; model.jpg is the exact sent image.\nstatus.json reports completeness. No API keys or audio are recorded.\n",encoding="utf8")
        self.worker=threading.Thread(target=self._write,name="PhoneDive-evidence",daemon=True)
        self.worker.start()
        self.record("session",schema=1,clock="monotonic_seconds",policy="target_patch_v1")

    def _viewer(self):
        data=json.dumps(self.rows,ensure_ascii=False,default=str).replace("<","\\u003c")
        page='''<!doctype html><meta charset="utf-8"><title>PhoneDive 精确动作记录</title>
<style>body{font:15px system-ui;margin:24px;background:#edf2f5;color:#243544}select{padding:10px}section{background:white;border-radius:16px;padding:18px;margin:20px 0}pre{white-space:pre-wrap;word-break:break-all}img{max-width:31%;vertical-align:top;margin-right:1%;border:1px solid #bbc7d0}small{display:block}</style>
<h1>精确动作记录</h1><p>STATUS</p><p>source 为模型观察帧；decision 为动作校验帧；previous 为判断动画时使用的相邻帧。model.jpg 是实际送入模型的图像。</p>
<select id="filter"><option value="all">所有校验</option><option value="outputs">完整快轨输出</option><option value="review">最终核对现场帧</option><option value="same">原位放行</option><option value="relocated">重定位放行</option><option value="wait">等待新帧</option><option value="refresh">重新请求模型</option></select><main></main>
<script>const rows=DATA;function render(){let root=document.querySelector('main');root.replaceChildren();let filter=document.querySelector('select').value;for(let r of rows){if(filter==='outputs'||filter==='review'){if(r.kind!==(filter==='review'?'review_observation':'model_output'))continue;let s=document.createElement('section'),p=document.createElement('pre');p.textContent=filter==='review'?'#'+r.id+' · 最终核对现场画面 · 可用 '+r.available:'#'+r.id+' · 请求 '+r.request+'\\n'+r.raw;s.append(p);let input=filter==='review'?r:rows.find(x=>x.kind==='model_input'&&x.request===r.request);if(input?.model_image){let im=document.createElement('img');im.src=input.model_image;s.append(im)}root.append(s);continue;}if(r.kind!=='preflight')continue;let state=r.waiting?'wait':r.match.state;if(filter!=='all'&&filter!==state)continue;let s=document.createElement('section');let h=document.createElement('h3');h.textContent=`#${r.id} · 请求 ${r.request} · ${state} · ${r.match.reason}`;s.append(h);let raw=rows.find(x=>x.kind==='proposal'&&x.request===r.request);let pre=document.createElement('pre');pre.textContent=JSON.stringify({raw:raw?.raw,requested:r.requested,match:r.match,frame_age_ms:r.frame_age_ms,moving:r.moving,loading:r.loading},null,2);s.append(pre);for(let k of ['source','decision','previous']){if(!r[k])continue;let im=document.createElement('img');im.src=r[k].file;im.title=k+' '+JSON.stringify(r[k]);s.append(im)}root.append(s)}}document.querySelector('select').onchange=render;render();</script>'''
        target=self.path/"index.html"
        status=f"记录完整性：丢失 {self.dropped} 条，写入错误 {self.errors} 次。"
        if self.dropped or self.errors:status="记录不完整。"+status
        target.write_text(page.replace("DATA",data).replace("STATUS",status),encoding="utf8")

    def record(self, kind, *, frames=None, model_image=None, **fields):
        if self.closed:
            return
        with self.lock:
            self.count+=1
            ident=self.count
        row=dict(id=ident,t=time.monotonic(),kind=kind,**fields)
        images={}
        new_files={}
        for name,frame in (frames or {}).items():
            if frame is None:
                continue
            image=getattr(frame,"image",frame)
            key=(getattr(frame,"seq",None),getattr(frame,"stamp",None),getattr(frame,"window",None),id(image))
            cached=self.frame_files.get(key)
            filename=cached or f"frames/{ident:06d}-{name}.png"
            row[name]=dict(file=filename,seq=getattr(frame,"seq",None),stamp=getattr(frame,"stamp",None),window=getattr(frame,"window",None),size=image.size)
            row[name]["capture"]=image.info.get("capture_metrics",{})
            # Snapshot before the worker encodes: later redaction must not alter evidence.
            if not cached:
                images[name]=image.copy()
                new_files[key]=filename
        if model_image:
            row["model_image"]=f"frames/{ident:06d}-model.jpg"
        try:
            self.queue.put_nowait((row,images,model_image))
            self.frame_files.update(new_files)
        except queue.Full:
            self.dropped+=1
        return ident

    def _status(self):
        pending=max(0,self.queue.unfinished_tasks-1)
        data=dict(complete=self.dropped==0 and self.errors==0 and pending==0,dropped=self.dropped,errors=self.errors,last_error=self.last_error,queued=pending,events=self.count,bytes=self.bytes,closed=self.closed)
        temp=self.path/"status.tmp"
        temp.write_text(json.dumps(data),encoding="utf8")
        temp.replace(self.path/"status.json")

    def _write(self):
        with (self.path/"events.jsonl").open("a",encoding="utf8") as log:
            while True:
                item=self.queue.get()
                self.io_lock.acquire()
                try:
                    if item is None:
                        self._viewer()
                        break
                    row,images,model=item
                    if self.bytes>=self.limit:
                        self.dropped+=1
                        continue
                    for name,image in images.items():
                        file=self.path/row[name]["file"]
                        image.save(file,format="PNG",compress_level=1)
                        self.bytes+=file.stat().st_size
                    if model:
                        uri=model.get("image_url",{}).get("url","")
                        if uri.startswith("data:image/"):
                            data=base64.b64decode(uri.partition(",")[2])
                            (self.path/row["model_image"]).write_bytes(data)
                            self.bytes+=len(data)
                    log.write(json.dumps(row,ensure_ascii=False,default=str)+"\n")
                    log.flush()
                    self.rows.append(row)
                except Exception as exc:
                    self.errors+=1
                    self.last_error=type(exc).__name__
                finally:
                    try:self._status()
                    except OSError:self.errors+=1
                    self.io_lock.release()
                    self.queue.task_done()

    def flush(self):
        self.queue.join()

    def export(self, destination):
        """Consistent snapshot: complete queued pairs before writing the zip."""
        import zipfile
        self.flush()
        with self.io_lock, zipfile.ZipFile(destination,"w",compression=zipfile.ZIP_STORED) as archive:
            self._viewer()
            for path in sorted(self.root.rglob("*")):
                if path.is_file() and path.suffix not in (".tmp", ".zip"):
                    archive.write(path,path.relative_to(self.root))

    def close(self):
        if not self.closed:
            self.closed=True
            self.queue.put(None)
            self.worker.join(5)


def from_environment():
    path=os.environ.get("PHONEDIVE_TRACE_DIR")
    return ActionTrace(path) if path else None

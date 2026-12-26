"""Windows and Linux shell for the exact same in-process PhoneDive Bridge."""
import asyncio
import base64
import io
import os
import queue
import threading
import tkinter as tk
from tkinter import simpledialog, ttk
import webbrowser
from PIL import Image, ImageTk

from phonedive.native_bridge import Bridge


def fit(area, source):
    width,height=area
    sx,sy=source
    scale=min(width/sx,height/sy)
    w,h=max(1,round(sx*scale)),max(1,round(sy*scale))
    return (width-w)//2,(height-h)//2,w,h


def location(rect, x, y, dragging=False):
    left,top,w,h=rect
    if not dragging and not (left<=x<left+w and top<=y<top+h):
        return None
    return [min(1000,max(0,round((n-offset)*1000/max(1,length-1))))
            for n,offset,length in ((x,left,w),(y,top,h))]


class DesktopBridge(Bridge):
    def __init__(self):
        super().__init__()
        self.events=queue.Queue()
        self.inbox=queue.Queue()
        self.frame=None

    def publish(self,kind,**values):
        if kind=="frame":
            self.frame=values
        elif kind in ("connected","disconnected","setup_status","mic","dispatch","answer",
                     "question","state","error","manual","asr","guide","highlight"):
            self.events.put((kind,values))

    async def commands(self):
        try:
            while not self.stop.is_set():
                try:
                    command=self.inbox.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(.009)
                    continue
                try:
                    await self.command(command)
                except Exception:
                    self.publish("error",text="检查连接和配置后重试")
        finally:
            self.stop.set()


class Window:
    def __init__(self, root, bridge):
        self.root,self.bridge=root,bridge
        self.connected=self.dragging=self.mic=False
        self.last=self.rect=self.size=None
        self.photo=None
        self.picture=None
        self.state=tk.StringVar(value="等待 Android 手机")
        self.info=tk.StringVar(value="连接已授权 USB 调试的手机")
        self.task=tk.StringVar()
        root.title("PhoneDive")
        root.geometry("940x760")
        root.minsize(744,580)
        root.configure(bg="#e6eff6")
        style=ttk.Style(root)
        style.theme_use("clam")
        style.configure("TButton",padding=(10,8),background="#f7fafc",foreground="#172c49",borderwidth=0)
        style.configure("Focus.TButton",background="#233957",foreground="white")
        style.map("TButton",background=[("active","#c8ddee")],foreground=[("active","#132745")])
        root.grid_rowconfigure(0,weight=1)
        root.grid_columnconfigure(0,weight=4,uniform="body")
        root.grid_columnconfigure(1,weight=5,uniform="body")
        left=tk.Frame(root,bg="#dae7f1",pady=18,padx=16)
        left.grid(row=0,column=0,sticky="nsew")
        controls=tk.Frame(left,bg=left["bg"])
        controls.pack(side="bottom",pady=(14,0))
        for title,code in [("返回",4),("桌面",3),("最近",187),("唤醒",224)]:
            ttk.Button(controls,text=title,width=5,command=lambda k=code:self.send("key",code=k)).pack(side="left",padx=2)
        self.screen=tk.Canvas(left,bg="#cedeea",highlightthickness=0)
        self.screen.pack(fill="both",expand=True)
        for event,phase in [("<ButtonPress-1>","down"),("<B1-Motion>","move"),("<ButtonRelease-1>","up")]:
            self.screen.bind(event,lambda e,p=phase:self.mouse(e,p))
        self.screen.bind("<Button-3>",lambda e:self.send("key",code=4))
        self.screen.bind("<Configure>",lambda e:self.paint())
        right=tk.Frame(root,bg="#edf3f8",padx=23,pady=22)
        right.grid(row=0,column=1,sticky="nsew")
        def label(**kw):
            result=tk.Label(right,bg=right["bg"],fg="#1f3653",anchor="w",justify="left",**kw)
            result.pack(fill="x",pady=5)
            return result
        label(text="PhoneDive",font=("TkDefaultFont",21,"bold"))
        label(textvariable=self.state,font=("TkDefaultFont",13,"bold"),wraplength=340)
        label(textvariable=self.info,wraplength=340)
        row=tk.Frame(right,bg=right["bg"])
        row.pack(fill="x",pady=8)
        self.provider=ttk.Combobox(row,values=("DeepSeek","OpenAI","Codex"),state="readonly",width=11)
        self.provider.pack(side="left")
        self.provider.bind("<<ComboboxSelected>>",lambda e:self.configure())
        ttk.Button(row,text="本次密钥",command=self.key).pack(side="left",padx=6)
        ttk.Button(row,text="连接帮助",command=lambda:webbrowser.open("https://developer.android.com/tools/releases/platform-tools")).pack(side="left")
        label(text="操作与结果")
        self.log=tk.Text(right,height=5,wrap="word",padx=14,pady=14,relief="flat",background="#f9fcfe",foreground="#19334e",spacing3=6,state="disabled")
        self.log.pack(fill="both",expand=True,pady=6)
        entry=ttk.Entry(right,textvariable=self.task,font=("TkDefaultFont",13))
        entry.pack(fill="x",ipady=8,pady=8)
        entry.bind("<Return>",lambda e:self.submit())
        actions=tk.Frame(right,bg=right["bg"])
        actions.pack(fill="x")
        ttk.Button(actions,text="发送任务",style="Focus.TButton",command=self.submit).pack(side="right")
        ttk.Button(actions,text="停止并接管",command=lambda:self.send("end")).pack(side="left")
        self.voice=ttk.Button(actions,text="开启语音",command=lambda:self.send("end" if self.mic else "speak"))
        self.voice.pack(side="left",padx=6)
        self.send("setup")
        root.protocol("WM_DELETE_WINDOW",self.quit)
        self.tick()

    def quit(self):
        self.send("close")
        self.root.destroy()

    def send(self,kind,**values):
        self.bridge.inbox.put(dict(kind=kind,**values))

    def configure(self):
        self.send("configure",source=self.provider.get().lower(),consent=True,engine="terra")

    def key(self):
        provider=self.provider.get().lower()
        if provider not in ("deepseek","openai"):
            self.info.set("请选择 DeepSeek 或 OpenAI。Codex 请使用已登录的本机 CLI。")
            return
        value=simpledialog.askstring("仅保留到退出",self.provider.get()+" API Key",show="*",parent=self.root)
        if value and value.strip():
            self.send("session_key",source=provider,key=value.strip(),consent=True)

    def submit(self):
        if self.connected and self.task.get().strip():
            self.send("text",text=self.task.get().strip())
            self.task.set("")

    def mouse(self,event,phase):
        if not self.connected or not self.rect or (phase!="down" and not self.dragging):
            return
        pt=location(self.rect,event.x,event.y,self.dragging)
        if pt is None:
            return
        self.dragging=phase!="up"
        self.send("mouse",phase=phase,size=self.size,x=pt[0],y=pt[1])

    def paint(self):
        if self.picture is None:
            return
        self.rect=fit((self.screen.winfo_width(),self.screen.winfo_height()),self.size)
        x,y,w,h=self.rect
        self.photo=ImageTk.PhotoImage(self.picture.resize((w,h),Image.Resampling.BILINEAR))
        self.screen.delete("all")
        self.screen.create_image(x,y,image=self.photo,anchor="nw")

    def append(self,text):
        self.log.configure(state="normal")
        self.log.insert("end",text+"\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def tick(self):
        for _ in range(50):
            try:
                kind,m=self.bridge.events.get_nowait()
            except queue.Empty:
                break
            value=m.get("text","")
            if kind=="setup_status":
                self.provider.set({"deepseek":"DeepSeek","openai":"OpenAI","codex":"Codex"}.get(m["selected"],""))
                steps=m["device"].get("steps",[])
                self.info.set(" ".join(steps) or ("已配置模型 · 随时可以手动接管" if m["configured"] else "选择模型并配置密钥后可发送任务"))
            elif kind in ("connected","disconnected"):
                self.connected=kind=="connected"
                self.state.set("Android 已连接" if self.connected else value)
                if not self.connected:
                    self.screen.delete("all")
                    self.picture=self.rect=self.last=None
                    self.dragging=False
            elif kind=="mic":
                self.mic=m["on"]
                self.voice.configure(text="结束语音" if self.mic else "开启语音")
            elif kind=="state":
                self.state.set(value)
            elif value and (kind!="asr" or m.get("final",True)):
                self.append(value)
        frame=self.bridge.frame
        if self.connected and frame and frame is not self.last:
            self.last=frame
            self.picture=Image.open(io.BytesIO(base64.b64decode(frame["image"]))).convert("RGB")
            self.size=list(self.picture.size)
            self.paint()
        self.root.after(32,self.tick)


def run():
    os.environ["PHONEDIVE_PURE_VISION"]="1"
    root=tk.Tk()
    bridge=DesktopBridge()
    Window(root,bridge)
    worker=threading.Thread(target=lambda:asyncio.run(bridge.run()),daemon=True)
    worker.start()
    root.mainloop()
    worker.join(6)

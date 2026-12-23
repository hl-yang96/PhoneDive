# 携程连续语音 · 脱敏指标摘要

2026-12-23，一次保存的本人中文原声以 1× 静音输入流式识别器，小米 Android 真机，原生 Mac 窗口，Terra Fast 双轨。测试从 Home 开始：打开携程、查询往返车次、查看两家酒店房型，最终提供汇总，未预订。实测版本 `ebce9fe`；此后接管修复未经这道题重跑，不能把该次成绩当作后续版本的实机验证。

## 公开完整演示

[README 动图](../../docs/media/ctrip-live.gif)与[完整静音 MP4](../../docs/media/ctrip-live.mp4)是同版 macOS 展示，分别为 **88.930 秒 / 88.933333 秒**。原生事件回放的全部 **[0.0, 85.9333) 秒**按 **1× 原速、未加速**保留，片尾业务画面另停留 **3.000 秒**，波形按停止收音状态收起。源片1,289帧/15fps；成片视频1,334帧/15fps。GIF按原时间取样，不把抽帧当加速。

**81.3823 秒**仍是原声开始到最终答复的任务计时。原始85.9333秒回放本来另含约0.23秒开头及约4.32秒结尾；新增3秒不计入任务耗时。展示制作没有重跑真机，也没有改变首动、操作间隔或缓存统计。

手机区域来自同次实录，PhoneDive界面按同次事件重绘。macOS桌面、菜单栏、Dock与菜单时钟为后制展示，不是现场桌面全屏录制；现有转写加亮和动作动效只是视觉提示，不向手机发送操作。通州补充出现后才强调对应转写和选站，未添加解释字幕或虚构点击。蓝色波形按同次录音PCM重建，复用正式应用的本地音量算法，不代表转写完成。保存原声只曾按实时注入ASR，公开GIF静音，公开MP4 **没有音轨**；原声与个人原始素材不公开。

桌面参考 [Apple macOS Ventura Light 壁纸（512 Pixels来源）](https://media.512pixels.net/downloads/macos-wallpapers-6k/13-Ventura-Light.jpg)，系统/App图标取自本机macOS资源，PhoneDive标识沿用项目画面。仅在合成演示中展示，不分发独立壁纸或图标；第三方页面、图像与标识保留各自权利归属，不能将其当作项目MIT代码素材。

| 公开文件 | 尺寸 / 帧数 | 实测时长 | 大小 |
|---|---|---:|---:|
| GIF | 1280 × 800 / 646帧；源时间约7.5fps取样 | 88.930秒 | 6,553,695字节 |
| 静音MP4 | 2304 × 1440 / 1334帧；15fps | 88.933333秒 | 8,356,982字节 |

GIF SHA-256：`aaa8e89daaa32f0f3e4de7f23d09061107e5f56afc3e0257572ac12c550d67f8`。MP4 SHA-256：`fd337036d7f0dd9fb76084d184b072619ffcec7c9b98e884a851b43ef076b9f4`。GIF的10毫秒时间精度与视频相差约3.3毫秒。新增3秒为片尾业务画面停留；波形仍按停止收音状态收起，没有新增手机操作。

## 公开了什么

[native-ctrip.json](native-ctrip.json) 仅保留相对时间、请求编号与轨道、转写事件的时间/定稿标记、动作提议/派发标记及用量。没有转写文本、模型答复、截图、声音、坐标、设备标识、账号、应用清单、绝对时间或私人目录。可执行意图的首次转写只保留 `executable_intent: true` 标记。原始记录私有保管；本摘要支持复算公布的指标，不能独立核验原始画面或结果正确性。

时间原点为原声开始，不含连接、应用准备和模型初始化。音频文件长 60.672 秒；`audio_end` 为最后一个流式音频块送完的实际事件，与文件长度可能有毫秒级差异。

| 指标 | 定义 | 本次 |
|---|---|---:|
| 首次相关派发 | 首个 `dispatch` − 首个可执行意图 `asr` | 1.0367 秒 |
| 相邻派发中位 | 25 个 `dispatch` 的 24 个相邻差值之中位数 | 2.04685 秒 |
| 原声开始至交付 | `answer` − `start`，含说话时间及最终核对 | 81.3823 秒 |
| 原声文件长度 | 原文件样本数 ÷ 采样率 | 60.672 秒 |
| 早于第一句定稿 | 第一条 `final: true` 转写 − 首次 `dispatch` | 1.1726 秒 |
| 快轨缓存读取占比 | 47 条快轨用量中 `sum(cached) / sum(tokens)` | 93.12% |

首动从转写足以执行时起算，未包含此前的发音与识别延迟。派发为控制器尝试发送输入，不证明 App 已显示或操作成功。全部相邻间隔包含用户继续说话、页面加载、拒绝和额外推理；此处没有挑出“普通有效操作”再计算。缓存是服务端报告的 token 加权读取比例，不是请求命中率，也不是 GPU KV 使用率或延迟因果实验。

保存原声经过真实 ASR、视觉模型和手机执行器，但没有测试现场麦克风、远场、噪声或大样本稳定性。只有一次运行，不报告普遍成功率。最终汇总包含往返车次、停留时长和两家酒店的房型/早餐/取消条件；价格与余量均为当时页面信息，没有验证最终支付总额。

## 本地复算 / Recalculate locally

在仓库根目录运行；使用 Python 3.10+ 标准库，无需手机、密钥、网络或录音。沿用已有 [native_metrics.py](native_metrics.py)，不创建新的统计实现。

```bash
python3.12 - <<'PY'
import json
import runpy
from statistics import median

sample = json.load(open("bench/live/native-ctrip.json"))
rows = sample["events"]
profile = runpy.run_path("bench/live/native_metrics.py")["profile"]
result = profile(rows)[0]
actions = [e["t"] for e in rows if e["kind"] == "dispatch"]
intent = next(e["t"] for e in rows if e.get("executable_intent"))
print("first relevant dispatch:", round(actions[0] - intent, 4), "s")
print("dispatches:", len(actions))
print("median interval:", round(median(b-a for a, b in zip(actions, actions[1:])), 5), "s")
print("end to end:", result["elapsed_ms"] / 1000, "s")
print("original audio:", sample["original_audio_seconds"], "s")
print("actor cache read share:", result["inference"]["actor"]["cache_pct"], "%")
PY
```

**English:** One saved human recording streamed in real time through ASR and the real Android controller, not a live microphone test. The clock starts with speech playback; first-action latency starts with the first actionable transcript. Dispatch intervals include speech, loading and retries. The JSON omits all content, media, coordinates and identifiers. It reproduces the reported timing and token calculations, not an independent correctness audit. The measured revision predates the later takeover fixes; no fresh device run is implied.

The public macOS presentation keeps the 85.93 s source timeline and adds a 3 s final hold. Desktop chrome and action highlights are composited for display; they do not send phone input. Public media is silent.

# 携程连续语音 · 脱敏指标摘要

2026-12-23，一次保存的本人中文原声以 1× 静音输入流式识别器，小米 Android 真机，原生 Mac 窗口，Terra Fast 双轨。测试从 Home 开始：打开携程、查询往返车次、查看两家酒店房型，最终提供汇总，未预订。实测版本 `ebce9fe`；此后接管修复未经这道题重跑，不能把该次成绩当作后续版本的实机验证。

## 公开完整演示

[README 动图](../../docs/media/ctrip-live.gif) 展示同次实测从桌面启动到车次、两家酒店及最终答复的完整过程，**85.93 秒，1× 原速，未加速，静音**。来源是原生界面事件回放的全部 **[0.0, 85.9333) 秒**，原视频 1,289 帧 / 15 fps。动图按真实时间取样，保留操作、等待及首尾停留，不把抽帧当加速。

**81.3823 秒**是原声开始到最终答复的任务计时。完整回放另包含约 0.23 秒的开头及约 4.32 秒的结尾，两种时长不能混用。原生界面与操作动效由同次事件重绘，手机区域来自实录，不是现场桌面全屏录制。原声文件与原始视频文件保留本地，公开动图为静音。

本次录像来自测试机。按完整账号、手机号、证件号、私人精确住址、可用订单凭据和私信的范围核查，未发现需要新增遮挡的内容。桌面图标、通知角标、普通历史选择、路线、日期、推荐和积分会员信息均按原片正常显示，没有大块遮挡或“已遮挡”提示语。源录屏已置白的上下系统栏原样保留，不做恢复。仅添加简约的 1× 标注顶栏，没有新增底栏。下方的首动与操作间隔仍按原始事件计算，不从动图估测。

动图为 900 × 877，共 431 帧，7,287,133 字节，名义 5 fps，累计帧时长 85.930 秒。末尾仍按源时间停留，GIF 的 10 毫秒精度与 85.9333 秒源片相差约 3.3 毫秒。SHA-256：`5b71d817e08cf33cbaa98028a9cf09bad3e5ca7cfe9525efe4325b85a172f137`。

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

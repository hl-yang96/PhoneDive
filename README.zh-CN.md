# PhoneDive · Skydive 式原生手机操作

**把 Skydive 的连续交互带到 Android。** 一台 Mac 接上真机或模拟器，普通视觉模型就能连续看屏、翻页、跨 App 查证。独立开源项目，MIT 许可。

[English](README.md) · [免密钥回放](#离线回放) · [连接手机](#连接手机) · [速度明细](bench/live/fixed-pairs.json) · [四方评测](bench/paired/README.md) · [原生 Mac 窗口](docs/native.md)

## 一句话还没说完，手机已经打开了猫眼

[看 28 秒的语音启动](docs/media/early-open.mp4) · [看 58 秒的人机接力](docs/media/handover.mp4) · [四方同题记录](bench/field/README.md)

说“帮我打开猫眼，然后告诉我……”时，PhoneDive 先确认应用名，等后半句说完再查详情。**第 8.94 秒已看到猫眼，语音识别在第 10.86 秒才判定这句话结束。** 第二段演示中，人接管手机换了一部电影，再问“现在这部和刚才那部哪个短”，它记住了上一部，答出两部都是 151 分钟。

实机录制，合成中文语音按实时速率注入本地识别器，接管手势由脚本模拟。只提前打开已允许的应用。没有测试远场麦克风。

## 两人下班看电影，手机要跨两个 App 查什么

[![猫眼与高德同题实录。四组同步播放开头 32 秒，片尾列出完整结果](docs/media/race.gif)](docs/media/race.zh-CN.mp4)

[高清对照 · 14 秒](docs/media/race.zh-CN.mp4) · 前 32 秒按 4 倍速播放，片尾统计整题。片中 PhoneDive 用的是查全两家交通的 163.7 秒版本。

| PhoneDive 真机记录 | 交付分 | 端到端 | 相邻动作中位间隔 | 缓存读取占输入 | 估算费用 |
|---|---:|---:|---:|---:|---:|
| 12 月 21 日原版 | 95 | 205.9 秒 | 3.22 秒 | 77.1% | $0.2672 |
| 两家影院，两人去首选的路线 | 95 | **125.1 秒** | 2.90 秒 | 76.3% | **$0.1834** |
| 两家影院，两人去两家的路线 | **100** | 163.7 秒 | **2.29 秒** | **83.6%** | $0.2521 |

同分的两次记录用时相差 **39.3%**，相对合并后的 171.4 秒对照省 **27.0%**。满分记录中快轨缓存读取占 89.1%，整题高于 Freefall 和 Linger 的 Android 移植版，低于 Codex CLI。Skydive 通过独立投屏拿到 95 分，任务活跃时间 203.6 秒。它设置了 18 点出发，PhoneDive 用的是题目允许的夜间估时加缓冲。服务、时钟和执行路径有差异，样本不能证明普遍倍数。异地租车这轮最高 70.8 分，未过 80 分线。

[逐项评分、用量和失误](bench/field/README.md) · [原始对照表](bench/paired/metrics.csv) · [连续视觉与双轨设计](docs/dual-track.md)

## 手机连续操作，能快到什么程度？

[看 21 秒前后对比](docs/media/pace.zh-CN.mp4) · [五次运行数据](bench/field/README.md#how-long-between-gestures)

豆瓣前八名，同一道双片排期题，五次都答对了 52 项。最后两轮的动作间隔中位数分别是 **1.16 秒、1.14 秒**。其中一轮 78.1 秒交付，35 个动作只需快轨回答 15 次。模型先指定同屏候选，执行器核实已返回原列表、目标仍在原位，才会继续。中间也有一次反复回查，花了 182.8 秒。这个速度适用于连续浏览，跨应用填表仍慢得多。

## 早期三组列表任务

| **3.62 倍** · 三组同分任务的端到端用时比 | **95 分** · 另一道跨 App 影院题 |
|---|---|
| 对比 Codex CLI，三组真机任务合计从 **901.7 秒降至 248.9 秒**，双方均得 194/194。 | 同查猫眼和高德，PhoneDive 比 Codex CLI **多 15 分，早 36.7 秒交付**。 |

[![豆瓣同题真机对照。第 80 秒，左边已覆盖 8 部影片资料，右边覆盖 2 部。](docs/media/speed.gif)](docs/media/speed.zh-CN.mp4)

[看 32 秒中文高清对照](docs/media/speed.zh-CN.mp4) · 两次录屏前 89 秒同步四倍速播放。进度条按复核过的影片资料页计数，片尾给出包含最终答复的整题耗时。

## 速度 · 同样查完 8 部电影，早 4 分 08 秒交卷

豆瓣一周口碑榜前八名，逐部打开资料。晚上七点开始，中间休息 15 分钟，选两部评分之和最高、能在 23:30 前看完的电影。**第 80 秒，PhoneDive 已覆盖 8 部，Codex CLI 覆盖 2 部。** 最后双方都答对了。

| 12 月 18 日真机配对 | Codex CLI | PhoneDive | 用时比 | 双方各自得分 |
|---|---:|---:|---:|---:|
| [8 部电影选双片排期](docs/movies-fixed.svg) | 337.23 秒 | **89.17 秒** | 3.78× | 52/52 |
| [12 班高铁选会程](docs/conference-timeline.svg) | 265.66 秒 | **68.76 秒** | 3.86× | 78/78 |
| [10 本书按预算选两本](docs/reading-timeline.svg) | 298.81 秒 | **90.98 秒** | 3.28× | 64/64 |
| **合计** | **901.70 秒** | **248.91 秒** | **3.62×** | **194/194** |

同一台小米，同一模型，Codex CLI 走账号服务，PhoneDive 走 Responses API。从打开的列表页接收任务算到交付，含计算和核验，不含启动和复位。三组为已完成的列表类配对，只有电影复测提前约定双方无论成败都跑。看[全部 34 次开发记录](bench/live/android-results.json)，PhoneDive 通过 7/24，CLI 通过 6/10，任务分布和版本不同，不能据此推断整体胜率。

[实验边界](docs/live-results.md) · [事件与验收表](bench/live/fixed-pairs-events.json) · [复算方法](bench/paired/README.md#reproduce-the-headlines)

## 12 月 21 日存档 · 四个 Agent，谁能选出两人都赶得上的场次

两个人 18:00 从不同地点下班，先查猫眼两家影院，再用高德比较路线。PhoneDive 选了 **19:30**，加上地铁缓冲后，分别还剩 **38 和 29 分钟**，有一处换乘站没查全。最快的 Linger 给出 19:00 场，也指出按自己的估计有一人 19:07 才到。

[看这道题的独立录像](docs/media/cinema.zh-CN.mp4) · 12 月 21 日，同一 Terra API、同一题面。首轮指环境准备后的正式运行。耗时和费用按末轮独立答复计算。Freefall、Linger 均由我们移植到 Android。

| 方案 | 首轮独立分 | 追加试跑 | 末轮独立分 / 100 | 末轮用时 | 总 Token | API 估算 |
|---|---:|---:|---:|---:|---:|---:|
| **PhoneDive** | **95** | 0 | **95** | 205.9 秒 | 753,579 | $0.2672 |
| Codex CLI | 80 | 0 | 80 | 242.6 秒 | 1,965,415 | **$0.1692** |
| [Freefall](https://github.com/walidboulanouar/freefall) 移植版 | 0 | 5 | 75 | 216.1 秒 | ≥236,058 | ≥$0.3116 |
| [Linger-Skydive](https://github.com/simplexai-labs/linger-skydive) 移植版 | 0 | 1 | 80 | **201.5 秒** | 301,824 | $0.2888 |

**人工补答和额外整理一律不加分。** 首轮 Freefall 提前结束，Linger 在滚动后没拿到新帧，未交付。后续试跑包含适配器修复，不能当作原版软件的失败率。Freefall 中间三次额外整理的结果都按独立 0 分计。PhoneDive 正式运行前也有一次 12.9 秒的权限弹窗中断。[逐轮记录和预跑说明](bench/paired/README.md#independent-delivery)

这道题 PhoneDive 比 CLI 省时 **15.1%**，贵 **0.098 美元**。Linger 早 4.4 秒交卷。Freefall 缺一份用量回执。这一组固定对照未含 Skydive，后续投屏实测见[复测记录](bench/field/README.md)。

<details>
<summary>失败案例 · 四组都没查齐三款 SUV 的最终价</summary>

**机场异地还车**　两家平台查三款 SUV，核实雪地胎、最高保障和 72 小时含费总价。**四组都只完成了部分要求。**

| 方案 | 交付分 / 100 | 部分答复耗时 | 总 Token | API 估算 |
|---|---:|---:|---:|---:|
| PhoneDive | 58.3 | 107.0 秒 | 234,349 | **$0.1031** |
| Codex CLI | **66.7** | 205.2 秒 | 1,540,557 | $0.1437 |
| Freefall 移植版 | 58.3 | 217.4 秒 | 246,691 | $0.3416 |
| Linger-Skydive 移植版 | 58.3 | 217.5 秒 | 418,212 | $0.4218 |

PhoneDive 在第 91.5 秒触发操作保护，随后整理已有证据。同为 58.3 分，费用估算比 Freefall 低 **69.8%**、比 Linger 低 **75.6%**。该题 Codex 得分最高。没有一组拿到三款车的最终应付价。

[逐项评分、失败与重试](bench/paired/README.md) · [原始数值](bench/paired/metrics.csv) · [早期实验](bench/life/legacy.zh-CN.md) · 用 `python3 bench/paired/verify.py` 本地复算。

</details>

## 离线回放

只需 Python 3.10 以上和浏览器。无需手机、密钥或安装依赖。

```bash
git clone https://github.com/hl-yang96/PhoneDive.git
cd PhoneDive
python3 demo.py
```

拖到 **00:50** 看计划被撤销，**01:11** 看晚场票价，**02:55** 看第二个人的通勤。点击「看结论」读答复摘要。回放采用真实操作时间，画面只保留公开关键帧，两帧之间停留在上一张图。执行 `python3 demo.py --save replay.html` 可以导出单文件，直接发给同事体验。

![PhoneDive Studio · replay](docs/media/cover-zh.png)

## Mobile Native 具体做了什么

- **只看手机。** 直接读取 scrcpy 视频流，沿用手机纵横比，限制长边，按需选取画面并压缩。模型无需辨认电脑桌面里的投屏窗口。
- **手势用短指令。** `N;` 翻下一页，`T x y;` 点击。拖多远、如何减速、何时松手交给执行器。不同 App 滚动距离仍有差异。
- **连续观察，执行前复查。** 模型还在生成时，手机画面继续刷新。上一轮还在校验时可以预读下一帧。唯一的执行器比对最新窗口和画面，过期的候选动作可以被撤销。
- **快慢双轨。** 快轨选下一步，慢轨跟踪还缺什么证据。两轨可用同一个模型。模型仍按轮请求，连续交互由外层程序调度。[双轨设计](docs/dual-track.md) · [慢轨如何交接](docs/planning.md)
- **统一控制台。** 输入任务、只读投屏、查看进度、复制结果。可选[本地普通话语音输入](docs/voice.md)，支持按住说话、打断和连续追问。转写文本与选中画面仍会发给模型。

## 连接手机

目前为需要看护的 Alpha 版。实时 Studio 需要 macOS、Python 3.12、Chrome、Swift 命令行工具和 [Android 平台工具](https://developer.android.com/tools/releases/platform-tools)。启动一台模拟器或在解锁的手机上授权 USB 调试，先打开系统时钟。通过环境变量配置 `OPENAI_API_KEY` 或登录有相应模型权限的 Codex CLI。

```bash
# 在上面克隆的目录内执行
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install '.[bench]'
phonedive setup
phonedive doctor
phonedive-studio
```

先试 **“读出屏幕上的时间，不要点击。”** 多设备时给 doctor 和 Studio 加 `--serial 设备名`。从小米、Launcher3 或 Pixel 桌面直接启动 Studio 会进入应用选择页。在应用内启动且需要跨应用时运行 `phonedive-studio --choose-apps`，在本地勾选应用，再说“查一下明天北京到上海的高铁”。模型会根据需求和可用应用选择目标。[查看应用选择与语音设置](docs/voice.md)

**只在公开页面使用。** 云端调用会产生费用，屏幕可能带有隐私信息。关闭其他控制程序，避开登录、支付和敏感页面。Esc 可以停止后续动作，已经发出的手势无法撤回。

[完整指南](docs/guide.zh-CN.md) · [安全边界](SECURITY.md) · [研究笔记](docs/skydive.md) · [参与贡献](CONTRIBUTING.md)

**欢迎挑战翻页。** 如果一次翻页漏掉一行，请[提交可复现的例子](https://github.com/hl-yang96/PhoneDive/issues/new?template=android.yml)，附 Android 版本和预期重叠区域。请勿上传私人画面。

独立开源项目，灵感来自 [OpenAI Skydive](https://openai.com/index/meet-skydive/) 及上面的社区项目。代码采用 MIT 许可，第三方应用画面归各自权利人所有。

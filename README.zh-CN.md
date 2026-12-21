# PhoneDive

**给 AI 助手一部真手机。** 受 Skydive 启发，PhoneDive 让普通视觉模型连续观察 Android、执行手势、跨 App 核对结果。把手机用 USB 接上 Mac，或者启动一台 Android 模拟器，就能在同一个窗口里发任务、看操作、读答案。

[English](README.md) · [离线回放](#离线回放) · [连接手机](#连接手机) · [评测明细](bench/paired/README.md) · [MIT](LICENSE)

![PhoneDive Studio 真机任务回放，左侧看排片，右侧看每次操作和任务进展](docs/media/cover-zh.png)

> 两个人都在晚上六点下班，隔着半个北京。查两家影院的排片、票价，再打开地图，选一场两个人都赶得上的电影。

**205.9 秒，95 分。** 同一台小米、同一道题，PhoneDive 比 Codex CLI 多核实了一家影院，早 **36.7 秒**交付，多得 **15 分**，API 估算多花 **0.098 美元**。两边都有换乘细节没查全。

[![两组真机录像按任务时间对齐，先看开场，再看整题结果](docs/media/cinema.gif)](docs/media/cinema.zh-CN.mp4)

[看 30 秒中文对比视频](docs/media/cinema.zh-CN.mp4) · 两次独立运行，前 74 秒同步四倍速回放，末尾展示整题成绩。每条短线对应一次动作，含等待。

## 离线回放

只需 Python 3.10 以上和浏览器。无需手机、密钥或安装依赖。

```bash
git clone https://github.com/hl-yang96/PhoneDive.git
cd PhoneDive
python3 demo.py
```

拖到 **00:50** 看计划被撤销，**01:11** 看晚场票价，**02:55** 看第二个人的通勤。点击「看结论」读答复摘要。回放采用真实操作时间，画面只保留公开关键帧，两帧之间停留在上一张图。执行 `python3 demo.py --save replay.html` 可以导出单文件，直接发给同事体验。

## 同一台手机，四个 Agent

同一道题使用相同用户指令、同一台小米、同一 Terra API，每组保留一次结果。下表记录开发版当日表现，公开版可回看这次任务。Freefall 和 Linger 由我们适配到 Android。没有实测 OpenAI Skydive。

**01 · 下班看电影**　猫眼查场次，高德查两个人的路线。评分看最后交给用户的答案有多少证据支持。

| 方案 | 交付分 / 100 | 整题耗时 | 动作间隔中位数 | 总 Token | API 估算 |
|---|---:|---:|---:|---:|---:|
| **PhoneDive** | **95** | 205.9 秒 | **3.224 秒** | 753,579 | $0.2672 |
| Codex CLI | 80 | 242.6 秒 | 6.540 秒 | 1,965,415 | **$0.1692** |
| [Freefall](https://github.com/walidboulanouar/freefall) 移植版 | 75 | 216.1 秒 | 5.014 秒 | ≥236,058 | ≥$0.3116 |
| [Linger-Skydive](https://github.com/simplexai-labs/linger-skydive) 移植版 | 80 | **201.5 秒** | 3.248 秒 | 301,824 | $0.2888 |

**操作节奏达到 Codex CLI 的 2.03 倍**，按 6.540 ÷ 3.224 计算。PhoneDive 做了 47 步，Codex 做了 28 步，整题省时 **15.1%**。Linger 最快，比 PhoneDive 早 4.4 秒交付，但按它自己留的缓冲，有一人会迟到。Freefall 少一份用量回执。

**02 · 机场异地还车**　两家平台查三款 SUV，核实雪地胎、最高保障和 72 小时含费总价。**四组都只完成了部分要求。**

| 方案 | 交付分 / 100 | 部分答复耗时 | 总 Token | API 估算 |
|---|---:|---:|---:|---:|
| PhoneDive | 58.3 | 107.0 秒 | 234,349 | **$0.1031** |
| Codex CLI | **66.7** | 205.2 秒 | 1,540,557 | $0.1437 |
| Freefall 移植版 | 58.3 | 217.4 秒 | 246,691 | $0.3416 |
| Linger-Skydive 移植版 | 58.3 | 217.5 秒 | 418,212 | $0.4218 |

PhoneDive 在第 91.5 秒触发操作保护，随后整理已有证据。同为 58.3 分，费用估算比 Freefall 低 **69.8%**、比 Linger 低 **75.6%**。该题 Codex 得分最高。没有一组拿到三款车的最终应付价。

[逐项评分、失败与重试](bench/paired/README.md) · [原始数值](bench/paired/metrics.csv) · [早期实验](bench/life/legacy.zh-CN.md) · 用 `python3 bench/paired/verify.py` 本地复算。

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

先试 **“读出屏幕上的时间，不要点击。”** 多设备时给 doctor 和 Studio 加 `--serial 设备名`。跨应用示例，先打开猫眼，再运行 `phonedive-studio --package com.sankuai.movie --companion com.autonavi.minimap`。

**只在公开页面使用。** 云端调用会产生费用，屏幕可能带有隐私信息。关闭其他控制程序，避开登录、支付和敏感页面。Esc 可以停止后续动作，已经发出的手势无法撤回。

[完整指南](docs/guide.zh-CN.md) · [安全边界](SECURITY.md) · [研究笔记](docs/skydive.md) · [参与贡献](CONTRIBUTING.md)

**欢迎挑战翻页。** 如果一次翻页漏掉一行，请[提交可复现的例子](https://github.com/hl-yang96/PhoneDive/issues/new?template=android.yml)，附 Android 版本和预期重叠区域。请勿上传私人画面。

独立开源项目，灵感来自 [OpenAI Skydive](https://openai.com/index/meet-skydive/) 及上面的社区项目。代码采用 MIT 许可，第三方应用画面归各自权利人所有。

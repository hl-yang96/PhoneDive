# PhoneDive

## 0.4 预览版

[豆姐 0.4.14 APK](https://github.com/hl-yang96/PhoneDive/releases/download/v0.4.14-preview/Doujie-PhoneDive-0.4.14-arm64.apk) · [下载桌面客户端](https://github.com/hl-yang96/PhoneDive/releases/tag/v0.4.0-preview) · [桌面使用说明](desktop/README.md) · [豆姐独立安卓仓库](https://github.com/hl-yang96/open-doubao-phonedive)

支持 Android 11 及以上 arm64 手机，桌面支持 Apple 芯片 Mac、Windows x64、Linux x86_64。选择模型后可以直接发文字任务。安卓的后台待命会持续向百炼发送音频，唤醒一次可连续补充要求。[后台执行](android/docs/background.zh-CN.md)可选电脑连接的 scrcpy 副屏或实验性的 Shizuku 本机副屏。iPhone 镜像为实验适配，尚未通过 iPhone 真机验收。项目独立开发。MIT 许可针对代码，第三方角色与标识权利归原权利人。

**面向手机的 OpenAI Skydive 开源替代方案。**

在 Mac 上用语音指挥 AI 操作手机，随时接手。

[English](README.md) · [快速开始](#快速开始) · [文档](docs/native.md) · [路线图](#路线图)

![PhoneDive 操作真实手机，1× 原速，静音](docs/media/ctrip-live.gif)

**1× 原速 · 未加速 · 静音** · [观看 MP4](docs/media/ctrip-live.mp4)。历史连续语音实测；macOS 展示框与动作提示依同次手机实录后制合成。[来源与指标](bench/live/native-ctrip.md)。

## 为 Phone Use 而构建

- **流式输入。** 根据部分转写开始操作，边说边补条件、改指示。
- **快慢轨并行。** 快轨执行手机操作，后台规划跟踪证据、核对结果。
- **增量视觉上下文。** 段内追加观察，复用模型支持的续接能力，后台整理历史。
- **自选模型与账号。** 使用本机官方 Codex CLI 的 ChatGPT 登录，或接入 OpenAI / DeepSeek API。

## 快速开始

当前使用方式：**Mac 应用 + USB 连接 Android 手机**。需要 macOS 14+、Python 3.12、Swift 命令行工具及 [ADB](https://developer.android.com/tools/releases/platform-tools)。

```bash
git clone https://github.com/hl-yang96/PhoneDive.git
cd PhoneDive
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install .
phonedive setup
PYTHON="$VIRTUAL_ENV/bin/python" bash mac/build.sh
open build/PhoneDive.app
```

手机开启 USB 调试，解锁后授权这台电脑，并关闭其他手机控制器。首次打开选择 **本机 Codex → 登录并使用 Codex**，或配置 API 来源。实际模型、额度与费用由账号及服务规则决定。

先试 **「读出屏幕上的时间，不要点击。」** 语音另需安装 `python -m pip install '.[voice]'`、配置百炼转写并允许麦克风权限。投屏中可点按、拖动、滚动接手；× 停止操作和收音。

[安装、授权与 USB 排障](docs/native.md) · [模型与语音配置](docs/native.md#openai-api-双轨模式)。源码构建依赖当前 Python 环境，移动目录后需重新构建。

## 实测对比

### 历史同题同分配对 · 2026-12-18

| 任务 | 两侧得分 | PhoneDive | Codex CLI |
|---|---:|---:|---:|
| 豆瓣八部电影比较 | 52/52 | 89.17 秒 | 337.23 秒 |
| 会议高铁选择 | 78/78 | 68.76 秒 | 265.66 秒 |
| 读书会选书 | 64/64 | 90.98 秒 | 298.81 秒 |

历史选定配对，计时包含终答；请求同款模型，PhoneDive 走 Responses API，Codex CLI 走账号服务。起点为已准备的列表页，上下文与服务入口不同，不能推广为普遍速度结论。[轨迹与复算](bench/paired/README.md#reproduce-the-headlines)。

### 历史影院与两人通勤 · 2026-12-21–22

| 方案 | 交付时间 | 得分 |
|---|---:|---:|
| PhoneDive · date_release | 125.1 秒 | 95/100 |
| Freefall · Android 移植 | 216.1 秒 | 75/100 |
| Linger · Android 移植 | 201.5 秒 | 80/100 |
| Codex CLI | 242.6 秒 | 80/100 |
| OpenAI Skydive · 桌面投屏 | 活跃计时 203.6 秒；回忆答复另 9.9 秒 | 95/100 |

各行是跨开发版本的单次选例。移植版不代表官方桌面产品；Skydive 使用不同活跃计时，模型与用量未知，后续文字追问取回原答复。因此不是同接口计时或产品排名。[证据与边界](bench/field/README.md)。

### 最新租车题开发快照 · 2026-12-24

| 方案 | 交付 / 停止 | 得分 |
|---|---:|---:|
| PhoneDive 开发快照 | 110.2 秒交付 | 8/10 |
| Linger · core + Android 传输层 | 未交付；178.5 秒停止 | 未交付 |
| Codex Desktop · Terra · ADB | 437.0 秒交付 | 9/10 |

Codex 答复覆盖更多要求，但超过五分钟时限；Linger 查看了两平台，因动作后新帧错误停止。起始页面、上下文和接口不同，均为非交错的单轮，不是严格 A/B。PhoneDive 实验快照尚未发布到 `main`；没有纳入 Skydive 或 Freefall 的同题租车实测。[方法、完成度、延迟、缓存与费用估算](bench/field/2026-12-24-phone-native.md)。

## 路线图

让 Phone Use 逐步直接运行在手机上：

- **Android 应用 — 开发中。** 在手机本机运行代理，尚非正式稳定发布。
- **iOS 设备支持 — 计划中。** 将连接的 iPhone 纳入操作流程。
- **iOS 应用 — 计划中。** 在平台能力范围内探索原生手机端体验。

## 证据与贡献

[演示指标](bench/live/native-ctrip.md) · [历史实测与失败](bench/field/README.md) · [评分口径](bench/paired/README.md) · [架构](docs/native.md) · [参与贡献](CONTRIBUTING.md)

目前为需要人在场的 Alpha。屏幕与对话发送给所选模型，语音发送给转写服务；隐私检查可能漏判。登录、验证、权限与交易由本人处理。已经派发的动作无法撤回。[安全说明](SECURITY.md)。

受 [OpenAI Skydive](https://openai.com/index/meet-skydive/) 启发的独立实现。代码采用 MIT 许可；第三方服务与内容遵循各自条款。

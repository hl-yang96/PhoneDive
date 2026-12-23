# PhoneDive · 和 AI 一起用 Android 手机

**说到「帮我打开携程」，1.04 秒后，PhoneDive 就点了图标。** 从可执行转写出现算起。你可以继续说目的地、改日期，或直接接手手机。

[English](README.md) · [开始试用](#连接手机试用) · [原生窗口与配置](docs/native.md)

![携程完整回放的macOS展示版，88.93秒，1×原速，静音](docs/media/ctrip-live.gif)

完整演示 · **88.93 秒** · **1× 原速，未加速** · 静音 · [MP4](docs/media/ctrip-live.mp4)。85.93秒原始回放，另加3秒片尾停留。macOS桌面与动作动效为后制展示，动效不执行手机操作。[来源与指标](bench/live/native-ctrip.md)。蓝色波形显示本地输入音量，不代表转写完成。

## 从打开携程，到车次和两家酒店

用户边说边补充周末出行要求。PhoneDive 从手机桌面打开携程，查询往返车次，再查看两家酒店房型并给出汇总。

| 2026-12-23 · Terra Fast · 小米真机 | 本次结果 |
|---|---:|
| 可执行转写出现 → 首次相关点击 | **1.04 秒** |
| 相邻手机操作的中位间隔 | **2.05 秒**（25 次操作，24 个间隔） |
| 原声开始 → 最终答复 | **81.38 秒**（含 60.67 秒原声） |

一次保存原声按 1× 回放，经过真实模型和手机执行器。操作按实际发送输入计时。[方法、边界、93.1% 快轨缓存读取与脱敏复算](bench/live/native-ctrip.md)。

## 怎么做到边说边做

- **原生手机协作。** USB 连真机，本机 ADB 连模拟器。Mac 投屏支持点按、拖动、滚动，人工接管让尚未发出的旧操作失效。
- **普通视觉模型配流式语音。** 转写持续更新，信息足够就开始，后面还能补条件、改口、追问。模型仍按轮接收选中的画面与文字。
- **快慢轨并行。** 快轨选下一步，慢轨跟踪证据和核对结果。历史按段追加并后台整理，慢轨落后时不会冻结手机操作。

灵感来自 [OpenAI Skydive](https://openai.com/index/meet-skydive/) 的连续人机协作。PhoneDive 是独立开源实现，连续性由客户端调度完成。MIT 许可。[早期公开语音演示](docs/media/early-open.mp4) · [早期人机接力演示](docs/media/handover.mp4)

## 连接手机试用

需要 **macOS 14+、Python 3.12、Swift 命令行工具、[ADB](https://developer.android.com/tools/releases/platform-tools)**。可以使用本机[官方 Codex CLI](https://developers.openai.com/codex/cli/) 的 ChatGPT 登录，无需另填 API Key，也可选择 OpenAI / DeepSeek API。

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

首次打开，选择 **本机 Codex → 登录并使用 Codex**。已有 ChatGPT 登录可直接确认使用，未登录时由官方 CLI 完成授权。实际模型和额度取决于账号与服务规则，不承诺订阅免费调用。已配置的用户直接进入操作界面，随时可从右上角设置切换来源或重新检测。

手机先开启 **开发者模式 → USB 调试**，用数据线连接 Mac，解锁后允许这台电脑调试。未连接、未授权或离线时，窗口会显示对应步骤和重新检测按钮。模拟器通过本机 ADB 连接。关闭其他手机控制器。

先输入 **“读出屏幕上的时间，不要点击。”** 验证读屏。文字不需要语音密钥。麦克风为可选功能，另装 `python -m pip install '.[voice]'`、配置百炼转写并允许 macOS 麦克风权限。点 × 停止当前操作和收音。[完整原生配置](docs/native.md)包含 API 密钥文件、登录恢复、Codex 版本要求和多设备说明。开发构建依赖当前源码和 Python 环境，移动目录后需重新构建。

没有手机或账号，可以运行 `python3 demo.py`，在浏览器体验已有公开画面的离线回放。无需安装依赖，它是与携程实测分开的历史 Studio 演示。

## 历史同题选例

每格为 **得分 / 整题秒数**，包含最终答复。两列分别使用各自相同的题面。

| 方案 | 影院与两人通勤 | 跨平台三款 SUV 租车 |
|---|---:|---:|
| PhoneDive | **95 / 125.1** | **70.8 / 175.3** |
| [Freefall](https://github.com/walidboulanouar/freefall) Android 适配 | 75 / 216.1 | 58.3 / 217.4 |
| [Linger](https://github.com/simplexai-labs/linger-skydive) Android 适配 | 80 / 201.5 | 58.3 / 217.5 |
| Codex CLI | 80 / 242.6 | 66.7 / 205.2 |

PhoneDive 为后续开发选例，Freefall、Linger 为我们适配并修复后的独立运行。这些不同版本的单次记录不代表原生桌面产品排名。租车均未核实三款车的最终全包价，PhoneDive 也未过 80 分线。[逐轮成绩、失败和用量](bench/field/README.md) · [固定对照与评分](bench/paired/README.md)

## 使用边界与更多资料

目前是需要人在场的 Alpha。屏幕、应用名称和对话会交给所选模型。开启语音后，音频会交给转写服务。所选服务按各自规则计费或扣减额度。隐私遮挡和视觉复核可能漏判，只在你允许的公开页面试用。登录、验证、权限和交易由本人处理。已进入手机传输的动作无法撤回，补充语音也不保证每次都及时改变当前动作。

[原生架构、上下文与接管](docs/native.md) · [双轨历史实验](docs/dual-track.md) · [历史规划实现](docs/planning.md) · [浏览器 Studio 指南](docs/guide.zh-CN.md) · [实验边界](docs/measurement.md) · [安全](SECURITY.md) · [贡献](CONTRIBUTING.md)

代码采用 MIT 许可。第三方服务、模型和应用内容遵循各自条款。欢迎提交可复现的问题，勿附私人画面、录音或凭据。

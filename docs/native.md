# PhoneDive 原生 Mac 窗口

连接一台已授权 USB 调试的 Android 手机。Mac 需要 macOS 14 或更新版本、Xcode 命令行工具、ADB 和 Python 3.10+。在项目根目录运行以下命令。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install '.[voice]'
phonedive setup
phonedive doctor
PYTHON="$VIRTUAL_ENV/bin/python" bash mac/build.sh
open build/PhoneDive.app
```

这个开发版会直接使用构建时的 Python 和源代码目录。移动目录后需要重新构建。多台设备时在构建前设置 PHONEDIVE_SERIAL。关闭其他占用手机的控制器。

## 输入与接管

- 手机可以停在任意普通页面。左侧镜像支持点击、双击、长按、拖动和滚轮。手动接管会让尚未下发的旧操作失效。手机熄屏时，点投屏下方的太阳图标唤醒。已亮屏时该按钮不会关屏，解锁仍由本人完成。
- 在底部输入文字后按回车，或点麦克风开始连续语音。可以改口、接着问或手动换页。答复后仍能继续说。点叉结束当前操作和收音。
- 右侧查看实时转写、操作和答复。间隔按相邻派发的时间计算，是否生效以手机画面为准。系统权限、登录和验证需要本人处理。
- 断开 USB 后窗口会重试连接。重连后请重新说出意图，避免执行断连前留下的动作。

## 数据与配置

默认配置下，文字和语音两种模式均使用 DeepSeek。可将密钥保存到仅本人可读的 `~/.config/phonedive/deepseek.key`，或在 macOS 钥匙串中使用服务 `org.phonedive.mac`、账户 `DEEPSEEK_API_KEY`。语音使用百炼配置 `~/.bailian/config.json` 中的 `api_key`。也可从已经设置 DEEPSEEK_API_KEY 和 DASHSCOPE_API_KEY 的终端直接启动 `build/PhoneDive.app/Contents/MacOS/PhoneDive`。请勿将密钥放进仓库。

麦克风开启后会将声音流发送给百炼。操作期间，屏幕图像、可启动应用名称、对话和操作记录会发送给 DeepSeek 用于决策、核对和整理历史。较长会话保留开头观察、最近画面和异步摘要。摘要可能遗漏细节。不要展示敏感信息。窗口不会自动将操作录屏保存到磁盘。

双轨模式构建时可设置 `PHONEDIVE_LIGHT_JPEG=1`，将发送给模型的 JPEG 质量从 89 调为 55。像素尺寸、触控坐标、原始投屏和本地识别不变。仅减少传输量，不能据此估算图像 token 降幅。小字和复杂纹理可能受损，默认关闭。

## 可选的 OpenAI 双轨模式

语音仍由百炼实时转写。屏幕、转写结果、应用名称与操作历史交由 OpenAI Responses API，动作、规划、历史摘要和最终核对都使用 `gpt-6.3-astra`，推理强度为 `low`。将 OpenAI 密钥保存在仅本人可读的 `~/.config/phonedive/openai.key`。若直接运行应用内的可执行文件，也可使用环境变量 `OPENAI_API_KEY`。

```sh
PHONEDIVE_ENGINE=astra PYTHON="$VIRTUAL_ENV/bin/python" bash mac/build.sh "build/PhoneDive Astra.app"
open "build/PhoneDive Astra.app"
```

也可以将构建命令中的 `PHONEDIVE_ENGINE` 改为 `terra`（GPT-6.1 Terra，推理强度 `none`）或 `sol`（GPT-6.2 Sol，推理强度 `low`）。三个引擎都支持下列选项。

默认沿用 API 项目服务档位。构建时另设 `PHONEDIVE_ASTRA_FAST=1` 可为每次请求指定 [Fast 档](https://developers.openai.com/api/docs/guides/fast-mode)，价格更高。实际档位以 API 返回值为准。构建产物不包含密钥。

OpenAI 双轨默认分别通过 WebSocket 续接上一条已完成的回复。只有当前窗口仍包含之前的完整前缀时才续接，压缩后重新建立上下文。构建时设置 `PHONEDIVE_ASTRA_DELTA=0` 可改用 HTTP。删除了原生窗口的 `PHONEDIVE_ASTRA_FULL` 开关，旧构建的同名设置也不会停用压缩。

## Terra 的画面和坐标

Terra 操作时使用长边不超过 720 像素的画面，保留宽高比。576 × 1280 的竖屏投屏对应 324 × 720 的模型输入。模型按所见图像的像素输出点位，程序把横纵坐标分别按两张图的端点换算，越界就重新观察。手动接管和投屏分辨率不变。其他引擎原有坐标协议不变。

最终核对时，若上一次动作来自缩小的普通页面，另带一张经过相同遮挡处理的操作前原尺寸投屏图，标记为历史资料。该图只用于复核小字，不进入快轨。它会增加核对输入量。用户接管、暂停、得到答复或进入已识别的私人表单会清除这份临时引用。仍需核实重要数字。

点击「展开全文」可在右栏查看和复制长答复，仍能操作手机或停止。开始下一次交互时恢复操作时间轴。手动接管和主动停止会取消尚未返回的快轨与规划请求。普通补充语音会打断过时的结果核对，但保留正在进行的动作推理。已经派发给手机的动作无法撤回。

动作后若遇全白过渡或稀疏占位图，控制器会在派发后的 0.9 秒内继续采样，有变化就重新检查。全屏变化较大时，对屏幕中间有文字的点击目标，会复查同一窗口、页面锚点、按钮文字和周围横条，再检查最新帧。此路径不适用于滑动或无文字图标。

## 连续对话的上下文

- 快慢轨共享操作记录，段内只追加。任一轨上报输入达到 24,000 token、记录达到 120 条、本地估算达到 53,000 单位（尚无用量时为 48,000）时，后台整理早期记录。答复后且累计至少 9,000 单位时可提前整理。没有固定的任务或动作次数上限。
- 摘要包含原意、改口、证据、待办与回执。成功后切换到新的一段，保留开头画面、最近记录、最新可用画面和整理期间的新语音与新操作。段首需要重新建立缓存。最终核对另带有限的历史图片，动作只参考当前页面。右侧的上下文和累计缓存比例只统计快轨。
- 将要移出当前段的用户定稿、已答复内容和追问，另存最多 9,000 个 UTF-8 字节的近期原文，在换段后供两轨回忆。原文摘录不含历史图像，仍会占用输入。早期细节可能随新对话被替换，历史价格和库存需回到当前页面核对。
- 本地估算按文字 UTF-8 字节数、每条 32 单位、每图 1,500 单位计算。720 长边模式的触发判断每图按 480 单位算，保留尾段时仍按 1,500 计算。此估算只作保护，不用于计算费用。后台同时最多一个摘要，24 秒超时，失败后至少等 5 秒再试。超过 64,000 单位或实测输入达到 80,000 token 会先保留最近记录、部分旧要求和已有摘要，标注旧细节需复核。10 万是监测目标，单条超长输入等情况可能超出。
- OpenAI 增量模式在慢轨空闲时沿用其连接，规划和核对共用固定指令前缀，核对要求放在新消息末段。慢轨忙时核对可独立请求。核对完即丢弃带历史证据的续接点，避免旧图混入后续操作。续接请求不保证服务端读到缓存，命中率按累计缓存读取 token 除以累计输入 token 计算。

## 可选的 GPT-Live 语音模式

在上述环境就绪后，将 OpenAI 密钥保存在仅本人可读的 `~/.config/phonedive/openai.key` 或设置运行时环境变量 `OPENAI_API_KEY`。构建一个独立的应用，退出已连接同一部手机的其他控制器再启动。

```sh
PHONEDIVE_ENGINE=gpt-live PYTHON="$VIRTUAL_ENV/bin/python" bash mac/build.sh "build/PhoneDive Live.app"
open "build/PhoneDive Live.app"
```

此模式只用 OpenAI。开启语音后，麦克风在一条 WebSocket 上连续向 GPT-Live 1.2 发送音频。输入转写片段一到就进入会话，约 720 毫秒没有新片段时合并成一句，后续可以继续改口。软件不播放返回的语音。点叉会停止采集和当前操作。输入文字无需打开麦克风。

视觉操作、规划、复核和摘要由 GPT-6.1 Terra 通过 Responses API 分次处理，屏幕图像和对话会发给 OpenAI。GPT-Live 的委派事件只计入遥测，防止转写和委派触发重复执行。此实现没有通过 WebRTC 上传视频轨道。音频与视觉请求分别计费。转写和动作都可能有误，保持对手机的观察。

## GPT-Live 直接看手机视频（实验）

```bash
python3 -m pip install -e '.[live-video]'
PHONEDIVE_ENGINE=live-video PYTHON="$(command -v python3)" bash mac/build.sh "$HOME/Desktop/PhoneDive Video.app"
```

使用同一 OpenAI 密钥。启动后先本地投屏。发送文字或点麦克风会通过一条 WebRTC 连接共享手机画面给 GPT-Live 1.2。只有语音模式采集麦克风，返回音频不播放。共享期间按时长计费，答复后仍然保持连接，点 × 停止。切换到麦克风会新建连接。使用前请离开敏感页面，画面遮挡无法保证识别所有隐私信息。

这条实验路径没有 Terra 或其他后台模型。H.264 以每秒 10 帧发送最近一张通过本地检查的图，可能重复，服务端会再采样。Live 的用户转写只用来展示和唤醒输入，操作由模型自己的输出字幕提出。客户端收齐短句后把点按目标解析成可见文字坐标，再检查窗口和手动接管状态。控件重名、图标无文字、字幕断句和转写错误都会导致漏操作或误操作，限低风险测试。请勿用于交易和账号操作。没有把委派事件当成点击，也没有使用官方的结构化工具调用。详见 [WebRTC 视频输入](https://developers.openai.com/api/docs/guides/voice-webrtc) 和 [委派机制](https://developers.openai.com/api/docs/guides/live-delegation)。

# Mandarin voice · 普通话语音操作

Speech recognition is local by default. Select Bailian explicitly to upload audio. The agent still sends the task text and selected phone images to its configured model. The microphone starts only on a button press or shortcut. Escape cancels future work. An already launched app stays open.

```bash
python -m pip install '.[bench,voice]'
phonedive setup
phonedive-voice setup
phonedive-studio --choose-apps
```

首次安装从 [sherpa-onnx 上游](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models)下载普通话 Zipformer 2025-06-30 模型，约 567 MiB，校验 SHA-256 后只提取模型和词表。也可用 `phonedive-voice setup --archive FILE` 离线安装。模型权重单独下载，请查阅[上游模型](https://huggingface.co/yuekai/icefall-asr-multi-zh-hans-zipformer-large)的使用条件。

### 让模型选应用

从支持的安卓桌面运行 `phonedive-studio`，会自动进入本机应用选择页。在应用内直接运行时默认仅使用当前应用，想跨应用可运行 `phonedive-studio --choose-apps`。可以从小米桌面、Launcher3、Pixel Launcher 或一个已打开的公开页面开始。先在本机按名称或包名搜索，勾选 1 到 7 个应用，核对后进入 Studio。当前打开的普通应用也会纳入本次会话。以上三种桌面仅作起点，不允许点图标、滑动或切回桌面。启动时的应用范围固定，重新启动可重新选。此选项与 `--package` 和 `--companion` 互斥。

用“说一句”问“明早去上海的高铁还有票吗”，让模型在候选中选。连续监听时请用“帮我看看”等话头，避免把旁人对话当指令。会话内模型会看到任务、候选名和选取的画面，完整导航还包含候选包名。勾选前的应用清单只在本机展示，但截图可能包含其他图标或通知。提前切换由模型根据语音片段、当前应用和可用名单决定，正式任务可以看画面。未启用提前切换时，Studio 等语音说完再开始。在普通应用内启动且未加参数时仍只允许当前应用。

用 `phonedive apps` 在本机查看可启动的应用名和包名。多台设备时指定 `--serial`。清单只输出到本机终端，建议别把它贴到公开日志。授权哪些应用仍由你指定。多应用 Studio 和独立语音测试遇到未收录的包名，会在录音前通过已校验的 scrcpy 服务查询一次设备名称。启动阶段耗时单独计算。应用名仅用作候选标签，不能授予权限。重名或读不到名称时，Studio 退回包名，独立语音测试可显式传入不同标签。启动前仍会检查实际可用的入口。程序不会按“机票”“电影”等关键词替你挑选应用。

先解锁设备、手动打开指定应用的公开页面，并允许终端或启动器访问 Mac 麦克风。首次等“正在听”再说话。

- 点“说一句”说一句，检测到停顿自动提交，也可点“结束并执行”。按住 Ctrl + 空格说话时，松开才提交。系统输入法占用快捷键时用按钮。最长 60 秒，长停顿可能截断任务。
- Studio 启动时通过 `--package` 和 `--companion` 指定可用范围。多应用任务开始时检查设备启动列表，保留当前应用和可启动的授权应用。可以只说“帮我打开能查附近电影院的软件”，整句提交后由视觉模型根据任务、当前画面和候选列表决定是否切换。模型输出的编号与执行器共用同一份列表。未授权的应用不能启动。
- Studio 在多应用 API 模式下可开启“说完前允许切换 App”。例如从豆瓣说“帮我打开能看附近影院排片的软件”。也可以直接说“帮我查一下今天附近影院都在热映什么电影”。单句和连续对话都会在两次增长的转写中检查是否可以提前询问模型。如果没说“打开”，上一段至少 6 个字符、当前至少 9 个字符。“说一句”不限定开头动词，连续监听仍检查是否在对助手发出请求。如果模型明确返回 W 等待，后续转写在原文上增加至少 3 个字符，允许在本句话内再问一次。若第一次判断还在进行、调用失败或已经切换，不会再发第二次提前判断。模型收到转写、当前应用和本次已授权且有启动入口的候选名，未知名称使用包名。模型可按用途选择，也可等待。当前应用能处理、查询对象不清或多个应用都合适时，提示模型等整句交给视觉流程。若点名[已知应用](../src/phonedive/voice.py)，本地会拒绝不匹配的选择。早期请求不带截图，完整任务走视觉流程。整句到达时，仍在等模型的提前判断会取消，已经开始切换的操作要等前台核验，避免两个执行器同时控制手机。用户改口时，尚未派发的旧选择会取消，已开始的切换先核验前台，再把完整请求和最新画面交给模型。例如“打开猫眼，不对，换成豆瓣，看一周口碑榜”。明确说停止或取消时不会按改口继续。Esc 仅能取消后续动作。
- 点“连续对话”，等“正在听”亮起。试着说“帮我打开猫眼，告诉我正在热映的第一部电影叫什么”，回答后说“再告诉我第二部电影叫什么”。右侧显示每轮任务与结果，最多保留八条，可展开复制。结果不播报。
- 执行中说“停止”或点“打断本轮”，取消后续动作并继续监听。说“结束对话”、点击“结束对话”或按 Esc 关闭麦克风。空闲两分钟、音频断流、验证或任务异常会结束会话。已经发出的触控无法撤回。
- 语音可直接触发任务，勿在有其他人说话、账号或交易页面使用。没有声纹认证。原始音频不写文件，识别后的文字与所需画面按普通任务发给模型。

### 提前启动时处理开屏广告

默认等待广告结束。用 `PHONEDIVE_SKIP_LAUNCH_AD=1 phonedive-studio --choose-apps` 启动并勾选“说完前允许切换 App”后，模型选好应用、切换到目标前台时，Studio 可在本地尝试一次跳过。两次读屏都要有广告标识、第三方应用跳转提示和唯一的角落跳过按钮，剩余 2 至 10 秒，倒计时不能回升。按钮消失、被遮挡或不确定时等待。点击仍需通过前台检查，之后还要重新确认应用内容。这个选项不适用于正常浏览、权限或登录页。独立语音回放仍交给视觉模型决定是否跳过。

### 只让 Flash 提前选应用

默认沿用 OpenAI。要试用更快的语音选应用，先在本机设置 `DEEPSEEK_API_KEY`，保留完整任务所需的 OpenAI 密钥，再运行以下命令。

```bash
PHONEDIVE_LAUNCH_MODEL=deepseek-flash phonedive-studio --choose-apps
```

选择 API 模式，勾选“说完前允许切换 App”。这一步把语音转写片段、当前应用名和已授权且实际可启动的候选名称发给 DeepSeek，缺少名称时使用包名。它不接收音频和截图。Flash 按候选原名选应用或等待，重名时不提前打开，整句交给原有视觉模型处理。提前判断出错或未配置 DeepSeek 密钥时跳过提前切换。这个选项不替换后续的快慢轨，独立语音测试的 Flash 桌面看图流程也不受影响。

## 可选百炼流式语音

设置环境变量 `DASHSCOPE_API_KEY`（中国内地），不要把密钥提交到仓库。以下两种方式都会实时上传音频到阿里云百炼，按服务端计费。Studio 启动时会标明云端转写。无需下载离线权重。

```bash
# Silent 1× replay of mono 16 kHz signed PCM16 WAV. Prints private transcripts.
phonedive-voice bailian-stream --wav sample.wav
PHONEDIVE_ASR=bailian phonedive-studio --package com.douban.frodo --companion com.sankuai.movie
```

使用 [DashScope 双工协议](https://help.aliyun.com/zh/model-studio/qwen-audio-asr-streaming-client-events) 和 qwen-audio-3.0-asr-flash-streaming。按 40 ms 发音频，按语句 ID 替换临时转写，不把修订当新词。WAV 和按住说话合并所有句子，等待服务端结束后提交一次。连续对话按云端断句分轮，长指令请用按住说话。断线不提交未完成草稿。云端模式下连续对话也会发送静音和背景声，请在私密环境使用。

## 本地连续对话如何分轮

麦克风输入为 16 kHz 单声道，按 40 毫秒分块。本地自适应能量检测保留约 320 毫秒预录，持续发声约 120 毫秒开启一句，静音约 640 毫秒或持续平稳噪声可结束一句。每句单独创建流式识别状态。检测到停止词时可用中间转写打断。新请求会先取消旧任务并等待它释放手机。默认只提交完整转写，识别“请”“帮我”“打开”等开头和有上下文的追问。提问意图判断采用中文规则，有漏判和误触风险。复杂长句可改用按住说话。

连续对话在追问时保留本次会话的完整问答，作为不可信背景。打断的任务标为未完成，旧提议不得执行。明确打开其他应用时独立开始。当前画面和当轮问题优先。结束对话会释放本地会话历史，屏幕上的结果保留至下一次开始对话或关窗。Studio 在充电时请求 scrcpy 临时保亮，关窗后恢复。请勿让解锁设备无人看管。

## 与 Freefall 的关系

[Freefall 的连续语音](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/audio/voice.py)在说话时检查片段，请决策器判断是否对助手说话、请求是否完整。[CLI](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/cli.py)可从片段启动并收取最终转写。[按住说话](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/audio/early.py)可在短暂停顿预转写，续说后丢弃早期结果。PhoneDive 自行实现本地增量识别，提前动作范围缩到切换已获准应用。与 [Skydive 的原生音视频输入](https://openai.com/index/meet-skydive/)有架构差异。

Freefall 普通模型路径用[能量检测](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/audio/vad.py)分句，默认约 500 毫秒静音收尾。说话中约每秒检查一次片段，满足分词数和意图阈值可提前触发一次，最终转写补充要求。另有[实时模型接口](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/live/agent.py)。这里用普通视觉模型处理已确定的任务，本地语音模块独立监听。

## 连续对话验收

小米真机、猫眼和豆瓣，使用本地 Chrome 窗口和直连 OpenAI API。测试发生在扩展慢轨摘要之前。合成普通话按实时速度输入麦克风数据接口，仅替换音频来源。三轮在同一会话完成，下表从开始送音计到结果进入显示队列，包含说话和核验。计时器只测从提交文字任务起的耗时。另查窗口内容和手机页面。

| 话轮 | 起点到结果 | 提交到结果 | 检查 |
|---|---:|---:|---|
| 从豆瓣切到猫眼，问热映第一部 | 16.94 秒 | 11.47 秒 | 首项《复仇者联盟5》 |
| 追问第二部 | 32.95 秒 | 29.75 秒 | 《五月天 5525 大电影：昨日重现》，列表文字截断，另用同页界面树核对全名 |
| 回到第一部查片长与导演 | 26.48 秒 | 19.01 秒 | 详情 151 分钟，演职员页安东尼·罗素和乔·罗素 |
| 结束对话 | 1.62 秒 | — | 停止监听，三轮结果仍可查看 |

这是一组成功回放。调试期间遇到短任务预留收尾时间过长、自动熄屏、切页短暂无焦点导致中止，修复后重跑。另一次经 Fireball 实体麦克风的合成语音测试，读屏中听到“停止”后约 1.12 秒报告取消，重新提问后正确显示片名，再关闭会话。没有对真人口音、电视背景声或竞品速度做结论。实际遇到过“片长是多少分钟”被识别成“片尝试多少分钟”。

静默复测可在安装语音模型和 Chrome 后执行以下命令。测试直接写临时 WAV 并注入软件，不打开麦克风、不外放，不访问手机或付费 API。它验证本地分句、识别、打断、上下文和窗口显示，手机执行器使用替身。

```bash
PHONEDIVE_TEST_VOICE_WINDOW=1 python -m unittest discover -s tests -p test_voice_window.py
```

## 早期单句验证记录

- 在 Freefall 67d3757 上运行 test_voice_e2e、test_voice_partial_cancel、test_early_stt、test_planner_repeats 四个上游测试文件，92 项通过。其离线测试使用预录转写及替身。没有据此推算两者语音速度差。
- 在本地试了三款流式模型，选定的中文模型在八句 macOS Tingting 合成语音探针中仍有携程、杭州等识别错误。用 `phonedive-voice check --wav FILE` 可对单声道、16 kHz、PCM16 WAV 检查转写，不操作手机。输出秒数是音频位置。
- 真实小米手机，使用合成音频替代麦克风。第一次屏幕熄灭，未切换。重跑“帮我打开猫眼，查一下明天晚上的电影”，3.27 秒发起切换流程，5.56 秒音频输入结束，6.76 秒检查到猫眼前台。下游电影查询用前台断言替代，未验收排片结果。核对截图发现是开屏广告，随后增加广告等待和超时。另一次“帮我打开豆瓣”4.67 秒确认目标前台，截图可见榜单。数字取自增加广告判定前，包含回放调度，已预载模型。
- Chrome 中实测点击、按住、松开、Esc 及转写显示，自动化用例另覆核改口、等待和重复动作保护。未在真实麦克风和噪声下对比识别率或端到端延迟。
- 加入开屏等待后，猫眼曾在切换中短暂无焦点，程序停止，没有误报成功。改成在 12 秒窗口内只等待短暂无焦点、保持对陌生窗口的拦截。复测“帮我打开豆瓣”4.14 秒、“帮我打开猫眼”4.73 秒，核对截图分别为电影榜和热映页。复测时 App 已启动过，不能据此估计冷启动广告耗时。

## Experimental single-request benchmark

`python -m phonedive.speech_run` is a separate Mac benchmark entry point. It streams a single WAV in real time to Bailian, including silence. Two DeepSeek Flash clients handle Android control and concurrent planning. Set `DASHSCOPE_API_KEY` and `DEEPSEEK_API_KEY` privately. With `--terra`, planning uses the configured OpenAI API instead. Visual providers receive screenshots, recognized speech and selected screen text. Use only a device and account you control, with a non-sensitive home screen. The selected icon can be on another launcher page. There is no audio playback.

```bash
python -m phonedive.speech_run --serial "$SERIAL" --home "$LAUNCHER" \
  --app com.sankuai.movie --app com.douban.frodo --wav request.wav --out "$PRIVATE_NEW_DIRECTORY"
```

Repeat `--app` to grant a choice of apps. Run `phonedive apps` locally to find a package. Android labels are resolved before recording for packages outside the [built-in list](../src/phonedive/voice.py). You can also label an unknown package as `--app org.example.calendar=日历` with a unique short label without spaces. Confirm that the package belongs to the intended app. Avoid sensitive apps. The local launcher query filters these grants. The model sees the current screen and the names of allowed, launchable candidates. Other icons may still appear in the screenshot. It may choose an app from the request alone, or wait for clarification. Only a single authorized launch is available per request. The current speech benchmark has a 120-second timeout.

The output contains private recordings and transcripts. Never check it into git. This is an experimental visual agent. The prompts include movie and shopping guidance, without fixed coordinates or a predefined product list. It is not a general safety boundary. Leave basket mode off for read-only trials. The optional Meituan supermarket adapter requires a single allowed app and an explicit `--cart N` cap. It can change a real basket. It checks the latest spoken request, search field, product label, button and confirmation toast. A toast does not establish final quantity or price. Basket state is not persisted across runs. Do not rerun on an uncleared basket. The adapter has only been tested on saved frames so far. No payment or checkout is supported.

### 单次语音任务的上下文

从桌面开始，快轨追加每次决策用到的语音全文、可用画面、模型提议和后续执行回执。连续两次画面相同，后一次只追加沿用提示。未派发新动作时，还可在同一窗口、遮挡范围和数值识别结果一致时容忍轻微编码噪声。旧图可核对事实，坐标必须在当前页面重新确认。W 表示等待，F 表示请求慢轨核验。两者都保留之前的消息。语音识别每次更新都会唤醒等待方，未发送的多次增量合并为最新全文。快轨在下一次决策读取，慢轨在下一次规划或终审读取。普通补充允许已在进行的只读浏览继续，明确停止、切换目标或购物写入仍需复核。

慢轨沿用同一套系统提示，依次追加观察、提议和回执。规划、终审和继续查证通过消息末尾的模式切换。慢轨在推理期间新来的记录会跟随下一次更新。取消规划时，已经送出的证据留在历史中，不插入虚构的助手回复。只在同一任务内共享这些记录。详见[双轨历史边界](planning.md)。


### 历史传输与本地复算

`speech_run` 在本地保留追加的原始记录。向模型发送时，按图片数据 URL 长度分段控制请求大小。新图保持原分辨率和 JPEG 质量 89，只优化熵编码。快轨未裁切部分超过 114 万字节时，保留最近三张、整批新图、操作规则、旧回执和切点前的语音。慢轨超过 152 万字节时保留最近五张与整批新图，老图使用后台重编码的原分辨率 JPEG。压缩失败、未就绪或体积未减小时沿用原图。跨段可能降低提示缓存命中率。设置 `PHONEDIVE_VOICE_HISTORY=append` 可对照全历史发送。

用 `python bench/live/voice_latency.py --help` 查看本地日志统计方法。分别比较转写更新、模型请求、动作实际派发和最终交付。操作间隔可能包含等待语音或页面加载，不能单凭动作数量判定答对。


`python bench/live/voice_latency.py --timeline path/to/trace.jsonl` 输出相邻派发间的等待、拒绝和请求次数。快轨、慢轨分别统计首段与完整返回耗时，前 15 秒、60 秒后的样本数和缓存读取占比。派发包含未达到预期效果的动作。不要把相邻派发时间当成应用响应时间或任务完成率。

可用 `PHONEDIVE_VOICE_HISTORY=anchors` 试验慢轨背景规划的图片选择。超过 13 张图后保留最初两张应用内画面、前两次与最近五次点击或返回前的画面、最近五张和本次新增图，保留文本和回执。仅用于只读语音评测。终审重新带上所有图片，早期图仍用归档质量。这个模式可能降低前缀命中率并增加终审开销，默认的 `archive` 模式仍传输所有慢轨图片。启用前请在相同语音和设备上对照整题完成度、未缓存输入和最终交付延迟。

使用 `--timeline` 时，`delivery` 单列语音终稿至首次终审、两次终审之间的全部工作和最后一次终审至交付。缺少交付事件时不会推算交付时间。还会输出 `actor.breakdown` 与 `planner.breakdown`。以转写服务就绪为起点，每 20 秒按请求发起时刻分组。选应用和终审分别列出，不混入应用内快轨和后台慢轨。每组仅含有首段和用量回执的 Flash 请求，P90 取排序后的第 ⌈0.9 × 样本数⌉ 个。窗口切换与未切换分组根据历史图归档边界是否移动判断，切换和缓存未命中不等价。小样本的 P90 可能就是最大值。

`PHONEDIVE_VOICE_HISTORY=prefix` 用于只读语音任务的慢轨对照。每张图第一次送到慢轨时固定编码，最新画面保持原质量，之前已经在后台压缩好的图采用归档质量。之后的规划与终审一直沿用第一次发送的版本，包含取消请求中已发出的证据。快轨不变。该策略不会丢弃历史图片，可能增加累计上传量。若需精读之前出现过的小字或细节，建议保留默认模式对照。缓存读取比例上升并不保证交付更快。

在独立的 `speech_run` 双 Flash 只读任务中，`PHONEDIVE_VOICE_HISTORY=webp` 可以对照另一种固定前缀策略。后台把已遮挡的图片按原分辨率编码为 WebP，质量 65。首次送入背景规划时，如果已经编码好且体积更小就使用新版本，包括最新画面。尚未就绪、编码失败或无压缩收益时保留原图，不等待。首次出现在终审中的最新画面保留原质量。已经发出的图不换版，快轨不受影响。`voice_context.webp_images` 记录每次实际发送的 WebP 张数。仅用于支持 WebP 的服务，购物车模式和 Terra 慢轨回退到默认分段归档。更小的上传量未必能加快每轮推理，需复核小字、价格及交付时间。

只读任务中，如果快轨在等待或请求核验后再次等待（W→W 或 F→W），并且语音在最后一次等待期间结束，只多了“告诉我”等不改变要求的结尾，会直接提交完整语音和观测给慢轨核验。慢轨仍可要求继续操作。不会对新条件、购物任务或尚未完成的补查走这条路径。

### 可选的截断标题补全实验

独立只读语音回放设置 `PHONEDIVE_VOICE_TITLES=1` 后，会在说话期间发现带省略号的长标题时尝试后台读取 Android 控件。每次任务最多三次，默认关闭。仅限你允许发送完整标题的公开页面。控件可能含屏幕未显示的后缀，过滤无法保证消除所有隐私。不要用于个人消息或账号页。

新观测仍在同一应用和窗口、期间没有尝试操作、标题前缀及位置仍匹配时，慢轨才会看到匹配的全名。原始树不进入模型，快轨不等待读取，终审也不等。真机读树可耗时数秒并干扰其他操作，快速切页时经常拿不到有效结果。购物任务禁用此实验。

`PHONEDIVE_VOICE_HISTORY=batch` 在 WebP 只读实验上减少同批重复语音。每批慢轨请求保留最新全文，普通观察中的逐字前缀改为时间、步骤、听到的字数和图片引用。被 ASR 改写的旧语音、图片、操作提议、执行回执和本地原文都保留。以前请求的前缀不会随新语音重写。快轨不变，`planner_speech_refs.count` 只计本批用短引用代替的次数。真实数据上的准确率与两分钟内延迟仍待验证，默认关闭。

### 快慢轨分开编码

独立语音回放可设置 `PHONEDIVE_VOICE_HISTORY=split`。限双 Flash 只读实验。对应用内的新画面做完遮挡，再从同一份像素生成两种原分辨率图像。快轨使用质量 90 的 WebP，若大于原 JPEG 则沿用 JPEG。快轨仍按原 JPEG 长度划分历史窗口，避免压缩后额外塞进更多旧图。慢轨在后台独立编码质量 65 的 WebP，首次使用时仍未就绪就固定使用清晰版。已提交过的图片不会被后台编码结果替换，终审保留完整的图片序列。

桌面选择、购物和 Terra 规划不使用这套双编码。默认仍是 `archive`。WebP 有损且新图编码会增加本地耗时。请分开比较传输字节、实际模型首段、操作间隔和整题完成度。文件变小不代表视觉 token 同比例减少。

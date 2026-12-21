# PhoneDive · 让普通视觉模型连续操作 Android 真机

**三项真机任务，平均 300.57 秒 → 82.97 秒。两边均通过 194 项核验。**

[English](README.md) · [快速上手](#phonedive-studio-实时控制台) · [技术拆解](docs/skydive.md) · [真机时间轴](docs/dual-track.md) · [实验复现](bench/live/README.md)

说一句“今晚想连看两部电影，帮我排到十一点前”，在电脑上看着手机翻榜单、核对详情、算散场时间。PhoneDive 受 Skydive 和 Freefall 启发，用普通多模态 API、USB 视频流和 Android 原生触控实现连续视觉交互。独立 MIT 项目，Alpha 阶段，首发面向 macOS 和 Android。请在有人监督的公开页面使用。

## 01 · 比传统 Codex Agent 快多少

同一台小米 Android 15，同为 GPT-6.1 Terra。从准备好的 App 列表提交任务，计到最终答案，包括看图、推理、操作、等待与纠错。

|真实任务|传统 Codex CLI 会话|PhoneDive|提速|双方各自通过|
|---|---:|---:|---:|---:|
|[八部电影选片排期](docs/movies-fixed.svg)|337.23 秒|89.17 秒|3.78×|52/52|
|[十二班高铁选会程](docs/conference-timeline.svg)|265.66 秒|68.76 秒|3.86×|78/78|
|[十本书配对采购](docs/reading-timeline.svg)|298.81 秒|90.98 秒|3.28×|64/64|
|**平均用时**|**300.57 秒**|**82.97 秒**|**3.62×**|**合计 194/194**|

三题都落在 3–5 倍目标区间，实测 **3.28–3.86 倍**，总用时减少 72.4%。两款 App，每题一组配对，服务入口不同。只代表这三组历史运行，未复测本次新增语音及防重复功能的速度。开发期另有失败，整体成功率仍待验证。[验收与失败记录](docs/live-results.md) · [离线复算](bench/live/fixed-pairs-events.json) `python bench/live/recheck.py fixed-pairs`

## 02 · 桌面控制手机与 Mobile Native

桌面产品可通过模拟器窗口或真机投屏操作手机。下面把待测的模拟器组合和已有真机数据分栏。真机速度取同一豆瓣榜单前三名选两片并排期，列成功均时和严格通过次数。Freefall 和 Linger 用上游控制循环接同一套 Android 接口。

|方案|安卓模拟器原版端到端|小米真机同题速度|成本与传输证据|
|---|---|---|---|
|[Skydive](https://openai.com/index/meet-skydive/) + 模拟器|待测|未跑此题|产品额度，缺同题用量|
|[Freefall](https://github.com/walidboulanouar/freefall) + 模拟器|待测|移植版 29.13 秒 · 2/2|ff3 有 13 次模型请求，缺账单|
|[Linger-Skydive](https://github.com/simplexai-labs/linger-skydive) + 模拟器|待测|移植版 28.98 秒 · 1/2|lg3 有 14 次模型请求，缺账单|
|**PhoneDive · 原生 Android**|直接连接真机|**19.47 秒 · 2/2**|r2 有 5 次导航首字和 1 次多图复核，缺完整账单|

同一 Terra 模型。不同的提示、历史图、复核和重试会改变成本。首次输出次数不能替代账单。另一组四题 Studio 测试按已收回执估算合计约 **$0.128**，含规划和复核，部分取消请求缺回执。[逐轮记录与难题失败](bench/live/phone-compare/README.md) · [用量口径与成本复测](docs/measurement.md)

**为什么直接接手机？** 当桌面方案按整屏截图时，窗口边框和其他区域会占用像素，整图等比缩小还会让手机小字更难读。我们取 11 张 576×1280 真机帧，保持手机内容大小相同，对照 2048×1280 纯色桌面，手机内容占比从 28.1% 提高到 100%，JPEG 字节少了 **21.65%**。仅截取手机窗口也能减少这部分冗余。是否降低同模型总费用，还取决于图像计费、缓存和任务轮数。

## 项目亮点

1. **Mobile Native**。直接读 USB 视频，长边上限 1280，保留竖屏比例，模型图使用 JPEG 89。模型用 `T x y;` 点击、`N;` 翻到下一段、`P;` 回看，驱动控制拖动距离和抬手节奏。公开列表可预留下一项，返回后重新匹配位置。
2. **连续视觉交互**。边操作边观察，边核验边预读。模型流出完整短指令就能交给执行器。普通请求按轮推理，只有选中的帧进入模型。影院实测 4.15 秒发出下一请求，5.33 秒收到首字，6.13 秒才完成上一轮输入回读。
3. **快慢双轨**。Terra 看图决定下一步。低频规划器检查进度、遗漏的条件和证据，只有仍有效的建议才能进入后续轮次。默认同模型，API 模式可用 `PHONEDIVE_PLANNER_MODEL` 单独指定支持 low 推理的模型。
4. **跨轮防重**。仅一个执行器能操作手机。画面缺乏进展时拦截重复翻页、相邻坐标重复点击、重复输入和返回。等待不会解除保护。再犯则停止，避免在旧画面上连续操作。小变化也可能被保守拦截。
5. **本地流式语音**。按住说话或点击后自动断句。可选提前切换到已授权 App，完整指令确认后才执行查询。支持 Esc 取消后续动作。[安装与测试边界](docs/voice.md)

![影院查询的实测重叠时间轴](docs/dual-track.svg)

## PhoneDive Studio 实时控制台

如需中文语音，在启动前执行 `python -m pip install ".[bench,voice]"` 和 `phonedive-voice setup`。[语音模式与安装说明](docs/voice.md)

在 Mac 上安装 Chrome、Swift、ADB 和 Python 3.12。用 USB 连接已授权的 Android 手机，手动打开目标应用的公开页面。先按本地流程独占设备，关闭其他投屏控制器。下面用豆瓣作例子，单台设备可以省略 --serial 参数。

```bash
python -m pip install '.[bench]'
phonedive setup
phonedive-studio --package com.douban.frodo
```

左侧仅显示视频，右侧输入文字任务，查看动作进度、用时与结果。⌘ Enter 开始，Esc 停止后续动作。已送出的操作不能撤销。没有网页服务端口和鼠标控制，界面使用本机独立 Chrome 窗口。关闭窗口或空闲 20 分钟自动断开。切到别的应用或识别到登录窗口时预览暂停。应用内嵌的私密区域无法保证全部识别，请只用于可公开的内容。

跨应用查询可从猫眼公开热映榜开始，运行 `phonedive-studio --package com.sankuai.movie --companion com.autonavi.minimap`。仅允许这两个应用，切换后重新检查前台。省略第二个包名时仍限单个应用。

设置 OPENAI_API_KEY 后可选 Terra API 流式模式。已登录的 Codex CLI 可以作为备用模式，每轮单独启动进程并等待完整输出，延迟和计费方式不同。两种模式都会将任务和所需画面发送给模型。API 模式的加强核验只给最后的多图分析增加推理，CLI 模式会提高每轮推理强度。请监督操作，勿用于付款、账户变更或其他敏感任务。

## 在自己的应用里跑一次任务

macOS 需 Swift 编译器、Python 3.12、ADB 和已授权的测试手机。先手动打开目标应用的公开页面，把包名放入环境变量 PKG，通过环境变量 OPENAI_API_KEY 提供密钥。下例为云端真机操作，会产生费用。不要在敏感账号上无人值守运行。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
phonedive setup
phonedive doctor
phonedive-agent --package "$PKG" --cloud --apply --record --review --synthesize --resume-list --refresh-idle --steps 110 '比较当前列表里三项不同商品的价格与条件，打开详情核实，给出最低价和不确定项。只浏览。'
```

示例沿用读书和高铁长任务的选项。默认以 GPT-6.1 Terra 看图，云端开启 HTTP/2 协商，翻页默认使用 ADB。--synthesize 让复核请求同时整理最终答复。--resume-list 允许模型预留同屏下一个独立目标，执行前仍须识别原列表和位置。仅在明确只读的公开列表使用。--review 在给出完成答复时发起单独的云端检查，传入原任务、笔记、候选答案和最多 16 张已观察的画面，计入耗时和费用。它不能替代独立验收。模型选择动作和查询内容，程序没有内置商品路线。多设备时给 doctor 与 phonedive-agent 传入 --serial。--refresh-idle 只在帧过旧时请求 scrcpy 刷新视频，失败回退独立截图。--steps 限制动作数，观察最多为该值的两倍加一。应用可能保存浏览和搜索历史，录屏也可能包含个人信息。下文的 phonedive run 是早期受限演示入口。

## 先跑一次过期动作实验

在源码目录使用 Python 3.12。以下演示使用合成画面和脚本决策，不需要手机、密钥或模型。第二次运行会在点击前换页。查看 discard 事件，确认旧点击未执行。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
phonedive demo
phonedive demo --interrupt --trace demo.jsonl
phonedive replay demo.jsonl
```

## 用自己的手机

安装 [Android 平台工具](https://developer.android.com/tools/releases/platform-tools)，确保 adb 在 PATH 内。在手机上开启 USB 调试，授权电脑并保持解锁。关闭其他控制程序。多台设备时给每条设备命令指定 --serial。以下 adb 示例假设只有一台设备。

```bash
phonedive setup
phonedive doctor
adb shell am start -a android.settings.LICENSE
```

setup 会下载并校验 scrcpy 5.0.1 官方服务端。doctor 检查文件和 ADB 授权。部分厂商系统会另外限制模拟触摸。确认已打开公开许可列表，等待加载弹窗消失。

### 本地找文字

Apple Silicon 上用 MLX，首次会下载约 1.7 GB 权重。下载后可用 --weights 指向本地模型目录，设置 HF_HUB_OFFLINE=1。默认只预览，加 --apply 才会滑动。

```bash
python -m pip install '.[mlx]'
phonedive find 'Android IMS' --package com.android.htmlviewer
phonedive find 'Android IMS' --package com.android.htmlviewer --apply --steps 3 --trace find.jsonl
phonedive replay find.jsonl
```

也可以换成其他公开列表的包名和目标词。模型只能建议向下滚动或停下，命中后请核对屏幕。机型不同，许可页包名和条目可能不同。不要在有敏感数据或滑动会触发业务操作的页面试用。

### 云端执行完整文字任务

先通过环境变量配置 OPENAI_API_KEY，默认使用 gpt-6.1-terra。云端模式目前只放行指定的系统许可查看器。即使预览也会产生 API 请求和费用，发送选中的 JPEG、任务和操作历史。系统栏遮盖无法去除所有隐私信息。

```bash
phonedive run --cloud --apply '找到 Android IMS，点击链接，读取 used by 下的两个文件名。'
```

按 Ctrl+C 中止。程序不自动重发结果不明的动作。轨迹只记录耗时、指令类型和变化区域，不保存截图或模型正文。请给每次轨迹指定新文件。此版本未开放任意应用点击、登录、文字输入、下单或支付。详见[实测、故障与设计来源](docs/design.md)。

## 通用 Agent 实验版

在 macOS 上安装 Swift 编译器。先把目标应用置于前台，明确指定包名。下例只允许翻页和等待。手机涉及共享租约时仍须先取得外部租约。选择一条命令运行。

```bash
phonedive-agent --package com.android.htmlviewer --apply --scroll-only --local --model "$MODEL" '翻一页，读出一个库名和版本'
phonedive-agent --package com.android.htmlviewer --apply --scroll-only --cloud '翻一页，读出一个库名和版本'
```

本地模式需先启动[本机模型服务](docs/skydive.md)。云端使用环境变量 OPENAI_API_KEY，默认 gpt-6.1-terra。选中的画面、任务和历史会发到 OpenAI 并产生费用。默认 duplex 持续解码，模型等待时检查变化，完整指令就绪即进入执行检查。video 每轮从视频取一张图，只允许一条指令。base 每轮重新抓 PNG，安全核验仍用视频。三者共用动作和安全检查。N 和 P 分别为下页和上页，手指减速并停留后释放，位移依应用而异。

去掉 --scroll-only 后允许点击、返回和替换已聚焦的顶部搜索框内容。英文、数字、空格和连字符优先使用系统文本输入，其他文字会替换剪贴板。程序对顶部区域进行内容回读，无法确认则停止。仅在有人监看的专用设备上试验，勿用于敏感页面。文字拦截会漏判，无法保证只读。Ctrl+C 停止。--record 开启私有录屏，系统栏遮挡无法去除全部个人信息。轨迹和回答默认保存在 ~/.phonedive/runs。--action-budget 可单独限制操作次数，达到上限或翻页无明显变化时最多取最近六张不同观察进行总结。REPORT 退出码 3 表示待核对，X 退出码 2 表示受阻。模型给出 F 仍须外部验收。


### 连续观察和回退

模型可以发出 B2 请求。在连续两次进入新窗口后，先返回一层，重新采集并独立检查安全提示。只有窗口身份和先前画面吻合，才会尝试第二次返回。页面主体一致、只有底部抽屉局部移动时允许复核通过，规则不用于点击或输入。每次返回均单独计入动作预算。单次返回、翻页和双层返回可以在模型传输笔记时开始执行。X 停止信号优先于排队动作和过期判断。

云端可选 --review 会让另一个只读请求核对候选答案、笔记和最多 16 张已观察的画面。它会再次上传这些画面并增加费用。复核提示只作为下一次观察的参考，不能调用设备。真实录屏验收仍可能发现遗漏。详见[豆瓣和携程实验记录](docs/live-results.md)。

试验性选项 --review --synthesize 让操作模型专注于读屏取证，再由同型号的独立只读请求完成核算与写作。只有收到最终答案才算交付。授权范围和外部验收标准保持不变，详细用法见[评测说明](bench/live/README.md)。

若首段输出常有长延迟，可选 --hedge-after 2.6，默认关闭。只有等满指定秒数仍未收到首段，才会再发送一次同样的云端推理请求。每轮只消费一条流，不重复执行手机动作。额外请求会增加成本，服务端可能仍向已取消的请求计费。


在可安全浏览的静态列表上，可与 --review --synthesize 一起试用 --resume-list。模型最多预留三个同页目标，最后一个可为翻页。返回后重验窗口、列表和目标，任何冲突都撤销预留。详见[使用边界](bench/live/README.md)。

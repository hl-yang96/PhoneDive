# PhoneDive · 让普通视觉模型连续操作 Android

**一条指令，实时看手机怎么做。** 在 Mac 上输入文字或说一句普通话，左侧是手机画面，右侧是任务进度和最终答案。受 Skydive 和 Freefall 启发的独立开源项目。MIT · Alpha · 仅限有人监督的公开查询。

[English](README.md) · [上手](#phonedive-studio-实时控制台) · [评测协议](bench/life/README.md) · [设计记录](docs/skydive.md)

![PhoneDive 实时控制台，左侧 Android 模拟器，右侧任务输入、进度和结果](docs/studio-android.png)

### 01 · 传统 Codex 与 PhoneDive

|端到端任务|传统 Codex|PhoneDive|同题提速|
|---|---|---|---|
|周二约会，双起点、复联 5、晚餐、末班车|1200.0s 未通过|180.3s 未通过 / 219.9s 未通过|—|
|赛里木湖跨年，两种请假方案、航班、住宿与雪天预案|待验收|383.0s 未通过|—|
|豆浆机，社区口碑、噪音、三款型号与购物车|待验收|待验收|—|

### 02 · 桌面与手机控制器

|控制器|接入方式|通过题数|截至停止用时|成本（已回执 token）|
|---|---|---|---|---|
|[Skydive](https://openai.com/index/meet-skydive/)|Mac 投屏|—|—|订阅用量待核|
|[Freefall](https://github.com/walidboulanouar/freefall)|Android 移植|0/2 已测题|约会 5.2s / 22.6s<br>旅行 16.9s / 16.6s|约会 13,693 / 70,061<br>旅行 55,502 / 55,948|
|[Linger-Skydive](https://github.com/simplexai-labs/linger-skydive)|Android 移植|0/1 已测题|约会 65.3s / 254.5s|约会 259,683 / 1,112,998|
|PhoneDive|原生 Android|0/2 已测题|约会 180.3s / 219.9s<br>旅行 383.0s|约会 ≥765,467 / ≥908,025<br>旅行 ≥1,496,437|

[逐轮证据与缺项](bench/life/runs.json) · 2026-12-21 北京时间，开发试跑。耗时含失败停止，斜线按运行顺序分隔。仅双方通过才计算加速比，3–5 倍为目标。成本列为有回执的输入与输出 token 合计，包含缓存，≥ 表示部分回执缺失。订阅费用未知。移植试验共用真机帧，Skydive 单独使用 Mac 投屏。

测试中。破折号表示数据尚不可用。整屏截桌面会占用手机内容以外的像素，直接取手机帧可以避免这部分传输。只截手机窗口也能降低开销。模型总费用要结合历史图片、重试、缓存与用量回执判断。

## 项目亮点

1. **Mobile Native**。直接读 USB 视频，长边上限 1280，保留竖屏比例，模型图使用 JPEG 89。模型用 `T x y;` 点击、`N;` 翻到下一段、`P;` 回看，驱动控制拖动距离和抬手节奏。公开列表可预留下一项，返回后重新匹配位置。
2. **连续视觉交互**。边操作边观察，边核验边预读。模型流出完整短指令就能交给执行器。普通请求按轮推理，只有选中的帧进入模型。执行前再检查窗口和画面。
3. **快慢双轨**。Terra 看图决定下一步。低频规划器检查进度、遗漏的条件和证据，只有仍有效的建议才能进入后续轮次。长任务会保留前期摘录，防重复触发停止时单列未核验内容。默认同模型，API 模式可用 `PHONEDIVE_PLANNER_MODEL` 单独指定支持 low 推理的模型。
4. **跨轮防重**。仅一个执行器能操作手机。画面缺乏进展时拦截重复翻页、相邻坐标重复点击、重复输入和返回。等待不会解除保护。再犯则停止，避免在旧画面上连续操作。小变化也可能被保守拦截。
5. **本地流式语音**。按住说话或点击后自动断句。可选提前切换到已授权 App，完整指令确认后才执行查询。支持 Esc 取消后续动作。[安装与测试边界](docs/voice.md)



## PhoneDive Studio 实时控制台

在 Mac 安装 Python 3.12、Chrome、Swift 命令行工具和 Android Platform Tools。启动 Android 模拟器或连接已授权 USB 真机，打开公开页面，保持解锁。使用已登录 Codex 的流式模式或设置 OPENAI_API_KEY。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install '.[bench]'
phonedive-studio
```
单台设备自动识别前台，多台指定 `--serial`。允许跨应用时重复传入 `--companion 包名`。首次自动下载并校验 scrcpy 服务端。

如需中文语音，在启动前执行 `python -m pip install ".[bench,voice]"` 和 `phonedive-voice setup`。[语音模式与安装说明](docs/voice.md)

**第一次运行**可先打开系统时钟，再运行上面的启动命令。若左侧显示时钟，视频链路已接通。右侧选择已配置的模型后，可输入“现在是几点？只读取画面”。如需固定 App，使用 `phonedive-studio --package com.douban.frodo` 并先手动打开豆瓣。在模拟器和真机同时连接时，先用 `adb devices` 查设备名，再加 `--serial 设备名`。如使用自定义 Android SDK 目录，请把 ANDROID_HOME 指向 SDK。如自行指定了 ANDROID_USER_HOME，还需把 ANDROID_AVD_HOME 指向该目录下的 avd 文件夹，让模拟器找到设备。

左侧仅显示视频，右侧输入文字任务，查看动作进度、用时与结果。⌘ Enter 开始，Esc 停止后续动作。已送出的操作不能撤销。没有网页服务端口和鼠标控制，界面使用本机独立 Chrome 窗口。关闭窗口或空闲 20 分钟自动断开。切到别的应用或识别到登录窗口时预览暂停。应用内嵌的私密区域无法保证全部识别，请只用于可公开的内容。

跨应用查询可从猫眼公开热映榜开始，运行 `phonedive-studio --package com.sankuai.movie --companion com.autonavi.minimap`。仅允许这两个应用，切换后重新检查前台。省略第二个包名时仍限单个应用。

设置 OPENAI_API_KEY 后可选 Terra API 流式模式。已登录的 Codex CLI 可以用实验性流式接入（本地 app-server，验证版本 0.179.0-alpha.5.1），也可以用逐轮模式，每轮单独启动进程并等待完整输出。三种模式都会将任务和所需画面发送给模型。API 模式的加强核验只给最后的多图分析增加推理，CLI 模式会提高每轮推理强度。请监督操作，勿用于付款、账户变更或其他敏感任务。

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

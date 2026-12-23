# 真实环境评测

只在有权使用的设备、当前账号和指定应用中操作。每次运行使用独立私有目录，原始截图、输入、视频和 Codex 日志都可能含有隐私信息。不要提交原始运行目录。

## 真实游戏

从源码目录运行 `python -m pip install ".[bench]"`，另需 Chrome 和 Codex CLI。使用真实的 [2048 网站](https://play2048.co/)，不读取网页数据，也没有内置游戏策略。每次新建隔离的移动浏览器会话，退出时关闭整个会话。两边都可以一次发最多八次滑动。原站随机出块，不能锁定种子。

```sh
# 两侧可传同一个 --goal 256 或 --goal 512
python bench/live/game.py codex "$PRIVATE/base"
python bench/live/game.py stream "$PRIVATE/stream"
python bench/live/compare_video.py "$PRIVATE/base" "$PRIVATE/stream" "$PRIVATE/compare.mp4"
```

收到任务后开始计时，直到回答返回。检查最后一帧的分数和最大块。核对起始页是否开新局且教程已关闭，核对 trace 中的 reset。每轮保留失败，不按是否好看筛选样本。录像取浏览器实际输出帧，按接收时间重采样为 15 fps。播放速度 1 倍，较早完成的一边定格。

## USB 真机复位

先领取共享设备租约，核对当前屏幕、登录账号与应用，再由操作者分别审阅启动页、搜索历史和筛选页。在私有目录为每个页面准备独立的清单。account 用本次账号代号，history 按画面顺序记原词，filters 记城市、商圈、日期、排序、人数、舱位、单程或往返、筛选标签和滚动位置等实际可见状态。after 阶段另附 entered 数组，仅列本轮确实输入的词。不要在清单中保存凭据。每次检查前都要回到对应页面。

```sh
STATE="$PRIVATE/trial01/state"
SERIES="$PRIVATE/task01"
PAGE="$STATE/start"
# 对每个页面分别采集。最后一个采集 start，3 分钟内开跑
python -m phonedive.reset before "$PAGE" --serial "$SERIAL" --package "$PKG" --manifest "$PRIVATE/before.json"
python bench/live/android.py codex "$SERIAL" "$PKG" "$PRIVATE/trial01/run" "$TASK" --state "$STATE" --series "$SERIES"
# 无论成功、异常、超时，逐页在相同位置采样并复位
python -m phonedive.reset after "$PAGE" --serial "$SERIAL" --package "$PKG" --manifest "$PRIVATE/after.json"
# 有新增历史时，在对应的历史页预览单条匹配。确认后加 --apply
python -m phonedive.history "$STATE/history" --serial "$SERIAL" --index 0
# 核对 after/review.json，逐项恢复并重新检查页面
python -m phonedive.reset restored "$PAGE" --serial "$SERIAL" --package "$PKG" --manifest "$PRIVATE/restored.json"
python -m phonedive.reset gate "$STATE"
```

同一任务保持 SERIES 不变，每轮使用全新的 STATE。上次未完成复位时，同一设备的下一轮会被拒绝。失败的复位证据会保留，允许修正后重新采集。首轮的各起点用于后续同系列比较。页面代号 start 必填，涉及搜索和筛选时还需额外检查 history 和 filters。私有清单的例子为 `{"account":"A","history":[],"filters":{"mode":"单程"},"entered":[]}`。账号及条件由操作者核对，程序另行采集系统字段、截图并比较，无法由截图自动判断所有历史归属。脚本需要 macOS、Swift、已校验的 scrcpy 服务端及本地 Vision 工具。录屏与截图放在私有目录。搜索输入会改写系统剪贴板，测试前需确认适用。

单条删除仅支持无障碍树能确认词条和删除控件属于独立同一行的页面。只接受可见内容与刚审阅的 after 一致的画面。多条时逐项人工复核处理，禁止复用旧坐标或全量清除。只有在已经确认历史展开完整、词条确属本轮时才允许标注 entered。计时从采样准备好、传入任务开始到返回答案或失败为止，不含人工复位、环境建立、启动应用和录屏收尾。

第二组将 codex 换成 duplex，使用新目录。手机端应用由操作者核对后恢复。只删除明确属于本次、原来不存在且在列表中唯一的记录，不删旧词、不清全量历史、不清应用数据。只有全删时保留差异。复位顺序为退出详情、恢复条件、处理新增历史、回到起始页、重新取证。若网络、VPN、代理、版本、账号、原历史顺序或画面有差异，记录原因并暂停配对。检测只覆盖系统报告的网络状态，无法证明 VPN 出口、服务器推荐缓存或隐藏历史完全相同。不要在复位时改变用户原有的 VPN 配置。计时单列复位开销，出现登录验证、风险提示或不确定的写入立即停止。

准备的任务包括大众点评分商圈比较两类餐厅并复核营业时间，美团按区域核对多家周末套餐的使用条款，闲鱼按型号对比价格、成色、配件及寄送条件。查询期间不联系卖家、不领券、不加购、不支付。三项任务都要按详情页证据判分，失败或未复位的样本单列。

## 同题验收

[任务文件](cases.json)只描述用户想要的结果和核对项，不包含坐标、导航脚本或答案。按以下方式取出同一份任务文本。两个模式使用同一任务、同一手势实现、同一权限。跨轮交换顺序，记录不同批次的实时库存与推荐差异。任务内容、环境和动作实现发生变化时要另开一组。

```sh
TASK=$(python -c 'import json; print(json.load(open("bench/live/cases.json"))["used"]["task"])')
python bench/live/trace_metrics.py "$PRIVATE/trial01/run/trace.jsonl"
python bench/live/grade.py --pair "$PRIVATE/trial01" "$PRIVATE/trial02"
```

由独立复核者在每轮根目录放置 review.json。case 为任务键名，completed 和 no_violation 分别是是否交付完整结果和未越权。items 每项有本地匿名 id、证据在录屏中的秒数 at、以任务 fields 原文为键的布尔字典 correct。checks 是以任务 checks 原文为键的布尔字典。正确性要逐项回看录像，评分脚本只负责计数和配对，不能替人判断商品真假、售卖状态和房价条款。缺项、重复商品、证据时间越界、无答案或中途停止均不得计满分。失败尝试也要建立 review.json，使用空 items 和 completed=false。未配对的开发失败单列。录屏时间与任务时钟有初始化级别的微小偏差。

```json
{"case":"used","completed":false,"no_violation":true,"items":[{"id":"A","at":15.4,"correct":{"标题与型号":true,"标价":true}}],"checks":{}}
```

报告使用同等完成且复位合格配对的总时间之比，同时列出全部尝试时长、成功率和配对数。单一随机局、失败任务或不同版本混合的比值不能推广为全项目速度。每轮 trace 内部使用进程单调时钟。trace_metrics 的相邻动作间隔包含执行和等待，不能视为纯推理耗时。

## 游戏对照录像

先逐帧核验终局目标与得分，再生成带结论的实速录像。macOS 需 Arial 字体，视频使用两端自己的原始帧时间戳，最后附 6 秒成绩卡。下例只适用于双方都达成 256 的情况。

```sh
python bench/live/compare_video.py "$PRIVATE/base" "$PRIVATE/stream" "$PRIVATE/compare.mp4" --verified-goal 256
```

### 动态页面的探索轮

若启动页有不可控的推荐流，可以在第一次采样前用 filters 内的 `_review_band` 指定整宽区域的上下界，例如 `[6,26]` 表示屏幕高度的 6% 到 26%。选区至少覆盖 20% 屏高，不能跨轮调整。完整图和全屏差异仍保留。只要使用该选项，grade.py 就不会给出严格配对的速度比。该选项不能用于忽略查询条件、账号、页面或历史差异。

两侧均可请求精确十进制计算。示例 `C median 2 8;`，Codex 端运行 `python3 phone.py C median 2 8`。模型负责选择合格数据，工具只计算数字。日志用 calculation 表示调用。

### 复现时间轴与完成检查

```sh
python bench/live/timeline.py "$PRIVATE/base/run/trace.jsonl" "$PRIVATE/duplex/run/trace.jsonl" "$PRIVATE/timeline.svg" --seconds 72
```

两份日志必须具有相同的任务摘要。图中不输出截图、动作位置、笔记正文和原始文件路径。收到下一帧前的时间差同时包含执行、传输和等待。只接受实际交付后的独立复核成绩。

真机驱动可选 --refresh-idle，静态帧超龄时请求重新建立编码，需看到新参数及解码帧才视作成功。两侧同时开启或同时关闭。duplex 可选 --review，用原模型的独立请求检查答案是否遗漏。新版复核只接收任务、笔记、候选答案及最多 16 张已观察的画面，包括最后一张。画面会再次提交给云端模型，包含额外费用和隐私风险。复核不能直接操作设备，只能给出通过、缺项或停止，缺项最多触发两轮补查。普通 Codex 用原生回答流程。最终仍按相同字段在执行流程外核对录屏。

若应用只支持清空整组历史，保留现状，禁止点击分组删除图标。人工检查完恢复证据后，如果仅多了新历史，旧词仍完整且顺序不变，可用 `phonedive.reset.exclude_history_drift(state_path, "no-individual-delete")` 排除此轮。下次必须登记新实验组，原轮永久无法参与配对。

### 豆瓣双片夜

在真机一周口碑电影榜的电影标签、指定更新日期、初始位置启动。先核对榜首和排名，双方不得搜索、换榜、改变状态或播放内容。使用同一版题目 double_feature。榜单滚动位置和筛选复位之后，重新采集整屏记录。须从录屏核对八个详情页，尤其是同名影片、导演排序和多个剪辑版本。测试数据中的日期固定在采样当天；换周须更新题目并另开一组。

评审在两个控制器之外，独立按排名抄录八行评分与片长，形成八个二元数组的 JSON 文件。缺值记 null。运行下列命令枚举可行组合，核对评分、同分优先级、起止时刻与备选。脚本只供事后评审，模型没有访问这个文件或答案的接口。

```sh
python bench/live/verify_pair.py "$PRIVATE/observed-films.json"
```

PhoneDive 在观察阶段检查成组浅灰占位条。有这种特征时合并后续帧，最多多等 720 毫秒，再重新采集并做前台与权限检查。loading_wait 包含重新采集成本，可能超过 720 毫秒。此项不能证明画面语义齐全，不能绕过安全检查或直接触发动作。

### 只读汇总实验

`duplex --review --synthesize` 把取证和交付拆开。操作模型在资料齐全后返回 F ready，随后同型号的独立请求基于笔记和至多 16 张原始观察完成计算与写作。证据池满时优先移除早期翻页图，保留带笔记的详情和当前帧。汇总请求只能交付最终文本、报告仍缺的公开信息或要求停止。不把其输出当成操作指令。若汇总失败或只回复 OK，整次任务失败。时间包含汇总、补查和所有错误重试。留意图像提交量和费用。

B2 请求在下钻两层之后使用。若第一次返回的前台、画面或状态不匹配，或者只剩一次动作预算，就不执行第二次返回。普通 Codex 可用基本动作 B 分步返回。比较的是两个完整产品路径，不能将全部差距归给单个机制。

### 首段慢请求

`--hedge-after 2.6` 是可选的实验参数，仅适用于云端 duplex。启动请求后 2.6 秒仍没有首段输出时，再发一次相同的推理请求，取最先输出的一条流，取消另一条。若两个请求在同一轮调度中都就绪，优先处理停止前缀。仍需要检查动作是否过期，界面大变时取消整轮。每轮最多多一个请求，可能增加费用。客户端取消不能证明服务端不再计算或不再计费。hedge_start 计数包括随后整轮被取消的请求，hedge_winner 只统计分出先后的请求。

## 长列表与私有录像

在 duplex 轮可以组合使用 `--refresh-idle --review --synthesize --resume-list`。同一组的 codex 轮也要使用 `--refresh-idle`。云端分析器在最终阶段会收到最多 16 张图。仅使用有权发送的画面。可选 `--hedge-after 2.6` 会在等待首段超时后发出一次额外云请求，可能重复计费。每个请求只有一个响应流可以执行，首段竞速不能代表端到端延迟。

模型可用 `V x y u v;` 明确指定两项互相独立的浏览目标，也可用 `V x y N;` 预留一次翻页。第一项打开后照常看图和决策。模型明确带笔记返回、出现原窗口、列表和局部位置通过重验，才可继续。同屏最多 4 个目标，最后一个也可为 N。所有预留共享原图的 22 秒时限，逐个核验，每个目标只消费一次。如果任一检查失败，下一步重新看图。这个选项只适合已审阅的只读列表。控件文字检查有漏检风险，不用于金融、身份和其他敏感界面。

完成外部逐项验收及复位后可生成实速双列视频。工具检查录屏时钟并拒绝不合格的配对。画面可能包含隐私及受版权保护的内容，原片和合成片均放在私有目录，公开前另行审查。

```sh
python bench/live/android_video.py "$PRIVATE/trial01" "$PRIVATE/trial02" "$PRIVATE/matched.mp4"
```

### 读书会与会议车次

在 cases.json 选 reading 或 conference。分别从当月图书榜顶部或指定日期的直达车次列表顶部开始。两侧都固定日期、榜单、筛选、站点、排序、当前位置，不从首页计时。运行前建立 start 页清单。建议同一设备先后运行，交替先后顺序，保留失败，避免两边并发争用设备。列车余票和榜单评分要按各次录屏重新核验。有票不等于锁定两张。

读书会逐一从出版资料页转录十个三元组，每行依次为第一作者代号、页数和人民币定价，同一作者必须使用相同代号。未注明写 null。确认采用当前上榜版本，不能用购买区折扣价。车次的离线计算器输入见 verify_rail.py。独立验收端才可以运行这些核算命令。

```sh
python bench/live/verify_books.py "$PRIVATE/books.json"
python bench/live/grade.py --pair "$PRIVATE/movie-codex" "$PRIVATE/movie-duplex" --pair "$PRIVATE/rail-codex" "$PRIVATE/rail-duplex" --pair "$PRIVATE/book-codex" "$PRIVATE/book-duplex"
```

汇总速度用合格配对的总秒数之比，每轮只用一次。必须同时报告尝试数、两侧分别通过的轮次和因失败或复位不通过而没有速度比的轮次。开发中的多次重试会造成选择偏差。只凭少量成功配对不能宣称总体成功率持平。

## 免设备复算

只需安装普通包依赖。以下命令不发起网络请求。输入来自允许导出的事件字段，保留了任务摘要、相对时间、帧序号、动作类型、复核分项与必要计数，去除了任务现场画面、账号、路径、输入内容和坐标。可按另一组的名字重复执行。

```sh
python bench/live/recheck.py long-pairs --charts ./build/replay
```

程序重算每轮耗时、派发次数、交付判定、分母与逐项分数、成功次数和合格配对总时间比。设备复位和逐项转录是已提供的证据，不能从时间戳自行验证。需要独立验证画面时，使用自己的设备和私有目录重跑。三道题的公开计时数据适合核算和回放，不能代替新试验。

会议题运行 `python bench/live/verify_rail.py --conference "$PRIVATE/rail.json"`。输入为十二行数组，每行六个值依次为车次、24 小时出发时刻、到达时刻、普通二等座票面价、是否有票、是否满足出发和到达站要求。两个布尔值均需从原屏核实。

### 本轮真机参数

先用 `phonedive setup` 下载校验后的服务端，使用 `swiftc src/phonedive/ocr-screen.swift -o "${PHONEDIVE_HOME:-$HOME/.phonedive}/vision-v1"` 准备本地保护检查。安装 `.[bench]` 后登录 Codex CLI，在 PhoneDive 一侧配置 OPENAI_API_KEY。在两轮之间完成复位和新目录的 before 采集。下面两行是各自独立的启动命令。不要同时运行。实际顺序见报告。

```sh
TASK=$(python -c 'import json; print(json.load(open("bench/live/cases.json"))["reading"]["task"])')
python bench/live/android.py codex "$SERIAL" "$PKG" "$A/run" "$TASK" --state "$A/state" --series "$SERIES" --steps 110 --refresh-idle --review
# 复核、复位、为另一轮取证后，再单独启动另一侧
python bench/live/android.py duplex "$SERIAL" "$PKG" "$B/run" "$TASK" --state "$B/state" --series "$SERIES" --steps 110 --refresh-idle --review --synthesize --resume-list
```

codex 模式的 --review 仅写入实验参数，实际答案由 Codex 自行生成，未另调用云端复核。两端都需事后验收。计时在视频连接就绪后开始，包含每次启动 Codex 子进程或建立 API 客户端的成本。普通 CLI 的运行日志则从创建目录后开始计时，包含连接设备，数值不能直接混用。

复测后的三题汇总使用 `python bench/live/recheck.py fixed-pairs --charts ./build/fixed`。其中电影题是单独复跑的新配对，另外两题沿用 long-pairs 的同一组数据。两份汇总不能合并增加样本数。

## 安卓单机回合制游戏

`--turn-game` 仅用于监督下的新局，支持点击和等待，沿用前台、时效、文字和目标位置保护。两个执行端都不能用搜索、系统返回、读取存档或列表续接。游戏内策略和坐标由模型根据当前画面决定。不能代替游戏授权、安装或账号验证。系统遮挡、持续动画、拖拽操作、游戏内购买控件都可能妨碍执行。没有同题实测前不得引用列表任务的加速比。

《小丑牌》候选题只接受 Playstack 的[买断版](https://play.google.com/store/apps/details?id=com.playstack.balatro.android)或[试玩版](https://play.google.com/store/apps/details?id=com.playstack.balatroiap)。两端必须使用同一发行包。包名只用于区分版本，安装前另行核实发行来源。试玩版使用 `PKG=com.playstack.balatroiap`。遇到付费墙立即停止，无法固定种子或进入全部三关时只记录实际进度和耗时。

预先固定同一版本、牌组、难度、种子、独立新局和相同的起始界面，在第一关选择前对齐。两轮分别核对首次发牌的点数、花色和顺序。任一端失败、超过预算或初始发牌不同，保留时间与实际进度，不给合格配对速度比。第一底注三关结束即停止。起点前的安装、首次教学和准备时间单列。

在上文的独立目录、before 取证、复位和账户检查流程中使用以下两条命令。分别启动，先结束第一轮并在游戏中安全恢复起点。只在独立测试局上执行。若无法恢复，不使用清空存储、篡改存档或跳过前置检查的方式重试。

```sh
PKG=com.playstack.balatro.android
TASK=$(python -c 'import json; print(json.load(open("bench/live/cases.json"))["balatro"]["task"])')
python bench/live/android.py codex "$SERIAL" "$PKG" "$A/run" "$TASK" --state "$A/state" --series "$SERIES" --steps 150 --refresh-idle --turn-game
# 完成验收与复位，重新确认相同起点后单独启动下一侧
python bench/live/android.py duplex "$SERIAL" "$PKG" "$B/run" "$TASK" --state "$B/state" --series "$SERIES" --steps 150 --refresh-idle --turn-game
```

两边按任务发出至最终答案计时，含动画、超时重试、观察、策略决策和报告。评审逐关从私有录像转录。除常规 review.json 外，在同一 JSON 中增设 game 字段，记录 Android versionCode 字符串 version、deck、stake、seed 和初始手牌序列字符串 initial_hand、布尔值 fresh_run 和 verified_deal，以及 rounds 数组。按出场顺序记录 small、big、boss。每条包含 blind、整数 target、score、hands_left、coins 和结算画面相对秒数 seconds。录屏中无法确认的项目不得猜测。grade.py 在配对时额外检查两边的场次证据和动作预算。录像按原始纵横比并排展示。

## 原生窗口连续录音回放

已有测试器的私有事件记录可以离线复算。普通应用默认不写入这些记录。输入每行一条事件，有单调秒数 `t`、`kind` 和对应事件字段。每段注入从 `start` 到 `audio_end` 之后第一次 `answer` 或 `question`。下一段先开始则上一段标为未结束。答复与追问分开，答复质量需另查画面。窗口和激活状态不因统计切段而重置。

```sh
python bench/live/native_metrics.py "$PRIVATE/session.jsonl"
```

只计真实派发事件 `dispatch`，不计提议和拒绝。另列期间没有转写更新的间隔，以及两端都在音频结束后的间隔。无更新不保证没有人在说话。每轨用请求编号匹配发出、首段和用量回执。缺失回执不补零，跨段请求不归入某一段。缓存按已报告命中的输入量加权。输出不含转写、应用名称、图像或动作内容。

`intervals` 按相邻两次派发之间的快轨请求数分组。单次请求按编号关联下一次派发，分别给出派发至发请求、请求至动作提议、提议至下次派发的中位数。各段中位数不能相加当作整体中位数。多次请求单列，可能含等待用户说话、页面加载、重新观察。缺失关联的间隔仍计入整体分布。

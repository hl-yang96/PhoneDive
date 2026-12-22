# 屏幕已经变了，模型还在回答上一帧

**PhoneDive 研究日志 · 2026-12-18**

想象你让助手点一个商品。模型刚看完，列表自动刷新了，原来那个位置现在是另一个商品。更快地执行旧点击会让问题更严重。我们决定先测一件更具体的事——助手多久能放弃上一帧？

第一版 PhoneDive 在点评里跑得很快。复盘时却发现，它提前知道要搜什么、去哪儿点、如何整理结果。把这些知识写进程序，测到的速度就很难迁移到下一个 App。我们撤下了这条路线。旧成绩保存在[历史记录](../bench/tasks.md)，不再作为通用 Agent 的成绩。

## 从公开材料中能还原多少

我们做的是公开资料与开源实现的行为分析。本次没有拦截私有流量、提取客户端私有代码或访问未公开服务。下表区分观察和推断。

|证据|能确认的事|PhoneDive 的取舍|
|---|---|---|
|[OpenAI，12 月 14 日](https://openai.com/index/meet-skydive/)|官方描述模型在执行动作时仍能看到桌面，并在 OSWorld 2.1 同时考核成功率与时间。没有给出可复刻的服务端调度实现。|持续观察，按完整结果计分。公开资料不足以断言视觉编码、缓存、逐帧推理频率或训练细节。|
|[社区报道，12 月 17 日](https://finance.sina.com.cn/tech/digi/2026-12-17/doc-inkekxkf7425119.shtml)|报道转述了 Freefall 作者对客户端行为的观察。多篇转载不能算多份独立验证。|把“逆向”拆成可在源码中找到的机制，放弃“一比一”宣传。|
|[Opendyv 协议笔记](https://github.com/OttoOps/opendyv/blob/bac884c64ee23ce208a03a011053bdeb8433de5d/docs/protocol.md)|第三方记录了视频轨、命令 ID、分段更新、就绪、撤销及帧遥测。它描述的是客户端边界。|按代隔离队列，只有完整动作才能执行。记录帧号和决策时刻。本地时间戳取解码完成时刻，不等于手机采样时间。|
|[Freefall 模型适配](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/providers/openai_responses.py#L40-L60)及[提示词](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/brain/prompt.py#L66-L73)|普通 Responses 请求在发出时固定图像，允许最多六条有把握的命令，遇大变化换轮。|同一屏最多三个独立点击。翻页、输入和返回都结束本轮。|
|[Freefall 调度器](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/brain/loop.py#L1819-L1908)及[中途重规划](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/brain/loop.py#L2063-L2096)|按序消费命令，约 100 ms 检查一次意外变化，过滤自身动作和动画后可询问判断模型。[提前判断完成](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/brain/loop.py#L2395-L2436)是有条件的并发路径。|等待动作时每约 45 ms 检查最新帧，大变动直接撤销本地响应，不增加一次判定调用。可能误判动画。尚未实现预测下一屏。|
|[另一款同名 Freefall](https://github.com/colonelpanic8/freefall)及[MiniSkydive](https://github.com/MiG-NJU/MiniSkydive)|前者已有 Android 客户端，依赖专用后端。后者展示了快速动作与规划分工。|我们主打普通视觉模型、本地可跑、USB 原生操作。不能宣称首个 Android 客户端。|
|[Opensky 测量说明](https://github.com/saadkamal/opensky/blob/e94a0f1e2f2aa6c7d9f093c74700654db13e12df/docs/latency.md)|本地捷径、首动作、整个任务是三种计时口径。|把打断、真机冒烟和完整任务分开报告。|

## 一次打断，两个时钟

下面取[原始事件](../bench/duplex-results.json)中每种模式的第一次。界面是可重复的合成列表，模型是真实的本地 Qwen3-VL-2B-Instruct 4-bit。时间从页面被替换起算，单位为毫秒。

|阶段|逐轮|双工调度|
|---|---:|---:|
|列表突然换页|0|0|
|打断旧请求或拒绝旧命令|212|13|
|开始观察新页面|212|105|
|在新页面执行第一条有效命令|531|347|

三次重新观察分别用时 212、138、137 ms 和 105、105、105 ms。六次都没有执行旧命令。测试用大面积反色触发，含 90 ms 模拟稳定等待。新方案先取消客户端读取，服务端是否停止计费或计算未知。两轮后主动结束，本实验只看打断。

## 让结果难看也要留下的三次实验

1. **真机翻页。** 小米 Android 15 上仅允许滚动一次，翻页后读出一个库及版本。早期合图版 base 4.3606 秒、duplex 3.4536 秒，均读到 ANGLE v1.0。这个条目翻页前也可见，视频和帧变化另外验证了翻页。各一次，包含连接和关闭。去掉动作上限的早期测试连续翻了四次，未完成。曾有系统防误触遮罩被窗口检查挡下。翻页内外曾重复等稳定，现只保留内层等待和焦点核验。
2. **四页、八件商品、一个最低价。** 每轮只给模型图像、任务与历史。编号、价格和最小值计算在评测器里，模型没有数据接口。种子 71–75。两组均看完四页，严格格式及正确性联合通过率均为 0/5。人工复查结论，两组都只答对 71 和 74。平均结束时间分别为 2.714 和 2.579 秒，失败也计时。合成界面没有 USB 截图开销，不能用来证明视频比截图快。末页多滑一次才触发停滞保护。曾尝试先转录再用同一小模型推理，出现虚构编号，撤回。评测中途试过这些种子，后续确认性实验应另取未见种子。
3. **Freefall 同机尝试。** 安装并编译上述固定版本，Python brain 连本机 MLX，Swift 客户端仅采集 scrcpy 窗口。权限检查通过。第一次没有可采集显示器，唤醒显示器后第二次捕捉到小窗口，随即断流。系统同时报告 Mac 会话锁定。没有派发任务，没有速度比，也没有证据把原因唯一归为锁屏。重试需在已解锁的 Mac 上先确认画面可读，再用相同模型、目标、初始状态、权限和外部验收规则交替跑。单独报告预热和冷启动。

## 复现

在 macOS 源码目录安装包及 MLX 可选依赖。MODEL 指向本地 MLX 模型目录。在一个终端运行服务，在另一个终端用同一个模型路径运行测试。

```bash
mlx_vlm.server --host 127.0.0.1 --port 18781 --model "$MODEL"
# 第二个终端
python bench/interrupt.py "$MODEL"
for seed in 71 72 73 74 75; do
  for mode in base duplex; do python bench/visual.py "$MODEL" "$mode" "$seed"; done
done
python -m unittest discover -s tests
```

## 从一次打断到完整任务

```text
主机解码    连续收帧 ── 变化检测 ── 新详情 ── 返回动画 ── 原列表复核
规划模型    看列表 → V       看详情 → B2| ─── 继续生成证据 ──┐
执行器              点击     检查 → 返回 → 核验父页 → 返回   ├→ 续接或重看
只读汇总                                            证据齐全 → 答复
```

这是调度关系示意。并非每屏都会触发 V 或 B2。用户只输入一次任务，云端仍是分轮看图。预留的坐标来自当前可见列表，不能预测未见页面。每次下发都要重新检查。查看[真实计时、未达标轮次与逐项核验](live-results.md)。

## 早期演示构想

先放一次模型思考中途换页的慢放，屏幕下方同时显示旧请求撤销和下一帧时间。再切到 USB 真机，展示手机仍可单独运行。最后用第 72 组报价收尾——它看到了 21，却选了 28。下一次迭代要验证的正是如何让系统既能及时停手，又能记住更早的证据。发布前只使用合成画面或逐帧审查过的素材。

## 12 月 22 日补记：手机端到底提前了哪一步

[OpenAI 的说明](https://openai.com/index/meet-skydive/)明确提到实时视频。[第三方客户端分析](https://www.ayautomate.com/blog/openai-skydive)发现了无障碍动作和可读元素相关的类型名，但这不足以证明每一帧都会附带控件树，也不能证明系统版本要求由这项能力决定。[Linger 的实现说明](https://medium.com/%40tony_4514/how-we-built-a-local-open-source-skydive-for-the-mac-e05f685616fe)描述了它自己的无障碍数据处理。这几类证据应当分别看待。

我们在 Android 上把定位和核对分开。点击候选先绑定当时的画面、任务和动作版本。页面沿同一方向平移时，执行器在本地匹配多个区域，再检查目标附近是否仍有唯一对应位置。无法确认就放弃候选。模型不用为此生成控件描述。只读榜单的最终汇总则可以附上已检查过的短中文文字，逐图核对形近字。被遮挡或只允许局部提取的页面没有这条文字通道。

[豆瓣十次开发实测](../bench/live/parallel/LIST.md)里，最后两轮共用了 12 次预读，其中 3 次在上一轮执行反馈之前开始请求。松手前选中了画面，发请求时已经松手，这两个时间点不能混用。真正明显的收益来自缩短只读任务的最终汇总。跨应用规划继续使用完整复核。[猫眼从手机桌面启动的语音实验](../bench/live/parallel/VOICE_DELTA.md)则测出了另一个有用的时间差，用户说完之前已经可以打开目标页面。

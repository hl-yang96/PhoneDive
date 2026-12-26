# Android 共用核心方案

此分支的目标是直接运行桌面已有代码，不维护另一份 Java 模型循环。Gradle 的 Python source set 指向仓库 `src/`，APK 与桌面导入同一个 `phonedive.native_session.Conversation`，复用 `native_memory`、`gpt_live.LiveController` 和 `native_android.Android` 的检查与执行流程。Java `Runner` 仅管理生命周期、凭据装载和界面事件；旧 `ModelClient` 已移除。

## 平台边界

`android/python/phonedive_android.py` 只适配 Android 原生能力：

- `NativeVideo` 从系统 AccessibilityService 接收当前图像（0.2.3 不采集可见节点），保留最新观测，不积压历史帧。
- `NativeAndroid` 继承已有执行器，只替换应用清单、观测输入、启动入口、编辑器身份和原生触控接口。规划、动作解析、目标核验、风险识别和回执流程仍由原类处理。
- `NativeTouch` 将已核验的动作交给原生手势或系统导航，使用会话取消代次和原生手势代次阻止已停止会话的后续派发。共享截图检查与派发时窗口不匹配时拒绝触控，双击间暂停会撤销第二次点击。
- `NativeHost` 使用公开 Accessibility API、应用启动 Intent 和 ACTION_SET_TEXT。运行不使用 ADB、root 或电脑中转。
- 实时语音直接复用桌面的 `BailianVoice` 与 `Conversation.listen`。原生 `AudioRecord` 只提供16kHz单声道PCM块，临时与最终转写直接进入同一个 `Conversation.update`。补充、修订、停止词、快慢轨协作与结果核对不在 Java 另写一遍。服务握手成功后才录音，断线期间停止采集；前台通知提供结束入口，不自动恢复录音。

最初适配阶段的已有代码改动为执行器增加可替换 I/O 接口，为流式识别增加可选PCM块源，以及将桌面录屏依赖 PyAV 的导入推迟到实际录屏时。慢轨新增默认关闭的 `user_feedback` 选项：仅追加可选的显式用户反馈字段，按当前语音版本与任务代次过滤、重复去重。Android 开启，桌面默认提示词与输出行为不变。最初适配未更改动作决策、记忆和最终审查逻辑；0.2.4 的共同执行器改动见文末，桌面与 Android 同时使用，不维护移动端副本。桌面默认仍使用原有 scrcpy、ADB 与 OCR。后续 iOS 可提供符合相同边界的适配器，但实际截图和控制能力必须符合其系统公开接口与限制，不能据此承诺第三方应用中的任意触控。

## 本版交互

主界面提供连接状态、任务输入、实时语音入口、助手结果卡和可展开记录。执行时使用小型悬浮控制显示进度，允许暂停和返回查看结果。API Key 使用 Android Keystore 加密，配置页禁止截屏。手机网络由用户配置的 FlClash 提供，不把代理订阅或 API Key 打包到 APK。

## 验收口径

必须分别记录：桌面核心回归；APK 实际导入共享类；Android 原生操作与敏感页面检查；小米普通 UI 发起的连续真实任务；真实语音识别、补充与停止；不依赖电脑网络中转的执行。模拟器或注入转写通过不能冒充真实麦克风通过；连接代理成功不能冒充完整任务完成。

## 后续优化，先不阻挡本版

- 测量 JNI 图像传输、JPEG 解码与观测轮询开销，再决定是否增加像素缓冲接口，保持核心不变。
- 持续语音在不同 OEM 上的后台限制、弱网恢复和耗电测量；保留相同识别客户端与转写事件接口。
- 收敛桌面工具模块的导入关系，单独定义便于静态检查的平台接口；本版不为此重构已有引擎。
- 当前已实现冰蓝悬浮控件及不拦截触控的边框光效；系统灵动岛、屏幕点击标注、复杂 Live 通话先不加入核心。
- 发布签名、更新渠道和应用内版本检查。覆盖更新可保留数据，卸载会丢失配置；不能实现普通应用的无确认静默安装。

构建依赖：[Chaquopy 官方 Gradle 文档](https://chaquo.com/chaquopy/doc/current/android.html)。Python 源码通过 source set 直接打包，不从另一份移动端副本生成。

## 第一版唤醒与反馈边界

无需完整 Live 通话引擎：`WakeGate` 只过滤 ASR 文本，唤醒后仍转交同一个 `Conversation.update/listen`。固定承接语在端上随机选取，不额外请求模型。慢轨的可选 `<user_feedback>一句用户文本</user_feedback>` 在共享代码中解析为 `user_feedback` 事件；阶段反馈仅低频显示；已有 answer/question 和固定承接语可进入播报。后台 guide 文本不能转作 TTS。旧版本、暂停后的反馈和连续相同反馈不会播报。该扩展默认关闭，无需桌面调用方迁移。

`phonedive_voice.py` 仅含唤醒门、文本展示清理与已选择服务商的 PCM 客户端，不决定手机动作。Android `SpeechOutput` 负责音频生命周期、代次取消和静默门；夜间静默会在服务请求之前拒绝播报。UI 音量来自实际输入/输出 PCM，待命装饰不冒充收音。百炼当前音色为官方 `longanhuan_v3`；豆包官方 Vivi 入口保留，未有火山 Key 时不声称已完成该供应商的实机鉴权验收。

## 官方 DeepSeek（0.2.1）

Android 读取 `modelProvider`，DeepSeek 选择既有 `Conversation(engine=None)` 路径，使用原有 `bailian.Flash` 官方 DeepSeek 客户端与 `DEEPSEEK` 模型常量（非百炼转售端点）。不启用 Terra 的 WebSocket/delta 参数，原有快慢轨、动作检查、用户反馈和语音客户端保持同一份代码。默认未配置的旧安装仍选择 Terra；显式 DeepSeek 配置缺少密钥时提示配置，不自动用其他提供商代替。


## 0.2.2 Android 传输与时序修正（历史，已由 0.2.3 替换）

DeepSeek 采用与桌面相同的完整截图和0–1000坐标协议，Terra 保持原有像素协议。成功派发后清空动作前的帧并丢弃仍在采集的旧代次；帧时间使用截图完成时间扣除序列化年龄。截图后再次核对前台窗口，等待指令时暂停屏幕采集。API33以上对清空缓存后的树使用公开批量预取，敏感编辑器仍单独刷新，较旧平台保留逐节点刷新。截图节流覆盖树采集时间，短间隔错误只重采，不关闭会话。

触控派发前暂时移除自家胶囊输入窗口，防止跳过广告点到停止按钮；仅设置 NOT_TOUCHABLE 在独立设备测试中不充分。截图采集暂时将自家浮层透明，保留实际截图尺寸和坐标。未放宽共享核心视觉校验，也未为携程添加专用步骤或点击规则。


## 0.2.3 纯视觉传输与差异声明

生产 `NativeHost.capture → PhoneService.capturePixels` 只截图，不调用旧 `observe/collect`；动作 `NativeHost.gesture → dispatchPixels` 直接传输共享执行器选定的落点，不再二次截图、读树和按节点关键词审核。原 `observe/execute/gesture` 留作旧测试夹具，不在生产适配器路径中。编辑器输入只按需查找当前焦点，不获取全树。

`NativeAndroid.act` 已移除，直接继承共享 `Android.act`；`observe/prepare/refreshed` 同样没有 Android 分支。没有动作后清空帧、1.2秒帧过期、空闲停帧及成功采样后80毫秒休眠。截图持续更新最新帧，长边1280与桌面视频预算一致。没有新增动作次数或运行时间上限。

共享构造器仅新增 `text_audit=True` 参数，默认保留桌面原行为。Android 显式选择 `False` 且 `read_rows=[]`，允许没有 OCR 时的普通坐标点击，不另外改写动作解析和决策。此选项可供任何平台使用。它是用户明确要求的 OCR 关闭模式，**不能称为与桌面默认 OCR 行为百分之百一致**。

仍有以下可核查差异：

| 环节 | 桌面默认 | Android 0.2.3 |
| --- | --- | --- |
| 核心、动作协议、模型客户端、派发后观察 | 同一份 src | 同一份 src |
| 帧源 | scrcpy持续视频 | 系统截图，当前请求间隔350ms；不能达到桌面30fps |
| 图片编码 | 视频解码后由共享代码编码送模 | 系统截图先JPEG92跨Java/Python，再由共享代码编码送模；输入字节有差异 |
| OCR | Mac Apple Vision | 用户要求先关闭；没有端侧替代模型，文字定位与文字审核效果有差异 |
| 手势 | scrcpy逐点事件，立即点按；154ms滑动再83ms停留 | Android最短1ms手势；相同端点、154ms滑动预算再83ms停留，时间采样由系统决定 |
| 浮窗 | 桌面窗口不在手机截图中 | 手机浮窗和光效可见；普通动作无附加等待，遮住目标时移开并等100ms窗口合成；保留人工停止 |
| 输入 | 手机IME/粘贴 | 按需聚焦节点ACTION_SET_TEXT；自绘输入框可能不支持 |
| 慢轨反馈 | 默认不开可选反馈 | 开启已有user_feedback选项，必要澄清/最终结果播报 |

截图请求时钟按请求起点计算，不将截图回调等待再叠加到间隔上。350ms保留小幅调度余量；[AOSP截图接口](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/core/java/android/accessibilityservice/AccessibilityService.java)定义333ms请求间隔。未使用隐藏API，实际截图仍通过公开接口，系统短间隔回调只触发重采。

普通系统权限、取消代次和前台切换仍按既有共享流程及实际系统API行为处理。纯视觉模式不会用无障碍文字补齐被系统遮蔽的截图，也不绕过系统权限或验证。

验收必须区分“共享同一实现”“适配器无额外读树/审核等待”“某模型长任务成功率”。模拟器能证明截图坐标映射、真实点击、浮窗遮挡与输入；不能据此宣称DeepSeek携程组合任务成功或与Terra准确率相同。


## 0.2.4 目标局部匹配、连续采集与证据

`native_session.Conversation`、完整动作提示词常量、`native_android.Android.act/prepare/refreshed` 继续是桌面和 APK 同一份源码。本版有明确的共同执行器行为变化：坐标动作由全局画面变化否决改为 `target_match.match_target` 局部图块匹配；稳定原位放行，唯一可靠位移重定位，目标不可信才重新请求模型。局部仍在移动或加载时，在0.75秒预算内等新帧并复核原提案。取消、窗口与输入身份核对保留。原始输出若带多个分号命令只执行第一条，丢弃后续命令并记录原因；不能把未经观测的后续命令当作已执行。

共享 `prepare` 明确声明实际送模图片的像素尺寸，不再让 DeepSeek 走与 Terra 不同的归一化默认分支。固定输入诊断表明这组 DeepSeek 像素命中24/30、0–1000为20/30、百分数15/30；Terra三种均30/30。这是15个相关目标各两次的离线框命中，不是实际点击验收，也不能推导所有模型都应使用像素。提示词和坐标转换仍由共享代码决定。

Android 新的 `ScreenStreamService` 仅承担公开 MediaProjection 帧源，需用户同意，正常采集间隔33ms；无授权时仍用无障碍截图350ms。`NativeHost.captureFrame` 用 RGBA byte[] 跨 Java/Python，避免每帧 JPEG/base64 再解码。Python 保留最新帧及短历史，按源序号去重，与桌面一样不排队旧帧；真正送给模型的 JPEG 由同一个 `image_block` 编码。帧源、系统权限、触摸 API 与 OCR 开关仍是平台差异，不能把这些称为字节级完全一致。

`action_trace` 为两端共用的可选证据记录器。Android 开发版开启，桌面可设置 `PHONEDIVE_TRACE_DIR`。记录精确源帧/决策帧/相邻帧、实际送模 JPEG、请求编号、原始输出、匹配与重定位、派发回执和时间。异步写盘，查看页只在导出或关闭时生成；写盘错误或限额丢失在 status.json 明示。诊断不参与模型决策。

能力测试页 Ctrl+F 可静音测8秒实际 NativeVideo 解码帧率；Ctrl+S 走系统屏幕共享授权或停止共享。它们仅为本机诊断，不接收远程控制或任意脚本。测得帧龄从采集回调到 Python RGB 可用计算，不包含回调前的显示合成与模型推理，不能当作完整动作延迟。


最终结果核对在操作员推理结束后，通过同一执行器的review_observation重新读取当前帧，附到已有review请求；不把操作员推理前的图片当作刚刷新的结果。此处不会新增模型请求，也不更改普通动作的审核或等待策略。最新核对帧单独记录，桌面和Android同时生效。取帧不可用会明确交给核对模型处理，不伪造当前截图。

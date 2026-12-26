# 豆姐 · PhoneDive Android

Android App 直接打包本仓库的 Python `src/`，运行桌面相同的 `phonedive.native_session.Conversation` 和 `native_android.Android`。规划、快慢轨、记忆、动作协议和结果审查只有一份实现；Android 提供读屏、触控、编辑器、麦克风和界面适配。旧版独立 Java 模型循环已移除。设计边界见 [共用核心方案](docs/shared-engine.zh-CN.md)。

最低 Android 11 / API30，目前构建 arm64-v8a。手机运行时自行连接模型与语音服务，不需要 ADB、电脑进程、root 或隐藏 API。需要手机网络及相应 API 额度，不能离线推理。

## 安装、配置与任务

1. 安装 `android/build/PhoneDive.apk`，打开 PhoneDive。阅读应用说明，通过系统设置启用「PhoneDive 手机助手」。侧载受限设置、系统风险确认和登录验证按正常系统流程处理。
2. 在右上角「偏好与连接 → 模型与语音配置」保存 OpenAI API Key。可选择官方 DeepSeek Flash 或 OpenAI GPT‑6.1 Terra。各提供商密钥独立加密保存；切换配置结束旧会话，下次任务使用新模型。DeepSeek 使用桌面已有 Flash 客户端，固定直连 `https://api.deepseek.com/chat/completions`，模型 `deepseek-flash`、非思考模式。2026-12-25 官方文档将该名称映射至十二月发布的 `DeepSeek‑V4.1‑Flash‑1214`，该别名会随官方服务更新，不能当作永久版本锁定。模型可用性由账号决定。语音另配置百炼 API Key。留空保留已存密钥。密钥以 Android Keystore 加密保存在应用私有存储，不随 APK 分发，配置窗口禁止截屏。
3. 输入任务并点发送箭头。App 退到后台，助手根据最新屏幕逐步操作，完成后展示结果卡；点击悬浮提示可返回查看。执行中可继续输入补充要求。手机主界面保持竖屏，避免横屏时输入区挤占结果卡。
4. 点悬浮停止按钮或主界面「停止当前操作」结束任务与收音，撤销尚未派发的动作。已进入系统的单个手势无法撤回。人工操作前先暂停；触摸事件检测不能保证覆盖所有 OEM 和输入来源。

手机网络应自行可达所需服务。可以使用用户自己配置的 Android VPN。Wi‑Fi HTTP 代理依赖局域网代理主机，且不能假设所有客户端遵循系统代理；它不等于手机独立联网。APK 不包含代理节点、订阅、控制器密钥或 API Key。

## 唤醒、语音输入与反馈

点麦克风「开启语音助手」，阅读传输说明并授权录音。音频通过桌面同一个 `BailianVoice` 流式发送到百炼，Android `AudioRecord` 只提供 PCM16 / 单声道 / 16kHz。临时转写和最终句子直接进入同一个 `Conversation.update`，复用修订、任务补充、停止词与独立结果核对逻辑。

服务握手成功后才启动麦克风；断线重连期间暂停采集。麦克风前台通知持续可见，音频只经过有界内存队列，不保存录音、不自动恢复收音。可说「停止」暂停动作，之后继续说新指令；「结束语音对话」按钮或通知中的结束入口会关闭麦克风并停止当前任务。默认复用桌面 Terra 的语音输入与结果审查。第一版不另建完整 Live 通话系统。

**开启通话** 会直接打招呼，可以马上说任务。**后台待命** 会回到桌面，浮窗保留。说「你好豆包」唤醒，或直接说「你好豆包，打开日历」。进入对话后，可以连续补充要求。说「拜拜」「再见」「退出」「豆包关闭」暂停动作并退回待命，麦克风仍在工作。直接开启的通话在告别后关闭收音。点击浮窗停止键或通知的「关闭麦克风」可以完全退出。

待命使用百炼实时云端识别。待命时音频持续发送至百炼，可能产生费用。后台待命只在主动开启后生效，进程被系统终止后需手动重新开启。闲置待命时，Android 适配器暂停为模型读取屏幕帧。单独授权的系统屏幕共享需通过通知单独关闭。

普通点击不会逐步播报。阶段播报默认关闭。澄清和结果尽量简短，完整文字保留在界面中。收到新的结果会等待当前语句播放完毕。说「停止」可随时打断，未确认的临时识别结果不会打断播报。

播报可选百炼（已有百炼语音 Key、安欢官方音色）、豆包官方 TTS 2.0（Vivi）或豆包 TTS 3.0 复刻音色。TTS 3.0 在「语音与播报」保存火山语音 API Key 和自己已创建的复刻音色 ID，使用官方 HTTP JSONL 流式接口，以 24kHz PCM 边收边播；支持打断和实际音量波形。音色及密钥仅保存在用户设备配置，APK 和源码不携带个人音色、录音或密钥。静默入口可禁止播报到次日08:30，即使语音开启也保持屏幕反馈。本轮静默测试不打开麦克风，也不播放扬声器；静默设置限制播报，用户仍可主动使用语音输入。

语音识别和模型服务需要联网并按服务商规则计费。只在需要对话时开启麦克风；关闭后仍可使用文字任务。

## 平台与数据边界

`PhoneService` 使用公开 `getRootInActiveWindow` / `takeScreenshot` / `dispatchGesture`、全局导航及 `ACTION_SET_TEXT`。可在「偏好与连接 → 流畅画面采集」通过系统对话框开启 MediaProjection；只采集画面，不采集音频，系统通知可随时停止。未授权时保留约350ms请求间隔的无障碍截图。新链路只取最新帧，端内使用原始 RGBA 传输，送模型的 JPEG 仍由共享核心统一生成。普通浮窗使用无障碍覆盖层。`NativeHost` 没有模型循环、网络控制端口或任意脚本执行入口。Java `Runner` 只管理会话、凭据和界面事件。

截图、可见界面文字、任务和转写文字会交给配置的模型服务。原始音频只发往百炼识别；转写进入模型上下文。常规性能事件最多256KB。开发调试版另在应用私有目录保存精确动作证据：实际送模图、校验前后帧、原始模型输出、落点、原因与耗时，不保存密钥、请求头或音频。证据异步写入，按完整会话保留约512MB；队列或容量不足会在 status.json 明示不完整，不会停止任务。可从「导出完整诊断」选择 ZIP 保存位置；其中包含屏幕内容，分享前应人工检查。服务关闭或进程结束后不会恢复旧任务。

按用户选择使用纯视觉模式：截图和动作派发不遍历无障碍树、不运行 OCR、不按节点关键词拦截，也不按近黑像素比例中断；因此不提供文字字段脱敏与敏感按钮识别。0.2.4 的共享执行器检查动作目标附近图块；远处广告、浮窗或小提示变化不会直接否决点击，唯一可靠的小幅位移可更新落点。目标变化、歧义、加载或目标局部运动需要重新观测。窗口、取消代次和最终结果核对继续保留。系统锁屏及受保护截图错误仍交还用户处理，输入只访问当前聚焦的非密码编辑器。不要在敏感页面发起任务。

小米省电、黑屏、后台麦克风及其他 OEM 的限制需要分别验证。当前开发侧载版本不承诺应用市场准入。

## 更新与构建

更新时安装同包名、同签名、版本号不降低的 APK，通常可覆盖保留现有配置和登录；不用先卸载。更新会停止当前会话，应先结束任务。系统仍可能要求确认安装或重新检查无障碍权限。普通 APK 不能无确认静默安装；应用内更新渠道暂未实现。

需要 JDK17+、Android SDK35、Python3.12。Gradle wrapper 固定 8.13 并校验发行包 SHA‑256；Chaquopy 固定17.2.0，直接把 `../src` 与 `android/python` 打包。首次构建需要下载依赖：

```sh
export JAVA_HOME=/path/to/jdk
export ANDROID_HOME=/path/to/android-sdk
export PHONEDIVE_BUILD_PYTHON=/path/to/python3.12
python3 android/build.py --tests
```

主包输出 `android/build/PhoneDive.apk`，测试包输出 `android/build/PhoneDive-tests.apk`。也可直接运行 `android/gradlew -p android assembleDebug assembleDebugAndroidTest`，输出在 `android/build/outputs/apk/`。

`build.py` 首次在忽略的 `android/.runtime/` 生成开发签名；之后必须保留同一签名才能覆盖安装。发布前需独立管理正式签名与版本渠道。Python、Gradle、第三方依赖和服务遵循各自许可证与条款，不将第三方服务作为本项目 MIT 授权内容。

## 验证

桌面运行 `python -m unittest discover -s tests`、`phonedive demo` 和 `phonedive demo --interrupt`。适配测试覆盖真实共享类身份、坐标、窗口变化、取消和模糊执行结果。原生测试 APK 在无账号测试页验证系统 API 和实际页面效果：

```sh
adb -s EMULATOR install -r android/build/PhoneDive.apk
adb -s EMULATOR install -r android/build/PhoneDive-tests.apk
adb -s EMULATOR shell am instrument -w \
  org.phonedive.android.tests/org.phonedive.android.DeviceTests
```

完整原生测试会写入测试凭据并清理 vault，**只用于专用模拟器，不在保存用户配置的手机执行**。可选真实模型测试也属于独立验收，不会打进生产 APK。instrumentation、传统 uiautomator 可能中断无障碍，运行普通任务时避免它们抢占服务。ADB 仅用于安装、诊断和独立验收，不参与 App 运行。

当前已验与未验项目见 [验证记录](validation.zh-CN.md)。

## 官方接口参考

- [Android AccessibilityService](https://developer.android.com/reference/android/accessibilityservice/AccessibilityService)
- [Android AccessibilityNodeInfo](https://developer.android.com/reference/android/view/accessibility/AccessibilityNodeInfo)
- [Android 麦克风前台服务](https://developer.android.com/develop/background-work/services/fgs/service-types#microphone)
- [Chaquopy Gradle 配置](https://chaquo.com/chaquopy/doc/current/android.html)

官方 DeepSeek [版本与模型说明](https://api-docs.deepseek.com/quick_start/pricing/) · [图像输入](https://api-docs.deepseek.com/guides/vision/)。该切换只改变提供商配置，不新建 Android 专用推理循环。

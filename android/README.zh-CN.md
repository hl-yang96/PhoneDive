# 豆姐 · PhoneDive Android

Android App 直接打包本仓库的 Python `src/`，运行桌面相同的 `phonedive.native_session.Conversation` 和 `native_android.Android`。规划、快慢轨、记忆、动作协议和结果审查只有一份实现；Android 提供读屏、触控、编辑器、麦克风和界面适配。旧版独立 Java 模型循环已移除。设计边界见 [共用核心方案](docs/shared-engine.zh-CN.md)。

最低 Android 11 / API30，目前构建 arm64-v8a。手机运行时自行连接模型与语音服务，不需要 ADB、电脑进程、root 或隐藏 API。需要手机网络及相应 API 额度，不能离线推理。

## 安装、配置与任务

1. 安装[豆姐 0.4.14 预览版 APK](https://github.com/hl-yang96/open-doubao-phonedive/releases/download/v0.4.14-preview/Doujie-PhoneDive-0.4.14-arm64.apk) 或自行构建的 `android/build/PhoneDive.apk`，打开豆姐。阅读应用说明，通过系统设置启用「PhoneDive 手机助手」。侧载受限设置、系统风险确认和登录验证按正常系统流程处理。
2. 在右上角「偏好与连接 → 模型与语音配置」填写所选模型的 API Key。可选择官方 DeepSeek Flash、百炼千问或 OpenAI GPT‑6.1 Terra。各提供商密钥独立加密保存；切换配置结束旧会话，下次任务使用新模型。DeepSeek 使用桌面已有 Flash 客户端，固定直连 `https://api.deepseek.com/chat/completions`，模型 `deepseek-flash`、非思考模式。2026-12-25 官方文档将该名称映射至十二月发布的 `DeepSeek‑V4.1‑Flash‑1214`，该别名会随官方服务更新，不能当作永久版本锁定。模型可用性由账号决定。语音另配置百炼 API Key。留空保留已存密钥。密钥以 Android Keystore 加密保存在应用私有存储，不随 APK 分发，配置窗口禁止截屏。
3. 首页选择「前台执行」或「后台执行」，再输入任务并点发送箭头。选择会保存在本机，对文字和语音都有效。前台操作主屏，后台需要[独立副屏](docs/background.zh-CN.md)，断开时不会改为操作主屏。后台任务执行时，点击任务下方的副屏画面可以放大或缩小，切到其他应用后任务继续。助手根据最新屏幕逐步操作，完成后展示结果卡；点击悬浮提示可返回查看。执行中可继续输入补充要求。手机主界面保持竖屏，避免横屏时输入区挤占结果卡。
4. 点浮窗停止键或主界面「停止当前操作」结束本轮，已开启后台待命时继续等待唤醒，撤销尚未派发的动作。已进入系统的单个手势无法撤回。人工操作前先暂停；触摸事件检测不能保证覆盖所有 OEM 和输入来源。

手机网络应自行可达所需服务。可以使用用户自己配置的 Android VPN。Wi‑Fi HTTP 代理依赖局域网代理主机，且不能假设所有客户端遵循系统代理；它不等于手机独立联网。APK 不包含代理节点、订阅、控制器密钥或 API Key。

点击首页底部「切换模型」可切换模型和服务档位，再次点开可测试当前连接。切换会结束当前会话，选择自动保存。百炼千问 4 35B-A3B（qwen4-35b-a3b）与千问 3.8 Flash（qwen3.8-flash）均关闭思考，共用百炼密钥，使用全图 0–1000 的千分位坐标，官方 DeepSeek Flash 使用发送图片的像素坐标。模型切换会同步切换动作提示、定位与回执，不用手选坐标系。千问优先使用单独配置的百炼密钥，未填写时使用已有百炼语音密钥。GPT‑6.1 Terra 默认使用标准档，选择快速档会为快轨和慢轨请求设置 `service_tier=fast`。两档均使用 `reasoning.effort=none`。快速档按标准档的两倍计费，实际速度受网络和服务负载影响。模型面板的连接测试用固定短文本检查模型是否可用，Terra 还会显示实际返回的档位。不会发送录音、真实对话或屏幕内容。切换档位会结束当前会话。

## 时间与城市

快轨、慢轨和结果核对共用手机的本地日期、星期、时间、时区和明后天的日期。设置中的「时间与城市」默认不提供位置。可以手动填写参考城市，或由用户授权大致位置。自动模式只在豆姐前台异步获取城市，定位超过 30 分钟后失效。定位不可用时提示位置未知，不根据时区推测城市。任务模型获得的是城市名称和来源，不会从此设置收到经纬度。手动更改只影响新观察，旧会话中已发送的内容仍可能留在历史里。

## 唤醒、语音输入与反馈

默认唤醒词按「你／好／豆／姐」四个音节匹配，兼容常见同音字、拼音、标点和相邻短句（间隔不超过 2.5 秒）。匹配后保留原始任务文字。自定义唤醒词可跨标点和短句，但不套用默认同音字。唤醒仍依赖云端转写，麦克风未打开或完全没有识别结果时无法触发。

**语音输入**　点头像或「语音输入」后直接说任务。麦克风在连接时就开始缓冲，音频通过桌面同一个 BailianVoice 流式发送到百炼。转写片段与最终句直接进入 Conversation.update，执行引擎可以边听边操作。一句结束仅提交转写。操作中、等待确认和完成后均可直接继续说话。「暂停操作」只暂停动作。说「再见」或点「结束语音」结束本次交互。连续收音期间音频持续发送到百炼，可能计费。

**后台待命**　主动开启后回到桌面，说「你好豆姐，打开日历」，也可先唤醒再说任务。唤醒后可连续下达指令、修改要求或直接回答问题。说「再见」或点「返回待命」才恢复唤醒词模式。浮窗停止键取消当前操作并保留待命。「关闭待命」结束收音，通知里的关闭按钮还会停止任务。待命期间音频持续发往百炼云端识别，可能计费。系统结束进程后需重新开启。闲置待命时暂停为模型采集屏幕。已授权的系统屏幕共享可通过通知单独关闭。

**文字与播报**　识别内容、阶段提示、需要确认的事项及结果显示在界面或屏幕下方。语音任务仅在得到明确结果且允许播报时自动读出摘要。没有开场白、闲聊分流或逐步讲解。语音和文字均不能切换执行屏幕。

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

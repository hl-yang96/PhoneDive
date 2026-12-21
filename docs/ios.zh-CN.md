# 从 Mac 操作 iPhone · 实验版

这条命令复用 PhoneDive 的连续观察、动作解析、跨轮防重复和过期校验。执行器通过 WebDriverAgent（WDA）读取 iPhone 画面并发送触控手势，Mac 鼠标可以继续做别的事。限单个前台 App、竖屏、点按、上下翻页和等待。尚未接入 Studio、双轨规划、输入法或跨 App 跳转。

## 先选连接方式

| 目标 | Mac 入口 | 条件 |
|---|---|---|
| 临时用鼠标控制 | [iPhone 镜像](https://support.apple.com/zh-cn/120421) | iOS 18 起，同一开启双重认证的 Apple 账户，Wi-Fi、蓝牙开启，手机锁定且在附近 |
| 查看、手动调试测试机 | [Xcode Device Hub](https://developer.apple.com/documentation/xcode/interacting-with-your-app-in-device-hub) | 设备配对后点 View Screen，具体功能受系统版本影响 |
| PhoneDive 自动操作 | [WebDriverAgent](https://github.com/appium/appium-ios/tree/main/packages/webdriveragent) | 独立启动并签名的测试运行器，屏幕解锁，HTTP 控制口与 MJPEG 图像口均可达 |

前两种方式都无需接入 PhoneDive。单独打开镜像不会启动 WDA。使用自动操作时请关闭其他控制端。

## 第一次接真机

1. 在本分支的 Python 3.10+ 虚拟环境安装项目，执行下方检查。若提示未完成初始化，打开 Xcode，完成首次启动的组件安装。检查命令不扫描手机。
2. 依照 [Apple 配对说明](https://developer.apple.com/documentation/xcode/managing-your-simulated-and-physical-devices-in-device-hub)，iOS 27 或更新版可在 Device Hub 的 + 菜单选择 Pair Nearby Device。更早版本先用数据线连接并在手机上确认信任。配对后同一 Wi-Fi 上可试无线调试，网络需支持 IPv6。
3. 仅自动化测试需要准备开发签名。按 [Apple 开发者模式说明](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device)在测试机开启开发者模式，重启并由本人确认。请勿把设备密码、Apple 账户或证书发给他人。
4. 按 [Appium 真机文档](https://appium.github.io/appium-xcuitest-driver/latest/real-device-config/)配置 WebDriverAgentRunner 的签名和唯一包名。选定本机和 WebDriverAgentRunner scheme，执行 Product → Test。保持运行器活跃，手动打开无敏感内容的目标 App。
5. 先使用本地端口转发或隔离的测试网络。WDA 的 HTTP 和 [MJPEG](https://appium.github.io/appium-xcuitest-driver/v11/guides/mjpeg/) 端口分别能操作设备和读取画面。不要暴露在公网或不可信的共享网络。Xcode 配对不会自动转发这两个端口。优先让服务只监听回环接口并转发两个端口。直连只在可信、隔离的网络上短时测试，完成后停止运行器，按需关闭开发者模式。

```bash
python -m pip install -e .
phonedive-ios doctor
# 可选，列出已配对的 iPhone 真机，核对机型、传输方式和连接状态
phonedive-ios devices
# 两个端口已转发至本机，目标 App 已打开
phonedive-ios probe --bundle com.apple.Preferences --seconds 10
# 隔离测试网示例，替换为自己的测试机地址
phonedive-ios probe --trusted-lan --host 192.168.1.25 --bundle com.apple.Preferences
```

devices 仅查询本机的配对设备列表，排除模拟器，隐藏私人设备名和标识符。多台真机会给出提醒，不自动选择。连接状态只代表开发连接，控制服务需单独检查。

probe 不创建控制会话、不向模型发图、不保存画面。帧率是本地解码后的接收频率，可能包含重复画面。p95 是帧间隔的第 95 百分位，不能用来估算点击响应或模型任务耗时。

## 受监督的模型试用

仅限无敏感内容、可安全点按的测试页面。run 会将核验后的截图和任务发给 OpenAI，会产生 API 费用。请在环境变量 OPENAI_API_KEY 或仅本人可读的 ~/.config/phonedive/openai.key 配置密钥。示例以测试机已打开时钟为前提，模型名须对应有权限的视觉模型。

```bash
phonedive-ios run --bundle com.apple.mobiletimer --steps 4 --send-screens \
  --task '打开世界时钟，列出可见城市和时间。不得编辑或添加。'
```

按 Ctrl+C 停止。若前台应用变化、发现已有会话、画面中断、尺寸不符或动作过期，驱动会拒绝动作或停止。每次触控前额外读取独立截图并复核前台 App，无法消除最后核验与系统触控之间的时间差。系统弹窗、同一 App 内的敏感按钮和通知仍可能出现，无法仅靠画面对其做权限隔离。请勿用于账户、支付或生产数据。

## 实测范围

在无用户数据的 iPhone 16 模拟器上，用 iOS 27.2、WDA 16.15.3、Mac 回环网络测试。设置页采样 6 秒收到 58 帧，输入画面 540 × 1172，9.43 fps，p95 间隔 113 ms。一次本地 OCR 校验的固定流程进入通用、下翻、上翻、返回并确认首页，耗时 7.58 秒。模拟器实测还拦截了已消费帧重放和跨页旧图。以上未使用云端模型，未计入 Android 排行榜。

真机还需核验签名、无线可达性、实际屏幕编码与坐标、断开重连、切换 App 后停机，以及同题 USB 和 Wi-Fi 的端到端速度。

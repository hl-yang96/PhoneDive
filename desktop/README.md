# PhoneDive 桌面预览版

Windows x64 请解压整个 ZIP，双击 PhoneDive.exe。Linux x86_64 请解压 tar.gz 后执行 ./PhoneDive。macOS 14 以上 Apple 芯片电脑解压后打开 PhoneDive.app。当前开发预览未经过 Apple 公证或 Windows 代码签名，请核对发布页的 SHA-256。系统不允许运行时可使用源码构建。

1. 解锁 Android，在开发者选项启用 USB 调试，连接数据线，只确认你信任的电脑。若使用多台手机，先断开其他手机，或设置 PHONEDIVE_SERIAL。遇到 Linux USB 权限问题，请按设备厂商说明安装 udev 规则，不要使用管理员身份运行整个应用。
2. 看到完整画面后可点按、拖动，右键返回。点击左侧手机会接管。首次尝试建议只打开时钟或日历。
3. 选择 DeepSeek 或 OpenAI，输入本次密钥。选择的服务商名称保存在本机，界面内输入的密钥仅保留在进程内。也支持已有的 DEEPSEEK_API_KEY、OPENAI_API_KEY 和本机已登录的 Codex CLI。语音需要 DASHSCOPE_API_KEY 及麦克风权限，Linux 可能需要安装 libportaudio2。使用云模型时，指令和必要的手机截图会交给所选模型，语音开启时音频会发往百炼，可能计费。请勿在敏感页面开启，登录、验证、支付由用户完成。
4. 关闭窗口会停止控制。桌面包自带运行时和经校验的 scrcpy 服务端，启动时使用纯视觉模式。若没有检测到 adb，请安装 [Google Platform Tools](https://developer.android.com/tools/releases/platform-tools) 并加入 PATH。

## 仅 Mac 的 iPhone 镜像实验功能

要求 [Apple iPhone 镜像](https://support.apple.com/zh-cn/120421) 可用、macOS 15 或更新版本。用相同 Apple 账户登录两台设备并完成双重认证，打开 Wi-Fi 和蓝牙，iPhone 保持锁定并放在 Mac 附近。先在苹果的镜像 App 完成连接，然后在 PhoneDive 选择 iPhone，允许屏幕录制与辅助功能。只保留一个竖屏镜像窗口，操作期间保持位置和尺寸不变。不能捕获或处于验证界面时手动接管。

画面和输入限定到系统的镜像窗口，切换平台会停止当前任务。桌面、切换器、搜索对应 Apple 的 Command-1、2、3。iOS 没有通用返回键，优先点击画面上的返回。应用可以拒绝录屏或辅助输入。模拟器几何测试无法替代 iPhone 真机验收。

## 源码

Python 3.12，安装项目及 sounddevice。Windows、Linux 另需 Tk 和 Pillow 的 ImageTk。运行 phonedive setup 准备校验过的 scrcpy 服务端，然后执行 python desktop/engine.py。macOS 使用 bash mac/build.sh 构建开发版。生成便携包需 PyInstaller，参见 desktop/freeze.py 与发布工作流。

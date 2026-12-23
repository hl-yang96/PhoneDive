# PhoneDive 原生 Mac 窗口

连接一台已授权 USB 调试的 Android 手机。Mac 需要 macOS 14 或更新版本、Xcode 命令行工具、ADB 和 Python 3.10+。在项目根目录运行以下命令。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install '.[voice]'
phonedive setup
phonedive doctor
PYTHON="$VIRTUAL_ENV/bin/python" bash mac/build.sh
open build/PhoneDive.app
```

这个开发版会直接使用构建时的 Python 和源代码目录。移动目录后需要重新构建。多台设备时在构建前设置 PHONEDIVE_SERIAL。关闭其他占用手机的控制器。

## 输入与接管

- 手机可以停在任意普通页面。左侧镜像支持点击、双击、长按、拖动和滚轮。手动接管会让尚未下发的旧操作失效。
- 在底部输入文字后按回车，或点麦克风开始连续语音。可以改口、接着问或手动换页。答复后仍能继续说。点叉结束当前操作和收音。
- 右侧查看实时转写、操作和答复。间隔按相邻派发的时间计算，是否生效以手机画面为准。系统权限、登录和验证需要本人处理。
- 断开 USB 后窗口会重试连接。重连后请重新说出意图，避免执行断连前留下的动作。

## 数据与配置

文字和语音两种模式均使用 DeepSeek。可将密钥保存到仅本人可读的 `~/.config/phonedive/deepseek.key`，或在 macOS 钥匙串中使用服务 `org.phonedive.mac`、账户 `DEEPSEEK_API_KEY`。语音使用百炼配置 `~/.bailian/config.json` 中的 `api_key`。也可从已经设置 DEEPSEEK_API_KEY 和 DASHSCOPE_API_KEY 的终端直接启动 `build/PhoneDive.app/Contents/MacOS/PhoneDive`。请勿将密钥放进仓库。

麦克风开启后会将声音流发送给百炼。操作期间，屏幕图像、可启动应用名称、对话和操作记录会发送给 DeepSeek 用于决策、核对和整理历史。较长会话保留开头观察、最近画面和异步摘要。摘要可能遗漏细节。不要展示敏感信息。窗口不会自动将操作录屏保存到磁盘。

# 后台待命与副屏执行

**后台待命**只控制收音。点首页的后台待命并确认后，应用返回桌面。音频持续发送给百炼识别唤醒词，可能计费。说「你好豆包」开始任务对话。「拜拜」结束本轮并回到待命，通知里的关闭麦克风会彻底停止。直接点开启通话无需唤醒词。

**后台执行**选择操作目标。可通过文字使用，完全不需要麦克风。本版本参考 [Droidance](https://github.com/YbbLab/Droidance) 的独立显示思路，通过电脑上已授权的 [scrcpy 虚拟屏](https://github.com/Genymobile/scrcpy/blob/master/doc/virtual_display.md) 建立副屏。手机仍使用自己的无障碍服务和 PhoneDive 引擎。开发者选项只授权你信任的电脑。

1. 在电脑安装 Android Platform Tools、[scrcpy 5](https://github.com/Genymobile/scrcpy/releases) 和 Python 3。打开 USB 调试，在手机确认授权，使用 adb devices 确认设备号。打开豆姐并连接无障碍。
2. 在仓库根目录运行下方命令。替换 SERIAL，不带 --app 时由系统显示副屏启动器。启动器为空时换成手机上已安装的应用包名。保留电脑连接。也可直接使用第二行的 scrcpy 命令，二选一。

```sh
python3 tools/secondary_display.py --serial SERIAL --app com.google.android.deskclock
scrcpy -s SERIAL --force-adb-forward --new-display=576x1280/224 --no-audio --no-clipboard-autosync --max-fps=12
```

3. 在豆姐输入「在后台执行，打开时钟，告诉我现在几点」。同一会话继续用上一个屏幕。「前台执行」切回手机主屏。语音等待句子结束，以免「打开时钟，在后台执行」在听完后半句前就点到主屏。
4. 接管先暂停助手。用 --headless 可以隐藏预览并把视频流丢弃，不保存录像。结束后关闭预览或按 Ctrl+C。在共享设备上先取得自己的控制时段，用完关闭调试授权。

## 适用范围

- 实验功能。仅识别一块名为 scrcpy 或 PhoneDive Workspace 的已连接副屏。不要连接来历不明的显示设备。断开后不自动降级到主屏，重连后明确说「后台执行」。
- 副屏采用指定 displayId 的无障碍截图、点击和输入。截图受系统限速约束。返回只尝试应用内明确标注的返回按钮，不转发系统级主页和最近任务指令。部分应用会拒绝副屏或复用前台实例，请避免在两个屏幕操作同一个应用。系统键盘、声音、通知和登录状态可能共享，副屏不提供账号隔离。
- Android 15 模拟器已测试副屏截图、点击、启动、读时钟、断连。尚未证明不同机型及长任务与前台等效。普通应用自行创建的虚拟屏在测试系统上不能直接启动其他应用。当前没有脱离电脑的特权服务，也不自动修改系统权限。

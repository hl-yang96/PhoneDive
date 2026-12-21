# Mandarin voice · 普通话语音操作

Optional offline speech recognition on the Mac. The agent still sends the task text and selected phone images to its configured model. The microphone starts only on a button press or shortcut. Escape cancels future work. An already launched app stays open.

```bash
python -m pip install '.[bench,voice]'
phonedive setup
phonedive-voice setup
phonedive-studio --package com.douban.frodo --companion com.sankuai.movie
```

首次安装从 [sherpa-onnx 上游](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models)下载普通话 Zipformer 2025-06-30 模型，约 567 MiB，校验 SHA-256 后只提取模型和词表。也可用 `phonedive-voice setup --archive FILE` 离线安装。模型权重单独下载，请查阅[上游模型](https://huggingface.co/yuekai/icefall-asr-multi-zh-hans-zipformer-large)的使用条件。

先解锁设备、手动打开指定应用的公开页面，并允许终端或启动器访问 Mac 麦克风。首次等“正在听”再说话。

- 点“语音指令”说一句，检测到停顿自动提交，也可点“结束并执行”。按住 Ctrl + 空格说话时，松开才提交。系统输入法占用快捷键时用按钮。最长 60 秒，长停顿可能截断任务。
- 双应用时可选“说完前允许切换 App”。在豆瓣榜单说“帮我打开猫眼，查一下明天晚上的电影”。同一目标在两条连续的变化转写中出现，才可提前请求切换。只有[明确支持的名称](../src/phonedive/voice.py)和启动时指定的包才有效。查询、输入和点击等待最终转写。停顿、同音字和改口仍可能导致误操作。Esc 立即取消后续任务，无法撤回已发出的触控。
- 自动模式每次听一句，执行过程中不持续监听。停止词只在录音期间有效。语音可直接触发任务，勿在有其他人说话、账号或交易页面使用。没有声纹认证。原始音频不写文件，识别后的文字与所需画面按普通任务发给模型。

## 与 Freefall 的关系

[Freefall 的连续语音](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/audio/voice.py)在说话时检查片段，请决策器判断是否对助手说话、请求是否完整。[CLI](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/cli.py)可从片段启动并收取最终转写。[按住说话](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/audio/early.py)可在短暂停顿预转写，续说后丢弃早期结果。PhoneDive 自行实现本地增量识别，提前动作范围缩到切换已获准应用。与 [Skydive 的原生音视频输入](https://openai.com/index/meet-skydive/)有架构差异。

## 验证记录

- 在 Freefall 67d3757 上运行 test_voice_e2e、test_voice_partial_cancel、test_early_stt、test_planner_repeats 四个上游测试文件，92 项通过。其离线测试使用预录转写及替身。没有据此推算两者语音速度差。
- 在本地试了三款流式模型，选定的中文模型在八句 macOS Tingting 合成语音探针中仍有携程、杭州等识别错误。用 `phonedive-voice check --wav FILE` 可对单声道、16 kHz、PCM16 WAV 检查转写，不操作手机。输出秒数是音频位置。
- 真实小米手机，使用合成音频替代麦克风。第一次屏幕熄灭，未切换。重跑“帮我打开猫眼，查一下明天晚上的电影”，3.27 秒发起切换流程，5.56 秒音频输入结束，6.76 秒检查到猫眼前台。下游电影查询用前台断言替代，未验收排片结果。核对截图发现是开屏广告，随后增加广告等待和超时。另一次“帮我打开豆瓣”4.67 秒确认目标前台，截图可见榜单。数字取自增加广告判定前，包含回放调度，已预载模型。
- Chrome 中实测点击、按住、松开、Esc 及转写显示，自动化用例另覆核改口、等待和重复动作保护。未在真实麦克风和噪声下对比识别率或端到端延迟。
- 加入开屏等待后，猫眼曾在切换中短暂无焦点，程序停止，没有误报成功。改成在 12 秒窗口内只等待短暂无焦点、保持对陌生窗口的拦截。复测“帮我打开豆瓣”4.14 秒、“帮我打开猫眼”4.73 秒，核对截图分别为电影榜和热映页。复测时 App 已启动过，不能据此估计冷启动广告耗时。

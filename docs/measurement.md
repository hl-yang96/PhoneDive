# What the numbers measure · 速度与成本

## 速度

[三题原始对照](../bench/live/fixed-pairs.json)和[验收数据](../bench/live/fixed-pairs-events.json)覆盖一次性文本输入到答案交付。用总秒数相除，901.70 ÷ 248.91 ≈ 3.62。每题一次，指定起点，两种服务入口。一次成功配对不能给出重试后的期望成本。复算请运行 `python bench/live/recheck.py fixed-pairs`。

[三个控制器实验](../bench/live/phone-compare/README.md)使用 Android 真机和移植的控制循环，统一了触摸接口和观察尺寸。没有运行桌面产品控制模拟器。在跨页四片题上，PhoneDive final 也未通过，换成 deep 才有两次完整通过。另一条路线查询做过 Skydive 加真机投屏的观察，预测路线约 70 秒可见，PhoneDive 约 85 秒可见。没有捕获 Skydive 的最终文字，任务与上表不同，不能用来估算成品性能占比。

## 图像传输

[测量脚本](../bench/live/phone-compare/payload.py)读取 r2 留存的 11 帧，逐张解码，分别以原尺寸、居中贴入纯色画布两种方式用 Pillow 12.3.0 编成 JPEG，质量均为 89。原图含 App 内容，仅发布[汇总](../bench/live/phone-compare/payload.json)。可以换一组自有 576×1280 竖屏 JPG 重做。

```bash
python bench/live/phone-compare/payload.py PRIVATE_FRAMES
```

|同样大小的手机内容|手机帧|桌面画布|
|---|---:|---:|
|像素|737,280|2,621,440|
|有效矩形占比|100%|28.125%|
|合计 JPEG 字节|1,185,205|1,512,695|

节省 21.65% 的编码字节。仅比较送图前的构图选择。未测网络协议、真实桌面编码、API 缩放或模型计费。裁剪到手机窗口可消除边框开销。没有假设其他项目都抓取整个桌面。

## 费用

`python bench/live/twin/report.py` 中 f1、f2r、f3、f4 的已有回执，按 [Terra 标准价格](https://developers.openai.com/api/docs/models/gpt-6.1-terra)估算。每百万 token 以普通输入 $1、缓存命中 $0.05、30 分钟缓存写入 $1.25、输出 $5 计，输入三类互斥。执行 $0.081430，规划 $0.009763，复核 $0.036753，共 $0.127946。执行有 57 次发送、46 份回执。这是已收到部分的合计，缺失部分未按零计价。与豆瓣移植题为不同实验。

[同题复测](../bench/live/phone-compare/HOWTO.md)使用新版 trial.py 后，执行下方命令。HTTP 请求体大小包括图片、提示和历史，不含响应、请求头和网络封装。缺少完整回执时只列已知部分。老轨迹显示 unmetered。

```bash
python bench/live/phone-compare/cost.py PRIVATE_RUN/trace.jsonl
```

下一次横评须固定模型、清晰度、内容、起点、任务预算和验收，交替顺序。比较完整任务的中位耗时、通过率、总花费除以成功次数，保留失败轮和取消的费用。单列订阅额度，避免与 API 美元混算。

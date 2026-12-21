# 在 Android 真机上对比三个控制器

这个目录里的脚本用于有人监督的公开页面测试。上游代码另行安装，测试前应检查来源和版本。需要已授权的 USB Android、已安装豆瓣、已准备好 PhoneDive 的 scrcpy 服务端和本地视觉检查器、Python 3.12、PyAV、HTTP/2 客户端，以及运行 Linger 所需的 Node。测试会调用收费 API，遮盖系统栏后的屏幕内容会发送给 OpenAI。只在已核对的公开界面运行，设备需独占。共享设备先遵循设备所有者的外层租约流程。PhoneDive 自带文件锁只协调本地进程。

1. 按项目说明安装 PhoneDive。将 Freefall 源码固定在 [67d3757](https://github.com/walidboulanouar/freefall/tree/67d375713405aab12cea4bc5eadab121d822af71)，把它的 src 加到 PYTHONPATH。将 Linger-Skydive 固定在 [164633a](https://github.com/simplexai-labs/linger-skydive/tree/164633a768dede6188d320dd5f0758ea2822527c)，用 TypeScript 6.0.3、@types/node 26.0.1 编译 packages/core/tsconfig.build.json，设置 LINGER_CORE 指向产物 packages/core/dist/index.js 的绝对路径。
2. 在受保护的环境里设置 OPENAI_API_KEY。下例从本目录运行，PRIVATE 指向版本库之外的私有工作目录，SERIAL 是已授权设备。监督者检查前台、账号、VPN、系统语言、榜单日期、初始位置和遮挡，打开一周口碑电影榜顶部。采集参考后查看 screen.png，确认页面正确。
3. 每次仅运行一个控制器。验证出现或界面异常立即停止。每轮手动回到同一榜单顶部，确认没有筛选或搜索历史变动。禁止清应用数据。改变题目或榜单时重新核对正确答案。使用不同的输出目录，保留失败轮。

```bash
python reference.py --serial "$SERIAL" --board-date 12-18 "$PRIVATE/ref"
python trial.py final "$PRIVATE/run01" trio --serial "$SERIAL" --reference "$PRIVATE/ref" --apply
```

模式 old 使用同一版运行时关掉新功能，原始实测使用改造前冻结的源码。final 开启 socket 返回、取证及交接。deep 只在最后看原图做综合判断时启用低强度推理。ff 和 linger 使用上游核心循环。题目选 trio、alt 或 hold。检查 answer.txt、trace.jsonl、每张图和 capture.mp4，不能仅看框架的 done。三个题目要求逐一看详情，答案中的第一位导演必须与信息页逐字一致。初始标记 guest 是操作员约定，程序不验证账号身份。运行过程会缓存图片，确认无隐私后才能分享。所附运行结果只含统计。

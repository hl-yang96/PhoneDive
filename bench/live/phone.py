"""Codex terminal tool. No document, state, or answer access."""

import json
import socket
import sys
from pathlib import Path

with socket.socket(socket.AF_UNIX) as s:
    s.connect("phone.sock")
    s.sendall(json.dumps(sys.argv[1:]).encode() + b"\n")
    result = json.loads(s.makefile("rb").readline())
    if result.get("syntax"):
        print("指令格式无效，未发送到手机。可重新截图后选择 T x y、N、P、B、W、W 1至5、I 搜索词或 A 编号。")
        sys.exit(0)
    if "remaining" in result:
        print("剩余秒数", result["remaining"], "，剩120秒优先交付，剩60秒立即答复。")
    if result.get("stale"):
        print("画面更新，旧点击未发出。请查看新截图，按新状态继续，勿重放旧坐标。")
    elif result.get("refused"):
        print("上条操作未执行。已重新截图，请核对新画面后另作判断，勿反复发送相同命令。")
    if "error" in result:
        raise SystemExit(result["error"])
    if "value" in result:
        print(result["value"])
    print(*[str(Path(x).resolve()) for x in result["images"]], sep="\n")

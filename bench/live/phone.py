"""Codex terminal tool. No document, state, or answer access."""

import json
import socket
import sys
from pathlib import Path

with socket.socket(socket.AF_UNIX) as s:
    s.connect("phone.sock")
    s.sendall(json.dumps(sys.argv[1:]).encode() + b"\n")
    result = json.loads(s.makefile("rb").readline())
    if "error" in result:
        raise SystemExit(result["error"])
    if "value" in result:
        print(result["value"])
    print(*[str(Path(x).resolve()) for x in result["images"]], sep="\n")

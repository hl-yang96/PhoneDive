"""Shared translations for opted-in, multi-app Android comparisons."""

import time

from phonedive.duplex import parse
from phonedive.voice import LABELS


def convert(verb, text, apps):
    if verb == "open":
        for index, package in enumerate(apps):
            if text == package or text == LABELS.get(package, package):
                return f"A {index}"
    if verb == "type":
        cmd, note = parse("I " + text)
        if not note and cmd == "I " + text:
            return cmd
    raise ValueError("not an authorized input")


def with_clock(messages, deadline):
    if deadline is None:
        return messages
    left = max(0, int(deadline - time.monotonic()))
    rule = (
        "Android 单步控制。以下移动端约束优先于桌面批命令示例。"
        '只输出原协议，允许先写 note "已核实的事实"，随后只发一个手机动作并立即结束生成，等待新图。'
        '切换应用必须 open "白名单中的完整包名"，后退 press escape，垂直翻页 scroll X Y 0 DY。'
        "任何操作包括 wait 都不能与 done 同轮。先核对任务各部分，缺项时继续在允许范围内查询。"
        '遇验证、风险或权限阻碍不要尝试绕过。时间不足、受阻或已完成时，单独一行输出 done "中文答复和未核实项"。'
        "仅在明确聚焦普通搜索栏时输入一个公开检索词，地名分开输入，不输入路径或换行，"
        "不要复合命令。优先核对所有来源。字符串用英文双引号，内容不换行、不含英文双引号。"
    )
    if left <= 90:
        rule += "现在停止动作，直接用 done 交付已有证据和缺项。"
    return [
        *messages,
        {"role": "system", "content": rule},
        {"role": "user", "content": f"剩余 {left} 秒。预留最后 90 秒写答复。"},
    ]


class ActionFence:
    """Keep leading notes. Drain but never dispatch stale same-frame tails."""

    def __init__(self):
        self.partial = ""
        self.closed = False
        self.discarded = False

    def feed(self, delta):
        keep = []
        for part in delta.splitlines(keepends=True):
            if self.closed:
                self.discarded |= bool(part.strip())
                continue
            keep.append(part)
            self.partial += part
            if part.endswith(("\n", "\r")):
                words = self.partial.split(maxsplit=1)
                self.closed = bool(words and words[0] not in ("note", "say"))
                self.partial = ""
        return "".join(keep)


def search_focus(raw, package, height):
    """Only expose a non-secret top search field to the upstream focus check."""
    import re
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(
            raw[raw.index(b"<?xml") : raw.rindex(b"</hierarchy>") + 12]
        )
    except (ValueError, ET.ParseError):
        return None
    nodes = list(root.iter("node"))
    focus = [n for n in nodes if n.get("focused") == "true"]
    if len(focus) != 1:
        return None
    field = focus[0]
    if (
        field.get("class") != "android.widget.EditText"
        or field.get("password") != "false"
        or field.get("package") != package
        or field.get("enabled") != "true"
        or field.get("visible-to-user", "true") != "true"
    ):
        return None
    boxes = re.findall(r"-?\d+", field.get("bounds", ""))
    if len(boxes) != 4 or not 0 < int(boxes[1]) < int(boxes[3]) <= height * 0.23:
        return None
    if not any(
        n.get("package") == package
        and re.search(
            "搜索|搜地点|输入起点|输入终点|找影院|search",
            n.get("text", "") + " " + n.get("resource-id", ""),
            re.IGNORECASE,
        )
        for n in nodes
    ):
        return None
    return {
        "role": "AXTextField",
        "id": field.get("resource-id", ""),
        "label": field.get("content-desc", "")[:80],
    }

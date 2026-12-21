"""Supervised local Android delivery. Never send note screens to the model."""

import asyncio
import re
import subprocess
import time
import xml.etree.ElementTree as ET

from phonedive.device import Phone

PKG = "com.miui.notes"
EDITOR = PKG + "/.ui.activity.EditActivity"


def itinerary(text):
    if not 150 <= len(text) <= 6500 or not all(
        word in text for word in ("国贸", "赛里木湖", "北京")
    ):
        return False
    return not re.search(
        r"sk-proj-|\b1[3-9]\d{9}\b|https?://|[\x00-\x08\x0b-\x1f]", text
    )


def tree(phone):
    phone.check()
    raw = subprocess.check_output(
        ["adb", "-s", phone.serial, "exec-out", "uiautomator", "dump", "/dev/tty"],
        timeout=15,
    )
    phone.check()
    return ET.fromstring(raw[raw.index(b"<?xml") : raw.rindex(b"</hierarchy>") + 12])


def check_empty(phone, root):
    if phone.window.split()[-1] not in (
        EDITOR,
        PKG + "/" + PKG + ".ui.activity.EditActivity",
    ):
        raise RuntimeError("not a new note editor")
    edits = [
        e for e in root.iter("node") if e.get("class") == "android.widget.EditText"
    ]
    if not edits or any(
        e.get("text", "").strip()
        not in (
            "",
            "标题",
            "输入标题",
            "开始输入",
            "正文",
            "请输入内容",
            "输入正文",
            "记事",
            "笔记内容",
        )
        for e in edits
    ):
        raise RuntimeError("cannot prove editor is empty")
    if sum(e.get("focused") == "true" for e in edits) != 1:
        raise RuntimeError("editor not focused")


def contains(root, text):
    clean = lambda x: "".join(x.split())
    return any(clean(text) in clean(e.get("text", "")) for e in root.iter("node"))


def deliver(device, text, mode, out, log):
    if not itinerary(text):
        log("delivery_withheld", reason="insufficient_or_sensitive")
        return
    phone = Phone(device.p.serial, PKG)
    device.focus()
    title = "赛里木湖跨年 · " + ("普通链路" if mode == "codex" else "PhoneDive")
    body = title + "\n" + text.strip()
    log("note_begin")
    device.p.adb(
        "shell",
        "am",
        "start",
        "-W",
        "-a",
        "android.intent.action.INSERT_OR_EDIT",
        "-t",
        "vnd.android.cursor.item/text_note",
        "-p",
        PKG,
    )
    time.sleep(0.8)
    phone.check()
    phone.png().save(out / "editor.png")
    initial = tree(phone)
    check_empty(phone, initial)
    device.v.clipboard(body)
    phone.check()
    phone.adb("shell", "input", "keyevent", "279")
    time.sleep(0.75)
    phone.check()
    phone.png().save(out / "pasted.png")
    if not contains(tree(phone), body):
        raise RuntimeError("full paste requires review")
    log("note_pasted", chars=len(body))
    for _ in range(2):
        phone.check()
        phone.adb("shell", "input", "keyevent", "4")
        time.sleep(0.7)
        phone.window = None
        phone.check()
        phone.png().save(out / "delivery-state.png")
        if "NotesListActivity" in phone.window:
            break
        if "EditActivity" not in phone.window or not contains(tree(phone), body):
            raise RuntimeError("unexpected save surface")
    if "NotesListActivity" not in phone.window:
        raise RuntimeError("check save manually")
    candidates = [
        e for e in tree(phone).iter("node") if e.get("text", "").startswith(title)
    ]
    if len(candidates) != 1:
        raise RuntimeError("expected unique new title")
    x, y, r, b = map(int, re.findall(r"\d+", candidates[0].get("bounds", "")))
    phone.check()
    phone.adb("shell", "input", "tap", str((x + r) // 2), str((y + b) // 2))
    time.sleep(0.7)
    phone.window = None
    phone.check()
    phone.png().save(out / "reopened.png")
    if "EditActivity" not in phone.window or not contains(tree(phone), body):
        raise RuntimeError("readback not verified")
    log("note_verified", chars=len(body))
    time.sleep(2)


async def save_new(device, text, mode, out, log):
    await asyncio.to_thread(deliver, device, text, mode, out, log)

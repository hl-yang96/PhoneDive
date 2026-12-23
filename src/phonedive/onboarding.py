"""Non-secret native setup and read-only CLI/device diagnostics.

Authentication stays with the official Codex CLI. No auth cache is inspected.
"""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

SOURCES = ("codex", "openai", "deepseek")
API_ENGINES = ("terra", "astra", "sol", "gpt-live", "live-video")


def config_dir():
    explicit = os.getenv("PHONEDIVE_CONFIG_DIR")
    return Path(explicit) if explicit else Path.home() / ".config/phonedive"


def settings_path():
    explicit = os.getenv("PHONEDIVE_SETTINGS")
    return Path(explicit) if explicit else config_dir() / "native.json"


def load_settings():
    try:
        value = json.loads(settings_path().read_text(encoding="utf-8")[:8192])
        if not isinstance(value, dict) or value.get("source") not in SOURCES:
            return {}
        engine = value.get("engine", "terra")
        return {"source": value["source"], "engine": engine if engine in API_ENGINES else "terra"}
    except (OSError, ValueError, TypeError):
        return {}


def save_selection(source, engine="terra"):
    if source not in SOURCES or engine not in API_ENGINES:
        raise ValueError("unsupported source")
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Only these enums are persisted. Never store credentials or device IDs.
    value = dict(source=source, engine=engine)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        temporary = Path(f.name)
        try:
            os.chmod(temporary, 0o600)
            json.dump(value, f)
            f.flush()
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def initial_selection(deepseek=False):
    engine = os.getenv("PHONEDIVE_ENGINE", "")
    if engine == "codex":
        return "codex", "codex", "environment"
    if engine in API_ENGINES:
        return "openai", engine, "environment"
    if engine == "deepseek":
        return "deepseek", None, "environment"
    saved = load_settings()
    if saved:
        source = saved["source"]
        return source, "codex" if source == "codex" else saved["engine"] if source == "openai" else None, "saved"
    return ("deepseek", None, "existing") if deepseek else ("", None, "none")


def key_file(name):
    return config_dir() / (name + ".key")


def existing_key(name):
    variable = {"openai": "OPENAI_API_KEY", "deepseek": "DEEPSEEK_API_KEY"}[name]
    value = os.getenv(variable, "").strip()
    if value:
        return value
    try:
        return key_file(name).read_text(encoding="utf-8")[:8192].strip()
    except (OSError, UnicodeError):
        return ""


def find_codex():
    # The model adapter owns executable discovery, including Finder's PATH.
    from .codex_native import find_codex as locate

    return locate()


def codex_environment():
    env = os.environ.copy()
    for name in ("OPENAI_API_KEY", "CODEX_API_KEY"):
        env.pop(name, None)
    return env


def codex_status():
    status = dict(installed=False, authenticated=False, auth_kind="none", state="missing", reason="安装官方 Codex CLI（npm install -g @openai/codex）后刷新；安装说明：https://developers.openai.com/codex/cli/。也可选择已有 API 配置。")
    try:
        binary = find_codex()
    except (ImportError, OSError):
        binary = None
    if not binary:
        return status
    status["installed"] = True
    try:
        reply = subprocess.run([binary, "login", "status"], capture_output=True, text=True, timeout=6, env=codex_environment())
        # Output can contain account/key details. Classify and discard it.
        output = (reply.stdout + reply.stderr).lower()
        if reply.returncode == 0 and "chatgpt" in output:
            status.update(authenticated=True, auth_kind="chatgpt", state="ready", reason="使用本机 Codex 的 ChatGPT 登录；不需要 OpenAI API Key，额度遵循账号方案。")
        elif reply.returncode == 0 and ("api key" in output or "api-key" in output):
            status.update(authenticated=True, auth_kind="api_key", state="api_key", reason="Codex 当前采用 API Key 登录。推荐来源需要官方 ChatGPT 登录，不会自动使用 API 计费。")
        elif reply.returncode == 0:
            status.update(auth_kind="unknown", state="unknown", reason="无法确认 Codex 的 ChatGPT 登录方式，请通过官方 CLI 检查后刷新。")
        else:
            status.update(state="signed_out", reason="请点击登录并使用 Codex，完成官方 ChatGPT 登录后刷新。")
    except subprocess.TimeoutExpired:
        status.update(state="timeout", reason="Codex 登录状态检查超时，可刷新重试；已有登录未改动。")
    except (OSError, UnicodeError, subprocess.SubprocessError):
        status.update(state="unavailable", reason="暂时无法检查 Codex，请确认官方 CLI 可运行后重试。")
    return status


def launch_codex_login(*, terminal=True):
    """User-authorized official login; never capture its OAuth URL or code."""
    binary = find_codex()
    if not binary:
        return False
    if not terminal:
        return subprocess.run([binary, "login"], env=codex_environment(), check=False).returncode == 0
    if sys.platform != "darwin":
        return False
    path = settings_path().parent / "codex-login.command"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text("#!/bin/bash\nexec env -u OPENAI_API_KEY -u CODEX_API_KEY " + shlex.quote(binary) + " login\n", encoding="utf-8")
    path.chmod(0o700)
    subprocess.run(["open", "-a", "Terminal", str(path)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
    return True


def find_adb():
    binary = shutil.which("adb")
    if binary:
        return binary
    folders = [os.getenv("ANDROID_HOME"), os.getenv("ANDROID_SDK_ROOT"), Path.home() / "Library/Android/sdk", Path.home() / "Android/Sdk"]
    for folder in folders:
        if folder:
            binary = shutil.which("adb", path=str(Path(folder) / "platform-tools"))
            if binary:
                return binary
    return None


def device_status(serial=None):
    """Return public guidance and a private selected serial separately."""
    public = dict(state="adb_missing", connected=False, count=0, selected=bool(serial), steps=["安装 Android SDK Platform-Tools，并将 adb 加入 PATH 或设置 ANDROID_HOME。"])
    binary = find_adb()
    if not binary:
        return public, None
    # Phone/Video use adb by name; reuse this executable's directory, without
    # restarting a healthy ADB server or modifying any Android settings.
    folder = str(Path(binary).parent)
    if not shutil.which("adb"):
        os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")
    try:
        reply = subprocess.run([binary, "devices"], capture_output=True, text=True, timeout=6)
        if reply.returncode:
            raise OSError
    except (OSError, subprocess.SubprocessError, UnicodeError):
        public.update(state="adb_error", steps=["无法读取 ADB 状态；检查 Platform-Tools 和 USB 连接后重试，无需清除应用数据。"])
        return public, None
    rows = [line.split()[:2] for line in reply.stdout.splitlines() if len(line.split()) >= 2 and not line.startswith("List of devices") and not line.startswith("*")]
    public["count"] = len(rows)
    ready = [s for s, state in rows if state == "device"]
    choice = next((state for s, state in rows if s == serial), None) if serial else None
    if not serial and len(ready) == 1:
        serial, choice = ready[0], "device"
    elif not serial and len(ready) > 1:
        public.update(state="multiple", steps=["检测到多台已授权设备；请只保留一台，或用 PHONEDIVE_SERIAL 明确选择后重新打开。"])
        return public, None
    if choice == "device":
        public.update(state="ready", connected=True, selected=True, steps=[])
        return public, serial
    states = [state for _, state in rows]
    if choice == "unauthorized" or (not serial and "unauthorized" in states):
        public.update(state="unauthorized", steps=["解锁手机，在 USB 调试确认框中由你选择允许。", "若尚未启用：设置→关于手机→多次点击版本号，进入开发者选项后手动开启 USB 调试。"])
    elif choice == "offline" or (not serial and "offline" in states):
        public.update(state="offline", steps=["设备处于离线状态；检查数据线、解锁手机，必要时重新插接后等待自动重试。"])
    else:
        public.update(state="not_connected", steps=["用支持数据传输的 USB 线连接 Android 手机并解锁。", "在开发者选项手动开启 USB 调试，出现授权框时由你确认；程序不会替你更改设置。"])
    return public, None

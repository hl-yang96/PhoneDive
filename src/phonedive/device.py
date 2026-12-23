import contextlib
import hashlib
import io
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

from filelock import FileLock
from PIL import Image

from .focus_pipe import FocusPipe

CACHE = Path(os.getenv("PHONEDIVE_HOME", str(Path.home() / ".phonedive")))
JAR = CACHE / "scrcpy-server-v5.0.1"
DIGEST = "764eb6f79811d5211fe9df341120882ba9994c7a61b897d7bf3fb662e53bc536"
URL = "https://github.com/Genymobile/scrcpy/releases/download/v5.0.1/" + JAR.name
LICENSE_VIEW = "com.android.htmlviewer/com.android.settings.SettingsLicenseActivity"


def verify(data):
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise RuntimeError("scrcpy server checksum mismatch")


def server(fetch=False):
    if not JAR.exists():
        if not fetch:
            raise RuntimeError("run phonedive setup first")
        CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
        with urllib.request.urlopen(URL, timeout=30) as r:
            data = r.read(2_000_000)
        verify(data)
        with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
            tmp.write(data)
        os.replace(tmp.name, JAR)
    verify(JAR.read_bytes())
    return JAR


HOME_PACKAGES = frozenset(
    {"com.miui.home", "com.android.launcher3", "com.google.android.apps.nexuslauncher"}
)


def foreground(serial, *, allow_home=False):
    raw = subprocess.check_output(
        ["adb", "-s", serial, "shell", "dumpsys", "window", "displays"],
        timeout=8,
        text=True,
    )
    hits = re.findall(r"mCurrentFocus=Window\{([^}]+)", raw)
    component = hits[0].split()[-1] if len(hits) == 1 else ""
    pkg = component.split("/")[0]
    if (
        "/" not in component
        or pkg
        in {
            "com.android.systemui",
            "com.android.settings",
        }
        or (not allow_home and pkg in HOME_PACKAGES)
    ):
        raise RuntimeError("Unlock the device and open a public app page first")
    return pkg


def select(serial):
    if not shutil.which("adb"):
        folders = [
            os.getenv("ANDROID_HOME"),
            os.getenv("ANDROID_SDK_ROOT"),
            Path.home() / "Library/Android/sdk",
            Path.home() / "Android/Sdk",
        ]
        for folder in folders:
            if folder and shutil.which(
                "adb", path=str(Path(folder) / "platform-tools")
            ):
                os.environ["PATH"] = (
                    str(Path(folder) / "platform-tools")
                    + os.pathsep
                    + os.environ.get("PATH", "")
                )
                break
    try:
        raw = subprocess.check_output(["adb", "devices"], timeout=8, text=True)
    except FileNotFoundError as e:
        raise RuntimeError(
            "Install Android SDK Platform Tools or set ANDROID_HOME"
        ) from e
    devices = [s.split()[0] for s in raw.splitlines() if s.split()[1:2] == ["device"]]
    if serial is None and len(devices) == 1:
        return devices[0]
    if serial not in devices:
        if not devices:
            raise RuntimeError(
                "Start an Android emulator or unlock a phone and authorize USB debugging in the device prompt"
            )
        raise RuntimeError("Choose --serial from: " + ", ".join(devices))
    return serial


class NoFocus(RuntimeError):
    """No foreground app yet. Only observe, never inject in this state."""


class PermissionOverlay(RuntimeError):
    """Android is asking the operator for permission. Never interact with it."""

    def __init__(self):
        # Preserve the generic overlay handling used by existing callers.
        super().__init__("unexpected app or overlay")


class Phone:
    def __init__(self, serial, package):
        self.serial = serial
        self.package = package
        self.window = None
        self._focus_pipe = None

    @contextlib.contextmanager
    def lease(self):
        CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
        with FileLock(
            str(CACHE / (hashlib.sha256(self.serial.encode()).hexdigest() + ".lock")),
            timeout=0,
        ):
            if os.getenv("PHONEDIVE_AUDIT_PIPE") != "1" or os.name != "posix":
                yield
                return
            with contextlib.closing(FocusPipe(self.serial)) as pipe:
                self._focus_pipe = pipe
                try:
                    yield
                finally:
                    self._focus_pipe = None

    def probe(self):
        """Borrow the transport, never the executor's window state."""
        other = Phone(self.serial, self.package)
        other._focus_pipe = self._focus_pipe
        return other

    def adb(self, *args):
        return subprocess.check_output(
            ["adb", "-s", self.serial, *args], stdin=subprocess.DEVNULL, timeout=8
        )

    def check(self):
        pipe = self._focus_pipe
        data = (
            pipe.read() if pipe else self.adb("shell", "dumpsys", "window", "displays")
        )
        raw = data.decode(errors="replace")
        hits = re.findall(r"mCurrentFocus=Window\{([^}]+)", raw)
        if not hits and "mCurrentFocus=null" in raw:
            raise NoFocus("no focused window")
        if len(hits) != 1:
            raise RuntimeError("ambiguous window, locked or overlay")
        component = hits[0].split()[-1]
        if (
            component.endswith(".GrantPermissionsActivity") and "/" in component
        ) or component.startswith(
            "com.miui.securitycenter/com.miui.permcenter.permissions.SystemAppPermission"
        ):
            raise PermissionOverlay()
        if component.split("/")[0] != self.package or "/" not in component:
            raise RuntimeError("unexpected app or overlay")
        if self.package == "com.android.htmlviewer" and component != LICENSE_VIEW:
            raise RuntimeError("expected system licenses")
        if self.window is not None and hits[0] != self.window:
            raise RuntimeError("window replaced")
        self.window = hits[0]

    def screen_size(self, video_size):
        """Read logical geometry only. Require a match with the live video aspect."""
        try:
            data = self.adb("shell", "wm", "size").strip()
        except (OSError, subprocess.SubprocessError):
            data = b""
        match = re.fullmatch(
            rb"Physical size: (\d+)x(\d+)(?:\s+Override size: (\d+)x(\d+))?", data
        )
        if match:
            w, h = map(int, match.groups()[2:] if match[3] else match.groups()[:2])
            vw, vh = video_size
            if (
                0 < vw <= w <= 32768
                and 0 < vh <= h <= 32768
                and abs(w * vh - h * vw) <= 8 * max(w, h)
            ):
                return w, h
        # Rotated, custom ROM, ambiguous geometry or failed query.
        return self.png().size

    def png(self):
        return Image.open(io.BytesIO(self.adb("exec-out", "screencap", "-p"))).convert(
            "RGB"
        )

    def send(self, op, arg, size):
        w, h = self.display
        if op == "T":
            if self.package != "com.android.htmlviewer":
                raise RuntimeError("tap outside fixture")
            x, y = arg
            if not 0 < x < size[0] or not 0.08 * size[1] < y < 0.935 * size[1]:
                raise RuntimeError("invalid target")
            action = ["tap", str(round(x * w / size[0])), str(round(y * h / size[1]))]
        elif op in ("D", "U"):
            a, b = (0.76, 0.36) if op == "D" else (0.36, 0.76)
            action = [
                "swipe",
                str(w // 2),
                str(int(a * h)),
                str(w // 2),
                str(int(b * h)),
                "340",
            ]
        else:
            raise RuntimeError("unsupported action")
        self.adb("shell", "input", *action)

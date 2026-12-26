"""Entrypoint for the frozen native bridge. No telemetry or local HTTP listener."""
import asyncio
import os
from pathlib import Path
import sys


def bootstrap():
    if getattr(sys, "frozen", False):
        from phonedive import device
        bundled = Path(sys._MEIPASS) / device.JAR.name
        device.verify(bundled.read_bytes())
        device.JAR = bundled
        os.environ["PHONEDIVE_PURE_VISION"] = "1"
        sdk = Path(sys.executable).parent / "platform-tools"
        if sdk.is_dir():
            os.environ["PATH"] = str(sdk) + os.pathsep + os.getenv("PATH", "")


def main():
    bootstrap()
    if "--self-test" in sys.argv:
        from phonedive.device import server
        from phonedive.native_session import Conversation
        from phonedive.native_bridge import Bridge
        from phonedive.native_android import Android
        from phonedive.mirroring import MirrorTouch
        from phonedive.video import Video
        from PIL import Image
        import av
        import numpy
        import httpx
        assert server().is_file() and Image.new("RGB", (90, 200)).width == 90
        if sys.platform != "darwin":
            import tkinter
            import window
        if sys.stdout:
            print("OK: PhoneDive native engine, Android video, scrcpy checksum, UI imports")
        return
    if sys.platform == "darwin":
        from phonedive.native_bridge import main as bridge
        asyncio.run(bridge())
    else:
        from window import run
        run()


if __name__ == "__main__":
    main()

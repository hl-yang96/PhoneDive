"""Stop only the selected demo apps before recording. Never clear storage."""

import argparse
import os
import time

from phonedive.app_inventory import PACKAGE
from phonedive.device import Phone, select
from phonedive.native_bridge import shared


def prepare(phone, packages):
    targets = list(dict.fromkeys(packages))
    if not targets or any(not PACKAGE.fullmatch(p) for p in targets):
        raise ValueError("Provide the Android package names for this demo")
    installed = phone.adb("shell", "pm", "list", "packages", "-3").decode()
    allowed = {s.removeprefix("package:").strip() for s in installed.splitlines()}
    if not set(targets) <= allowed:
        raise ValueError("Only installed third-party packages can be stopped")
    for package in targets:
        phone.adb("shell", "am", "force-stop", package)
        for attempt in range(5):
            lines = phone.adb("shell", "ps", "-A", "-o", "NAME").decode().splitlines()
            if not any(s.strip().split(":")[0] == package for s in lines):
                break
            if attempt == 4:
                raise RuntimeError(
                    f"{package} is still running. Do not start recording."
                )
            time.sleep(0.2)
        print(f"{package} stopped")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", default=os.getenv("PHONEDIVE_SERIAL"))
    parser.add_argument("packages", nargs="+")
    args = parser.parse_args()
    serial = select(args.serial)
    phone = Phone(serial, None)
    with shared(serial), phone.lease():
        prepare(phone, args.packages)

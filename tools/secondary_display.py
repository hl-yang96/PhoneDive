#!/usr/bin/env python3
"""Open an isolated Android workspace through a locally authorized scrcpy client."""
import argparse
import os
import re
import shutil
import subprocess
import sys


def command(binary, serial, package=None, headless=False):
    if not re.fullmatch(r"[a-zA-Z0-9.][a-zA-Z0-9._:\[\]%-]*", serial):
        raise ValueError("Invalid ADB serial")
    args = [binary, "-s", serial, "--force-adb-forward", "--new-display=576x1280/224",
            "--no-audio", "--max-fps=12", "--no-clipboard-autosync", "--window-title=PhoneDive Workspace"]
    if package:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+", package):
            raise ValueError("Use an installed application package name")
        args += ["--start-app=" + package]
    if headless:
        args.extend(["--no-window", "--record-format=mkv", "--record=" + os.devnull])
    return args


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--serial", required=True, help="exact ID shown by adb devices")
    p.add_argument("--app", help="optional initial application package name")
    p.add_argument("--headless", action="store_true", help="discard preview, never write a recording")
    p.add_argument("--scrcpy", default="scrcpy")
    args = p.parse_args()
    exe = shutil.which(args.scrcpy)
    if not exe:
        p.error("Install scrcpy 5 or set --scrcpy to its executable")
    try:
        cmd = command(exe, args.serial, args.app, args.headless)
    except ValueError as error:
        p.error(str(error))
    print("保留此窗口以维持副屏。结束任务后按 Ctrl+C 断开。", flush=True)
    with subprocess.Popen(cmd) as client:
        try:
            return client.wait()
        except KeyboardInterrupt:
            try:
                client.wait(4)
            except subprocess.TimeoutExpired:
                client.terminate()
            return 0


if __name__ == "__main__":
    sys.exit(main())

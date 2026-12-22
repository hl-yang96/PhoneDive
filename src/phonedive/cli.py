import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

from .demo import demo
from .device import Phone, select, server
from .model import Planner
from .replay import replay
from .runtime import LocalFind, Loop, Trace
from .video import Video


def main():
    p = argparse.ArgumentParser(
        description="PhoneDive · Skydive-inspired Android control"
    )
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("setup", help="download and verify pinned scrcpy server")
    sub.add_parser(
        "apps", help="list launchable application names and packages locally"
    ).add_argument("--serial")
    sub.add_parser(
        "replay", help="summarize timings without device access"
    ).add_argument("path")
    d = sub.add_parser("demo", help="synthetic offline smoke test")
    d.add_argument("--interrupt", action="store_true")
    d.add_argument("--trace")
    for name in ("doctor", "find", "run"):
        a = sub.add_parser(name)
        a.add_argument("--serial")
        if name == "doctor":
            continue
        a.add_argument("task")
        a.add_argument(
            "--apply",
            action="store_true",
            help="enable real input (default preview still runs inference)",
        )
        a.add_argument(
            "--steps", type=int, choices=range(1, 31), default=6, metavar="1..30"
        )
        a.add_argument("--trace")
        if name == "find":
            a.add_argument("--package", required=True)
            a.add_argument(
                "--weights", default="mlx-community/Qwen3-VL-2B-Instruct-4bit"
            )
        else:
            a.add_argument("--model", default="gpt-6.1-terra")
            a.add_argument(
                "--cloud",
                required=True,
                action="store_true",
                help="consent to send selected screenshots and task to OpenAI",
            )
    args = p.parse_args()
    os.umask(0o077)
    try:
        if args.command == "replay":
            return replay(args.path)
        if args.command == "setup":
            print(server(True))
            return
        if args.command == "apps":
            from .app_inventory import inventory

            phone = Phone(select(args.serial), "")
            with phone.lease():
                for pkg, label in sorted(inventory(phone).items()):
                    print(f"{label}\t{pkg}")
            return
        if args.command == "doctor":
            server()
            select(args.serial)
            print("Verified server and authorized ADB device")
            return
        if args.trace:
            with open(args.trace, "x"):
                pass
        trace = Trace(args.trace)
        try:
            if args.command == "demo":
                print(demo(trace, args.interrupt))
                return
            jar = server()
            phone = Phone(
                select(args.serial), getattr(args, "package", "com.android.htmlviewer")
            )
            if args.command == "run" and not os.environ.get("OPENAI_API_KEY"):
                raise RuntimeError("OPENAI_API_KEY required")
            with phone.lease(), ExitStack() as stack:
                phone.check()

                def start_stream():
                    with trace.span("stream_setup"):
                        return stack.enter_context(Video(phone.serial, jar))

                with ThreadPoolExecutor(max_workers=1) as pool:
                    stream = pool.submit(start_stream)
                    with trace.span("planner_setup"):
                        planner = (
                            LocalFind(args.weights)
                            if args.command == "find"
                            else Planner(args.model)
                        )
                if isinstance(planner, Planner):
                    stack.callback(planner.client.close)
                v = stream.result()
                print(
                    Loop(phone, v, planner, trace, args.apply).run(
                        args.task, args.steps
                    )
                )
        finally:
            trace.emit("end")
    except KeyboardInterrupt:
        sys.exit(130)
    except (
        OSError,
        RuntimeError,
        ValueError,
        ImportError,
        subprocess.SubprocessError,
    ) as e:
        sys.exit("Stopped: " + str(e))

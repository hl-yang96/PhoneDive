"""Record a supervised macOS scrcpy trial. Does not send task instructions."""

import argparse
import csv
import errno
import json
import os
import re
import selectors
import signal
import subprocess
import time
from pathlib import Path


def input_event(line):
    # Never persist raw lines, text, clipboard data, key codes or device IDs.
    _, mark, body = line.partition("input: ")
    if not mark:
        return None
    m = re.fullmatch(
        r"touch \[id=[^]]+\] (\w+)\s+position=(-?\d+),(-?\d+) pressure=([\d.]+) action_button=\w+ buttons=\w+",
        body,
    )
    if m and m[1].lower() in {"down", "up", "move", "cancel", "hover_move"}:
        return {
            "event": "touch",
            "phase": m[1].lower(),
            "x": int(m[2]),
            "y": int(m[3]),
            "pressure": float(m[4]),
        }
    m = re.fullmatch(
        r"scroll position=(-?\d+),(-?\d+) hscroll=(-?[\d.]+) vscroll=(-?[\d.]+) buttons=\w+",
        body,
    )
    if m:
        return {
            "event": "scroll",
            "x": int(m[1]),
            "y": int(m[2]),
            "dx": float(m[3]),
            "dy": float(m[4]),
        }
    m = re.match(r"(key|back-or-screen-on) (down|up)\s*", body, re.IGNORECASE)
    if m:
        return {"event": m[1], "phase": m[2].lower()}
    if body.startswith(("clipboard ", "text ")):
        return {"event": body.split()[0]}
    return None


def network_event(line):
    row = next(csv.reader([line]), [])
    if len(row) < 7 or not re.fullmatch(r"\d\d:\d\d:\d\d\.\d+", row[0]):
        return None
    label = row[1].strip().split(" ", 1)[0]
    layer = (
        label
        if label in ("tcp4", "tcp6", "udp4", "udp6")
        else "process"
        if re.fullmatch(r"Skydive(?:Helper)?\.\d+", label)
        else None
    )
    if not layer or not any(row[2:6]):
        return None
    if any(s and not s.isdigit() for s in row[2:6]):
        return None
    return dict(
        event="net",
        layer=layer,
        local_time=row[0],
        **{
            k: int(v) if v else None
            for k, v in zip(
                ("packets_in", "bytes_in", "packets_out", "bytes_out"), row[2:6]
            )
        },
        rtt_ms=float(row[6]) if re.fullmatch(r"\d+(?:\.\d+)?", row[6]) else None,
    )


def monitor(n=0):
    return [
        "nettop",
        "-d",
        "-n",
        "-x",
        "-L",
        str(n),
        "-p",
        "Skydive",
        "-p",
        "SkydiveHelper",
        "-J",
        "time,bytes_in,bytes_out,rtt_avg,packets_in,packets_out",
    ]


def run(out, cmd, seconds):
    # Parsing saved traces is portable. Only live capture needs a POSIX PTY.
    import pty

    os.umask(0o077)
    out.mkdir(mode=0o700, exist_ok=False)
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    base = time.monotonic()
    children = []
    buffers = {}
    with (
        selectors.DefaultSelector() as sel,
        (out / "events.jsonl").open("x", buffering=1) as log,
    ):

        def emit(**e):
            print(
                json.dumps(
                    dict(unix=time.time(), t=round(time.monotonic() - base, 6), **e)
                ),
                file=log,
            )

        def start(command, parse):
            read, write = pty.openpty()
            try:
                p = subprocess.Popen(
                    command,
                    cwd=out,
                    stdin=subprocess.DEVNULL,
                    stdout=write,
                    stderr=write,
                    start_new_session=True,
                )
            except BaseException:
                os.close(read)
                raise
            finally:
                os.close(write)
            children.append(p)
            buffers[read] = b""
            sel.register(read, selectors.EVENT_READ, parse)
            return p

        def poll():
            for key, _ in sel.select(0.15):
                try:
                    data = os.read(key.fd, 65536)
                except OSError as e:
                    if e.errno != errno.EIO:
                        raise
                    data = b""
                if not data:
                    sel.unregister(key.fd)
                    continue
                *rows, buffers[key.fd] = (buffers[key.fd] + data).split(b"\n")
                for row in rows:
                    event = key.data(row.decode(errors="replace").strip())
                    if event:
                        emit(**event)

        try:
            net = start(monitor(), network_event)
            mirror = start(cmd, input_event)
            emit(event="open", mirror_pid=mirror.pid)
            print("Mirror PID", mirror.pid, flush=True)
            while (
                not stopping
                and time.monotonic() - base < seconds
                and mirror.poll() is None
            ):
                poll()
                if net.poll() is not None:
                    raise RuntimeError("nettop exited")
        finally:
            for p in children:
                if p.poll() is None:
                    p.send_signal(signal.SIGINT)
            deadline = time.monotonic() + 6
            while sel.get_map() and time.monotonic() < deadline:
                poll()
            for p in children:
                try:
                    p.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
            for fd in buffers:
                os.close(fd)
            emit(event="close", codes=[p.returncode for p in children])
    if mirror.returncode or not (out / "capture.mp4").stat().st_size:
        raise RuntimeError("Check mirror and video; capture failed or interrupted")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--scrcpy", default="scrcpy")
    parser.add_argument("--seconds", type=int, default=480)
    options = parser.parse_args()
    run(
        options.out,
        [
            options.scrcpy,
            "-s",
            options.serial,
            "--no-audio",
            "--stay-awake",
            "--no-clipboard-autosync",
            "--window-title",
            "Android Mirror",
            "--always-on-top",
            "--window-x",
            "110",
            "--window-y",
            "62",
            "--window-height",
            "870",
            "-m",
            "1280",
            "--max-fps",
            "30",
            "--verbosity=verbose",
            "--record=capture.mp4",
        ],
        options.seconds,
    )

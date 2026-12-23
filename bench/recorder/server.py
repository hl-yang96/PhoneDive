"""Private loopback recorder for repeatable speech tests. No cloud or playback."""

import argparse
import datetime
import io
import json
import os
import secrets
import subprocess
import sys
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Recorder(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, data, status=200, mime="application/json"):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        for k, v in [
            ("Content-Type", mime),
            ("Content-Length", str(len(data))),
            ("Cache-Control", "no-store"),
            ("X-Frame-Options", "DENY"),
            ("Referrer-Policy", "no-referrer"),
            (
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
            ),
        ]:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def allowed(self, post=False):
        return (
            self.headers.get("Host") == self.server.host
            and self.path.startswith(self.server.prefix)
            and (
                not post
                or (
                    self.headers.get("Origin") == "http://" + self.server.host
                    and self.headers.get("X-Local") == "1"
                )
            )
        )

    def do_GET(self):
        if not self.allowed():
            return self.send({}, 404)
        if self.path == self.server.prefix:
            return self.send(
                Path(__file__).with_name("index.html").read_bytes(),
                mime="text/html; charset=utf-8",
            )
        if self.path == self.server.prefix + "list":
            items = []
            for f in sorted(self.server.folder.glob("*/case.json"), reverse=True):
                try:
                    items.append(json.loads(f.read_text()))
                except (OSError, ValueError):
                    pass
            return self.send({"folder": str(self.server.folder), "items": items})
        self.send({}, 404)

    def do_POST(self):
        if not self.allowed(True):
            return self.send({}, 403)
        if self.path == self.server.prefix + "folder" and sys.platform == "darwin":
            subprocess.Popen(["/usr/bin/open", str(self.server.folder)])
            return self.send({})
        if self.path != self.server.prefix + "save":
            return self.send({}, 404)
        try:
            n = int(self.headers["Content-Length"])
            if not 44 < n <= 512 * 1024 * 1024:
                raise ValueError()
            from urllib.parse import unquote

            meta = json.loads(unquote(self.headers["X-Case"]))
            typ = meta["type"]
            if typ not in ("live", "complex"):
                raise ValueError()
            data = self.rfile.read(n)
            with wave.open(io.BytesIO(data)) as audio:
                rate = audio.getframerate()
                if (audio.getnchannels(), audio.getsampwidth()) != (
                    1,
                    2,
                ) or not 8000 <= rate <= 192000:
                    raise ValueError()
                frames = audio.getnframes()
                if not frames or len(audio.readframes(frames)) != frames * 2:
                    raise ValueError()
            ident = (
                datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
                + "-"
                + typ
                + "-"
                + secrets.token_hex(3)
            )
            desc = {
                "id": ident,
                "type": typ,
                "title": str(meta["title"])[:120],
                "duration": round(frames / rate, 3),
                "rate": rate,
                "marks": meta.get("marks", []),
                "saved": datetime.datetime.now()
                .astimezone()
                .isoformat(timespec="seconds"),
            }
            dest = self.server.folder / ident
            dest.mkdir(mode=0o700)
            (dest / "original.wav").write_bytes(data)
            if sys.platform == "darwin":
                subprocess.run(
                    [
                        "/usr/bin/afconvert",
                        "-f",
                        "WAVE",
                        "-d",
                        "LEI16@16000",
                        str(dest / "original.wav"),
                        str(dest / "replay.wav"),
                    ],
                    check=True,
                )
            (dest / "tmp.json").write_text(
                json.dumps(desc, ensure_ascii=False, indent=2)
            )
            (dest / "tmp.json").rename(dest / "case.json")
            return self.send(desc)
        except (
            ValueError,
            KeyError,
            TypeError,
            OSError,
            EOFError,
            wave.Error,
            subprocess.SubprocessError,
        ):
            return self.send({"error": "保存失败，请重试"}, 400)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("--port", type=int, default=0)
    args = p.parse_args()
    os.umask(0o077)
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Recorder)
    srv.folder = args.directory.expanduser().resolve()
    srv.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    srv.host = "127.0.0.1:" + str(srv.server_port)
    srv.prefix = "/" + secrets.token_urlsafe(18) + "/"
    print("http://" + srv.host + srv.prefix, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()

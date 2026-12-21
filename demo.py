"""Open a local replay of a real PhoneDive run. Requires only Python 3.10+."""

import argparse
import json
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def build():
    page = (ROOT / "src/phonedive/studio.html").read_text(encoding="utf-8")
    player = (ROOT / "docs/media/replay.js").read_text(encoding="utf-8")
    data = json.loads((ROOT / "docs/media/replay.json").read_text(encoding="utf-8"))
    payload = json.dumps(data).replace("<", "\\u003c")
    script = f"<script>\nconst recording = {payload}\n{player}\n</script>"
    return page.replace("</body>", script + "\n</body>")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=Path, help="Export HTML without opening it")
    args = parser.parse_args()
    file = args.save or ROOT / "build/PhoneDive.html"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(build(), encoding="utf-8")
    print(file.resolve().as_uri())
    if not args.save:
        webbrowser.open(file.resolve().as_uri())

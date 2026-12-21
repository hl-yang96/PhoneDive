"""A controlled geometry comparison. Do not treat bytes or pixels as billed tokens."""

import argparse
import io
import json
from pathlib import Path

from PIL import Image


def jpeg_size(im):
    out = io.BytesIO()
    im.save(out, "JPEG", quality=89)
    return out.tell()


def measure(images):
    pairs = []
    for im in images:
        if im.size != (576, 1280):
            raise ValueError("expected a 576×1280 portrait frame")
        phone = im.convert("RGB")
        canvas = Image.new("RGB", (2048, 1280), "#222222")
        canvas.paste(phone, (736, 0))
        pairs.append((jpeg_size(phone), jpeg_size(canvas)))
    if not pairs:
        raise ValueError("no images")
    phone, desktop = map(sum, zip(*pairs))
    return {
        "frames": len(pairs),
        "phone_pixels": 576 * 1280,
        "canvas_pixels": 2048 * 1280,
        "phone_jpeg_bytes": phone,
        "canvas_jpeg_bytes": desktop,
        "saved_percent": round(100 * (1 - phone / desktop), 2),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    args = p.parse_args()
    print(json.dumps(measure(Image.open(f) for f in sorted(args.folder.glob("*.jpg")))))

import argparse
import asyncio
import base64
import io
import json
import tempfile
from pathlib import Path

from PIL import Image

from phonedive.codex_stream import Agent
from phonedive.duplex import RULE


async def main():
    parser = argparse.ArgumentParser(
        description="Send a public hotel-tab screenshot to Codex nine times. No phone actions."
    )
    parser.add_argument("--image", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:

        def log(k, **v):
            if k == "codex_first_delta":
                print(json.dumps(dict(case=case, **v)), flush=True)

        worker = Agent(Path(folder), log)
        image = Image.open(args.image).convert("RGB")
        f = io.BytesIO()
        image.save(f, format="JPEG", quality=89)
        pic = {
            "type": "input_image",
            "image_url": "data:image/jpeg;base64,"
            + base64.b64encode(f.getvalue()).decode(),
            "detail": "high",
        }
        try:
            for i, case in enumerate(
                [
                    "cold",
                    "single",
                    "history",
                    "history",
                    "single",
                    "single",
                    "history",
                    "history",
                    "single",
                ]
            ):
                data = {
                    "model": "gpt-6.1-terra",
                    "store": False,
                    "instructions": RULE,
                    "input": [
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "input_text",
                                    "text": "Find the hotel tab. Output a single T x y; command in screenshot pixel coordinates. Use only the last screenshot. No tools.",
                                }
                            ]
                            + [pic] * (3 if case == "history" else 1),
                        }
                    ],
                }
                parts = [o async for o in worker.events(data, i)]
                answer = parts[-1]["response"]
                print(
                    json.dumps(
                        dict(
                            i=i,
                            usage=answer["usage"],
                            command=answer["output"][0]["content"][0]["text"][:12],
                        )
                    ),
                    flush=True,
                )
        finally:
            await worker.close()


if __name__ == "__main__":
    asyncio.run(main())

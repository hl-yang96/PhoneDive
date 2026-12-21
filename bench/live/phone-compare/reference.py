"""Save the operator-verified public starting screen. No UI actions."""

import argparse
import os
from pathlib import Path

from phonedive.device import Phone
from phonedive.reset import snapshot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial", required=True)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--board-date", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    phone = Phone(args.serial, "com.douban.frodo")
    with phone.lease():
        state, _ = snapshot(
            phone,
            args.directory,
            {"board": args.board_date, "position": "top"},
            [],
            "guest",
        )
        if not state.activity.endswith(".MovieListActivity"):
            raise RuntimeError("Wrong reference. Open the requested public board.")


if __name__ == "__main__":
    main()

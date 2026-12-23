#!/bin/bash
set -euo pipefail
umask 077
if [[ $# -ne 5 ]]; then
  echo "Usage: bash mac/replay.sh VIDEO TRACE START_SECONDS LENGTH_SECONDS OUTPUT.gif|OUTPUT.png" >&2
  exit 2
fi
dir="$(cd "$(dirname "$0")" && pwd)"
build="$(mktemp -d)"
trap 'rm -f "$build/replay"; rmdir "$build"' EXIT
swiftc -swift-version 5 -parse-as-library -DREPLAY -target "$(uname -m)-apple-macos14.0" \
  "$dir/PhoneDive.swift" "$dir/Gesture.swift" "$dir/Replay.swift" -o "$build/replay"
"$build/replay" "$@"

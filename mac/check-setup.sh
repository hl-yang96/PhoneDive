#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
work="$(mktemp -d)"
trap 'rm -f "$work/checks"; rmdir "$work"' EXIT
swiftc -swift-version 5 -parse-as-library -DREPLAY -target "$(uname -m)-apple-macos14.0" \
  mac/PhoneDive.swift mac/Gesture.swift mac/tests/SetupChecks.swift -o "$work/checks"
"$work/checks" "$@"

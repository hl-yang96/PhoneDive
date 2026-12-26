#!/bin/bash
# Run desktop/freeze.py first. This script never copies the developer runtime.plist.
set -euo pipefail
cd "$(dirname "$0")/.."
base="${1:?Specify the frozen engine output directory}"
py="${PYTHON:-python3}"
engine="$base/PhoneDiveEngine"
app="$base/PhoneDive.app"
if [[ ! -x "$engine/PhoneDiveEngine" || -e "$app" ]]; then echo "Need a frozen engine and a fresh output directory";exit 2;fi
PYTHON="$py" bash mac/build.sh "$app"
mac="$app/Contents/MacOS"
resources="$app/Contents/Resources"
"$py" - "$resources/runtime.plist" <<'PY'
from pathlib import Path
import plistlib,sys
Path(sys.argv[1]).write_bytes(plistlib.dumps({"python":"embedded","environment":{"PHONEDIVE_AUDIT_PIPE":"1"}}))
PY
cp desktop/README.md "$resources/"
ditto "$engine" "$resources/engine"
if [[ -n "${SCRCPY_ADB:-}" ]];then
    cp "$SCRCPY_ADB" "$mac/adb"
    chmod 755 "$mac/adb"
else
    "$py" desktop/bundle_adb.py "$resources/engine/platform-tools"
    mv "$resources/engine/platform-tools/adb" "$mac/adb"
fi
codesign --force -s - "$mac/adb"
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
"$resources/engine/PhoneDiveEngine" --self-test
ditto -c -k --sequesterRsrc --keepParent "$app" "$base/PhoneDive-macOS-arm64.zip"

"""Read-only physical iPhone discovery. Never pair or choose a device implicitly."""

import json
import subprocess
import tempfile
from pathlib import Path

# xcrun devicectl can launch a privileged first-launch installer when Xcode
# was upgraded. Prefer the already installed service's matching client.
INSTALLED = Path(
    "/Library/Developer/PrivateFrameworks/CoreDevice.framework/Resources/bin/devicectl"
)


def paired_phones(payload):
    devices = payload["result"]["devices"]
    phones = []
    for device in devices:
        hardware = device.get("hardwareProperties", {})
        if (hardware.get("reality"), hardware.get("deviceType")) != (
            "physical",
            "iPhone",
        ):
            continue
        connection = device.get("connectionProperties", {})
        if connection.get("pairingState") != "paired":
            continue
        props = device.get("deviceProperties", {})
        phones.append(
            {
                "model": hardware.get("marketingName") or "iPhone",
                "version": props.get("osVersionNumber") or "?",
                "transport": {
                    "localNetwork": "Wi-Fi",
                    "wired": "USB",
                    "usb": "USB",
                }.get(connection.get("transportType"), "unknown"),
                "connected": connection.get("tunnelState") == "connected",
                "developer": props.get("developerModeStatus") == "enabled",
                "services": props.get("ddiServicesAvailable") is True,
            }
        )
    return phones


def list_devices():
    def local(cmd):
        return subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=12,
            check=False,
        )

    try:
        cmd = [str(INSTALLED)]
        if not INSTALLED.is_file():
            if local(["xcodebuild", "-checkFirstLaunchStatus"]).returncode:
                raise SystemExit("Finish Xcode setup before listing devices.")
            cmd = ["xcrun", "devicectl"]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "devices.json"
            if local(
                [*cmd, "list", "devices", "--timeout", "8", "--json-output", str(path)]
            ).returncode:
                raise SystemExit(
                    "Device discovery failed. Check Xcode and pairing in Device Hub."
                )
            phones = paired_phones(json.loads(path.read_bytes()))
    except (
        OSError,
        subprocess.TimeoutExpired,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ):
        raise SystemExit(
            "Cannot read device list. Check Xcode setup on this Mac."
        ) from None
    if not phones:
        print("No paired physical iPhone found.")
    for phone in phones:
        print(
            f"{phone['model']} | iOS {phone['version']} | {phone['transport']} | "
            f"tunnel={'connected' if phone['connected'] else 'unconfirmed'} | "
            f"developer={'on' if phone['developer'] else 'unconfirmed'} | "
            f"services={'ready' if phone['services'] else 'unconfirmed'}"
        )
    if len(phones) > 1:
        print(
            "Multiple paired iPhones. Verify the target in Device Hub before control."
        )

import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from phonedive.ios_devices import list_devices, paired_phones


def device(reality="physical", paired="paired"):
    return {
        "identifier": "private-id",
        "hardwareProperties": {
            "reality": reality,
            "deviceType": "iPhone",
            "marketingName": "iPhone 17",
            "udid": "private-id",
        },
        "deviceProperties": {
            "name": "private-name",
            "osVersionNumber": "27.3",
            "developerModeStatus": "enabled",
            "ddiServicesAvailable": True,
        },
        "connectionProperties": {
            "transportType": "localNetwork",
            "pairingState": paired,
            "tunnelState": "connected",
        },
    }


class Discovery(unittest.TestCase):
    def test_same_name_simulator_and_unpaired_are_excluded(self):
        phones = paired_phones(
            {
                "result": {
                    "devices": [
                        device("simulated"),
                        device(),
                        device(paired="unpaired"),
                        {},
                    ]
                }
            }
        )
        self.assertEqual(len(phones), 1)
        self.assertEqual(phones[0]["transport"], "Wi-Fi")
        self.assertTrue(phones[0]["connected"])
        self.assertNotIn("private", str(phones))

    def test_multiple_devices_are_not_selected(self):
        import json
        from pathlib import Path
        from subprocess import CompletedProcess

        def run(cmd, **kwargs):
            self.assertEqual(cmd[1:3], ["list", "devices"])
            Path(cmd[-1]).write_text(
                json.dumps({"result": {"devices": [device(), device()]}})
            )
            return CompletedProcess(cmd, 0)

        output = StringIO()
        with (
            patch.object(Path, "is_file", return_value=True),
            patch("phonedive.ios_devices.subprocess.run", side_effect=run) as spy,
            redirect_stdout(output),
        ):
            list_devices()
        self.assertEqual(spy.call_count, 1)
        self.assertIn("Multiple", output.getvalue())
        self.assertNotIn("private", output.getvalue())
        self.assertFalse(Path(spy.call_args.args[0][-1]).exists())

    def test_unconfigured_xcode_does_not_start_installer(self):
        from pathlib import Path
        from subprocess import CompletedProcess

        with (
            patch.object(Path, "is_file", return_value=False),
            patch(
                "phonedive.ios_devices.subprocess.run",
                return_value=CompletedProcess([], 69),
            ) as spy,
            self.assertRaises(SystemExit),
        ):
            list_devices()
        self.assertEqual(spy.call_count, 1)
        self.assertEqual(
            spy.call_args.args[0], ["xcodebuild", "-checkFirstLaunchStatus"]
        )

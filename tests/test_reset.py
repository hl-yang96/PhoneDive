import unittest
from dataclasses import replace

from PIL import Image

from phonedive.reset import Surface, compare, removable


class ResetTest(unittest.TestCase):
    def setUp(self):
        self.a = Surface(
            "app",
            "activity",
            "7",
            (10, 20),
            False,
            "n",
            "WIFI",
            {"sort": "cheap"},
            ("old",),
            "user",
        )
        self.im = Image.new("RGB", (10, 20), "white")

    def test_only_attributed_words(self):
        other = replace(self.a, history=("new", "old", "other", "dup", "dup"))
        self.assertEqual(removable(self.a, other, {"old", "new", "dup"}), ("new",))

    def test_config_mismatch(self):
        other = replace(self.a, vpn=True, filters={"sort": "time"})
        self.assertEqual(
            compare((self.a, self.im), (other, self.im))["mismatch"], ["vpn", "filters"]
        )

    def test_registered_band_cannot_hide_filter_changes(self):
        a = replace(self.a, filters={"_review_band": [10, 40]})
        im = self.im.copy()
        im.paste("black", (0, 12, 10, 20))
        r = compare((a, self.im), (a, im))
        self.assertGreater(r["full_visual_delta"], 0.012)
        self.assertFalse(r["needs_review"])
        self.assertTrue(compare((a, self.im), (self.a, im))["needs_review"])
        with self.assertRaises(ValueError):
            compare((replace(a, filters={"_review_band": [0, 1]}), self.im), (a, im))

    def test_visual_change(self):
        self.assertTrue(
            compare((self.a, self.im), (self.a, Image.new("RGB", (10, 20))))[
                "needs_review"
            ]
        )

    def test_transport_not_vpn(self):
        from phonedive.reset import connectivity_state

        raw = """Active default network: 147
NetworkAgentInfo{network{147} ni{WIFI CONNECTED} nc{[ Transports: WIFI Capabilities: INTERNET&NOT_VPN ]}}
NetworkAgentInfo{network{111} ni{VPN DISCONNECTED} nc{[ Transports: VPN Capabilities: INTERNET ]}}"""
        self.assertEqual(connectivity_state(raw), ("WIFI", False))
        self.assertEqual(
            connectivity_state(raw.replace("VPN DISCONNECTED", "VPN CONNECTED")),
            ("WIFI", True),
        )
        self.assertEqual(
            connectivity_state(
                raw.replace("VPN DISCONNECTED", "VPN CONNECTED").replace(
                    "network: 147", "network: 111"
                )
            ),
            ("VPN", True),
        )
        with self.assertRaises(RuntimeError):
            connectivity_state("Active default network: none")

    def test_reorder_network_and_incomplete_cleanup(self):
        import json
        import tempfile
        from dataclasses import asdict
        from pathlib import Path

        from phonedive.reset import verify_run

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def put(phase, surface):
                path = root / "start" / phase
                path.mkdir(parents=True, exist_ok=True)
                (path / "surface.json").write_text(json.dumps(asdict(surface)))
                self.im.save(path / "screen.png")

            original = replace(self.a, history=("a", "b"))
            put("before", original)
            put("after", replace(original, history=("q", "a", "b")))
            with self.assertRaises(FileNotFoundError):
                verify_run(root)
            for changed in (
                replace(original, history=("b", "a")),
                replace(original, network="CELLULAR"),
            ):
                put("restored", changed)
                with self.assertRaises(RuntimeError):
                    verify_run(root)
            put("restored", original)
            self.assertEqual(verify_run(root), ["start"])
            from phonedive.reset import exclude_history_drift

            for invalid in (
                replace(original, history=("new", "b")),
                replace(original, history=("new", "b", "a")),
                replace(original, vpn=True, history=("q", "a", "b")),
            ):
                put("restored", invalid)
                with self.assertRaises(RuntimeError):
                    exclude_history_drift(root, "no-individual-delete")
            put("restored", replace(original, history=("q", "a", "b")))
            exclude_history_drift(root, "no-individual-delete")
            with self.assertRaisesRegex(RuntimeError, "excluded"):
                verify_run(root)

    def test_device_gate_is_not_bypassed_by_switching_series(self):
        import json
        import tempfile
        from dataclasses import asdict
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch

        from phonedive.reset import acquire_trial

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            phone = SimpleNamespace(package=self.a.package)
            registry = home / "pending.json"

            def put(root, phase, data):
                path = home / root / "start" / phase
                path.mkdir(parents=True, exist_ok=True)
                (path / "surface.json").write_text(json.dumps(asdict(data)))
                self.im.save(path / "screen.png")

            for i in ("a", "b"):
                put(i, "before", self.a)
            with patch("phonedive.reset.snapshot", return_value=(self.a, self.im)):
                acquire_trial(phone, home / "a", home / "s1", registry)
                with self.assertRaises(FileNotFoundError):
                    acquire_trial(phone, home / "b", home / "s2", registry)
                put("a", "after", replace(self.a, history=("q", "old")))
                put("a", "restored", replace(self.a, vpn=True))
                with self.assertRaises(RuntimeError):
                    acquire_trial(phone, home / "b", home / "s1", registry)
                put("a", "restored", self.a)
                put("b", "before", replace(self.a, history=("q", "old")))
                with self.assertRaises(RuntimeError):
                    acquire_trial(phone, home / "b", home / "s1", registry)
                put("b", "before", self.a)
                acquire_trial(phone, home / "b", home / "s1", registry)
                self.assertEqual(
                    Path(json.loads(registry.read_text())["root"]),
                    (home / "b").resolve(),
                )

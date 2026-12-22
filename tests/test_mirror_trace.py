import unittest

from bench.field.mirror_trace import input_event, network_event


class TestMirrorTrace(unittest.TestCase):
    def test_pointer(self):
        self.assertEqual(
            input_event(
                "VERBOSE: input: touch [id=mouse] down position=211,67 pressure=1.000000 action_button=000001 buttons=000001"
            ),
            {"event": "touch", "phase": "down", "x": 211, "y": 67, "pressure": 1.0},
        )
        self.assertEqual(
            input_event(
                "input: scroll position=78,9 hscroll=0.0 vscroll=-1.250000 buttons=000000"
            )["dy"],
            -1.25,
        )
        self.assertIsNone(input_event("no pointer"))

    def test_redaction(self):
        self.assertEqual(input_event('input: text "sensitive"'), {"event": "text"})
        self.assertEqual(
            input_event('input: clipboard 89 paste "sensitive"'), {"event": "clipboard"}
        )
        self.assertEqual(
            input_event("input: key up   code=29 repeat=0 meta=000000"),
            {"event": "key", "phase": "up"},
        )

    def test_network(self):
        self.assertIsNone(
            network_event("time,,packets_in,bytes_in,packets_out,bytes_out,rtt_avg,")
        )
        row = network_event("12:00:00.054111,udp6 private.endpoint,4,500,3,210,,")
        self.assertEqual(row["layer"], "udp6")
        self.assertEqual(row["bytes_out"], 210)
        self.assertNotIn("private", str(row))
        self.assertIsNone(row["rtt_ms"])
        self.assertEqual(
            network_event("12:00:00.054112,Skydive.42,0,0,0,0,,")["layer"], "process"
        )

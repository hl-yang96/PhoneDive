import json
import runpy
import unittest
from pathlib import Path

profile = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "bench/live/voice_latency.py")
)["profile"]


class VoiceMetrics(unittest.TestCase):
    def test_preview_is_a_send_not_a_dispatch(self):
        rows = [
            {"t": 0, "event": "dispatch"},
            {"t": 0.2, "event": "speech_preview"},
            {"t": 0.6, "event": "preview_accepted", "op": "W", "overlap_ms": 210},
            {"t": 0.7, "event": "speech_preview"},
            {"t": 0.8, "event": "preview_dropped"},
            {"t": 0.9, "event": "send"},
            {"t": 1.4, "event": "dispatch"},
        ]
        data = profile(rows, timeline=True)
        self.assertEqual(
            data["speech_overlap"],
            {
                "attempts": 2,
                "accepted": 1,
                "dropped": 1,
                "action_proposals": 0,
                "median_overlap_ms": 210,
            },
        )
        self.assertEqual(data["dispatch_timeline"][0]["sends"], 3)
        self.assertEqual(data["dispatch_timeline"][0]["next_send_ms"], 200)
        self.assertEqual(data["dispatches"], 2)

    def test_early_stop_is_visible_even_on_a_legacy_trace_with_an_answer(self):
        rows = [
            {"t": 0, "event": "speech"},
            {"t": 8.1125, "event": "handoff_stop"},
            {"t": 65.6303, "event": "turn"},
        ]
        data = profile([*rows, {"t": 66.6, "event": "result"}])
        self.assertEqual(data["stop_to_final_ms"], 57518)
        self.assertEqual(data["stop_event"], "handoff_stop")
        data = profile([*rows, {"t": 65.631, "event": "incomplete"}])
        self.assertTrue(data["incomplete"])
        self.assertIsNone(data["speech_to_result_ms"])
        self.assertNotIn(
            "stop_to_final_ms",
            profile([rows[0], rows[2], {"t": 67, "event": "handoff_stop"}]),
        )

    def test_permission_handoff_does_not_count_as_foreground_confirmation(self):
        rows = [
            {"t": 0, "event": "launch_catalog", "candidates": 2},
            {"t": 0.5, "event": "dispatch", "op": "A"},
            {"t": 1.5, "event": "launch_blocked", "reason": "system_permission"},
            {"t": 1.6, "event": "end"},
        ]
        result = profile(rows)
        self.assertEqual(result["launch"]["blocked"], "system_permission")
        self.assertNotIn("opened_ms", result["launch"])
        self.assertIsNone(result["speech_to_result_ms"])

    def test_all_dispatches_count_even_with_speech_rejections_and_waits(self):
        rows = [
            {"t": 0, "event": "speech"},
            {"t": 1, "event": "dispatch", "op": "A"},
            {"t": 1.2, "event": "voice_context", "image_bytes": 100, "lane": "actor"},
            {"t": 1.2, "event": "send"},
            {"t": 1.3, "event": "propose", "line": "F"},
            {"t": 1.4, "event": "asr", "text": "private transcript"},
            {"t": 2.2, "event": "send"},
            {"t": 2.5, "event": "not_dispatched"},
            {"t": 2.7, "event": "review_start"},
            {"t": 3, "event": "dispatch", "op": "T"},
            {"t": 3.8, "event": "dispatch", "op": "B"},
            {"t": 5, "event": "review_refresh"},
            {"t": 5.1, "event": "result", "text": "private result"},
        ]
        summary = profile(rows, timeline=True)
        self.assertNotIn("private", json.dumps(summary))
        a, b = summary["dispatch_timeline"]
        self.assertEqual(
            [
                a[k]
                for k in (
                    "gap_ms",
                    "asr",
                    "sends",
                    "waits",
                    "rejected",
                    "reviews",
                    "next_send_ms",
                )
            ],
            [2000, 1, 2, 1, 1, 1, 200],
        )
        self.assertEqual(b["gap_ms"], 800)
        self.assertIsNone(b["next_send_ms"])
        self.assertEqual(summary["actor"]["image_url_bytes"], 100)
        self.assertEqual(summary["under_2s"], 1)
        self.assertNotIn("dispatch_timeline", profile(rows))

    def test_measured_wait_is_not_deducted_from_gaps(self):
        rows = [
            {"t": 0, "event": "dispatch", "op": "T"},
            {"t": 0.1, "event": "await_revision"},
            {"t": 0.9, "event": "speech_resumed", "elapsed_ms": 800},
            {"t": 1.1, "event": "speech_resumed", "elapsed_ms": 0},
            {"t": 1.8, "event": "wait_update_end", "elapsed_ms": 691},
            {"t": 2.1, "event": "dispatch", "op": "N"},
        ]
        result = profile(rows, timeline=True)
        gap = result["dispatch_timeline"][0]
        self.assertEqual(gap["speech_wait_ms"], 800)
        self.assertEqual(gap["update_wait_ms"], 691)
        self.assertEqual(gap["gap_ms"], 2100)
        self.assertEqual(result["under_2s"], 0)

    def test_delivery_separates_repeated_reviews_without_inventing_results(self):
        rows = [
            {"t": 1, "event": "turn"},
            {"t": 1.2, "event": "review_start"},
            {"t": 2.3, "event": "continue"},
            {"t": 3.5, "event": "review_start"},
            {"t": 4, "event": "result"},
        ]
        self.assertEqual(
            profile(rows, timeline=True)["delivery"],
            {
                "reviews_after_final": 2,
                "final_to_first_review_ms": 200,
                "between_reviews_ms": 2300,
                "last_review_to_result_ms": 500,
            },
        )
        self.assertNotIn(
            "last_review_to_result_ms", profile(rows[:-1], timeline=True)["delivery"]
        )
        self.assertEqual(
            profile(rows[1:], timeline=True)["delivery"], {"reviews_after_final": 0}
        )

    def test_age_bins_and_window_cuts_only_cover_in_app_and_background(self):
        rows = [{"event": "speech", "t": 1}]
        for t, r, cut in [(1, 0, 0), (2, 1, 0), (22, -1, 4), (61, 2, 6), (62, -2, 4)]:
            lane = "actor" if r >= 0 else "planner"
            rows.append(
                {"t": t, "event": "voice_context", "lane": lane, "archived": cut}
            )
            if r < 0:
                rows.append({"t": t, "event": "plan_send", "final": r == -2})
            for dt, k in [
                (0, "flash_request"),
                (0.1, "flash_first_delta"),
                (0.2, "flash_usage"),
            ]:
                rows.append(
                    {"t": t + dt, "event": k, "request": r, "tokens": 100, "cached": 25}
                )
        data = profile(rows, timeline=True)
        actor = data["actor"]["breakdown"]
        plan = data["planner"]["breakdown"]
        self.assertEqual(actor["in_app"]["n"], 2)
        self.assertEqual(actor["seconds_0_20"]["n"], 1)
        self.assertEqual(actor["seconds_60_80"]["p90_full_ms"], 200)
        self.assertEqual(actor["window_stable"]["n"], 1)
        self.assertEqual(plan["window_shift"]["cache_pct"], 25)
        self.assertEqual(plan["review"]["n"], 1)
        self.assertNotIn("seconds_60_80", plan)
        self.assertNotIn("breakdown", profile(rows)["actor"])

    def test_launch_timing_counts_wait_but_does_not_credit_rejected_choice(self):
        rows = [
            {"t": 0, "event": "launch_catalog", "candidates": 9},
            {"t": 0.1, "event": "speech"},
            {"t": 0.2, "event": "home_send"},
            {"t": 0.4, "event": "propose", "step": -1, "line": "W"},
            {"t": 0.5, "event": "home_send"},
            {"t": 0.6, "event": "propose", "step": -1, "line": "A private"},
            {"t": 0.7, "event": "launch_deferred"},
            {"t": 1, "event": "home_send"},
            {"t": 1.3, "event": "propose", "step": -1, "line": "A approved"},
            {"t": 1.7, "event": "dispatch", "op": "A"},
            {"t": 1.9, "event": "opened"},
        ]
        self.assertEqual(
            profile(rows)["launch"],
            {
                "requests": 3,
                "waits": 1,
                "candidates": 9,
                "dispatch_ms": 1600,
                "decision_ms": 300,
                "pre_dispatch_ms": 400,
                "opened_ms": 1800,
                "switch_ms": 200,
            },
        )
        self.assertNotIn("decision_ms", profile(rows[:7])["launch"])

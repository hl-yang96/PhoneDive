# Two offices, one showtime

[连续操作间隔、预读和过期取消的轨迹复盘](cadence.md) · [Recompute cadence](cadence.py)

[Watch four controllers](../../docs/media/race.mp4) · [Every scored development run](runs.json) · [Skydive clock](mirror.json) · [Frozen comparison](../paired/metrics.csv)

We asked an agent to find two screenings, choose one for two commuters leaving at 18:00 and explain how both could get there. One USB Xiaomi, Android apps, December 21–22, 2026 in Beijing. We kept the original [scoring key](../paired/README.md#scoring-key) and prompt fingerprints. Explicit estimates with a stated peak margin are allowed. A real departure-time forecast is preferable. These are selected observations, **not a randomized speed ranking**.

| Cinema trial | Points | Elapsed | Actions | Median gap | Input + output | Cached input | Est. USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| Codex CLI · cd | 80 | 242.6 s | 28 | 6.540 s | 1,965,415 | 97.79% | 0.1692 |
| Freefall port · fd5 | 75 | 216.1 s | 36 | 5.014 s | ≥236,058 | [0% observed](../paired/freefall-cache.md) | ≥0.3116 |
| Linger port · ld1 | 80 | 201.5 s | 53 | 3.248 s | 301,824 | 26.34% | 0.2888 |
| PhoneDive · pd2 | 95 | 205.9 s | 47 | 3.224 s | 753,579 | 77.12% | 0.2672 |
| PhoneDive · date_control | 95 | 171.4 s | 46 | 3.056 s | 677,320 | 75.79% | 0.2604 |
| PhoneDive · date_ready | **100** | **163.7 s** | 53 | **2.287 s** | 889,992 | 83.58% | 0.2521 |
| PhoneDive · date_release | 95 | **125.1 s** | 34 | 2.904 s | 473,826 | 76.28% | 0.1834 |

- **Same score.** date_release checked two cinemas and both journeys to the preferred one. The runner-up lacked transport evidence. It added 20 minutes to overnight estimates and disclosed that limitation. At 95 points, wall time fell 39.3% from pd2 and 27.0% from the post-merge date_control. Only 5 of 33 gaps were under two seconds. Shorter paths were a major factor.
- **Most evidence.** date_ready checked routes to both cinemas. It saved 20.5% vs pd2, 32.5% vs cd, 24.2% vs fd5 and 18.8% vs ld1. Thirteen of 52 gaps were under two seconds. Mean 2.732 s. The time from final action through answer was 18.6 s.
- **Counterexamples.** date_v1 finished even earlier with only 85 points. date_motion stopped at an animated launch ad. App state, search suggestions, date labels across midnight, network and selected routes varied. No blanket history reset. A permission interruption and two failed focus checks during setup were excluded. These runs guided development, so no estimate of production success rate follows from them.

## What Skydive actually did

OpenAI Skydive drove a standalone scrcpy desktop mirror of the same physical phone. It finished successfully in **203.569 s of active task time** and earned **95/100**. It used 18:00 forecasts for both offices, a stronger check than our night-time extrapolations. One subway exit direction differed from the captured map. Its model, usage and cost were unavailable. The activity clock and transport differ from our API timer. A connection warning appeared. An interrupted setup (9.314 s) and a later text-only recall (9.886 s) are recorded separately. The score uses the recovered original answer. No second phone search was required.

The [film](../../docs/media/race.mp4) shows the first 32 seconds at 4×, then the final results. The PhoneDive column is date_ready throughout. It does not splice in the quicker date_release answer. The ports reuse the upstream controllers with Android adapters. They are not stock desktop apps or upstream scores.

## What changed

- A warm local Vision worker reuses a process. An offline check across 22 captures reproduced the same text, confidence and bounds. Median inspection went from 234 to 162 ms on this host.
- Stable observations can start model work before the previous verification ends. The planner can veto a gesture or demand another observation. A read-only answer draft can overlap the coverage check and is discarded on rejection. No model proposal is itself authorization.
- The operator and planner have separate continuation cursors. A valid turn sends a new image and new records with a response reference. The image is still a complete view. Invalid proposals cannot advance the committed cursor. A lost continuation may cost a full replay. See [the implementation](../../src/phonedive/continuation.py).
- date_ready had 592,063/664,477 cached actor inputs and 146,130/186,374 cached planner inputs. Review and coverage added 32,352 cold tokens. Across all lanes that is 738,193/883,203. Cache share is a receipt-weighted token fraction, not an inferred GPU hit rate. Different histories and adapters prevent attribution of the speed difference to caching alone.
- For supervised API experiments use `PHONEDIVE_ENGINE=strategy PHONEDIVE_PARALLEL_REVIEW=1 phonedive-studio --package com.sankuai.movie --companion com.autonavi.minimap` after [setup](../../README.md#connect-android). date_release additionally enabled `PHONEDIVE_BRISK=1` for socket editing, video readback and shorter braked drags. The opt-in flags are experimental. Keep a human present.

## A harder test that did not pass

The one-way SUV comparison used the same 72 h dates and two accessible rental platforms. rental_spec delivered **70.8/100 in 175.3 s** with 46 actions and 74/74 receipts. It found three top-cover estimates. It could not establish final checkout totals, all exclusions or space for four suitcases with five seats occupied. Later attempts lost coverage during recovery and timeouts. The passing threshold remains 80.

An earlier run reached a prefilled booking form. The planner stopped the session and no order was placed. A screen may have reached the configured API before the veto. Subsequent local checks stop on order forms and restrict mixed detail views to selected public specifications and safe exits. The raw captures are private. Keep personal accounts out of unattended runs.

## Audit

Run `python bench/paired/verify.py` followed by `python bench/field/verify.py`. The latter checks hashes against the reference, the per-item score vector, event ranges, receipt sums and cache arithmetic. The scorecards are human-reviewed and unblinded. Private screens are needed to independently regrade them. Each action pair contains seconds since start and an opcode, including waits. Usage arrays give input, cached input, written input and output. Lane arrays prefix the receipt count. USD estimates follow the [prior rates and timing conventions](../paired/README.md) and omit hardware and subscriptions. One Freefall receipt is missing. CLI reports an aggregate.

## Voice on a real phone

- [Open while speaking](../../docs/media/early-open.mp4) · Stable partial speech triggered a launch at 6.129 s. The app was visible around 8.94 s, before the ASR endpoint at 10.861 s. This measures an early launch, not arbitrary execution on incomplete speech.
- [Take over, scroll and compare](../../docs/media/handover.mp4) · The first answer survived a scripted manual navigation between voice turns. After the switch the agent correctly compared two 151-minute films.

Both clips use synthesized Mandarin fed at real time into Studio's local ASR, a real Android screen and cloud decisions. No speaker loopback, far-field microphone test or live human touch was used.

## How long between gestures?

[Watch the two recordings with reviewed checkpoints](../../docs/media/pace.zh-CN.mp4) · [Five runs and stage totals](lists.json) · [Exact task in Chinese, double_feature](../live/cases.json)

Starting from the open Douban weekly list, inspect eight movies in order and optimize a two-film evening, including the break and a backup. Same prompt hash as m11. Each of the five runs delivered the eight rows and the correct schedules. Each earned 48 field points and four task checks. The scoring is a manual assessment against the current list. The verifier enumerates all 28 candidate pairs from the transcribed ratings and durations. It cannot check names or prove visual inspection independently.

| Run in order | Seconds | Actions | Median gap | Under 2 s | Actor receipts | Tokens | Est. USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| dou_control | 103.77 | 37 | 2.27 s | 13/36 | 28 | 444,221 | 0.1410 |
| dou_batch | 97.92 | 35 | 2.39 s | 14/34 | 22 | 428,805 | 0.1234 |
| dou_review | 182.79 | 68 | 2.54 s | 21/67 | 48 | 1,115,571 | 0.2271 |
| dou_evidence | **78.11** | 35 | **1.16 s** | **26/34** | 15 | 249,273 | 0.1020 |
| dou_pointer | 86.30 | 37 | **1.14 s** | 24/36 | 18 | ≥278,200 | ≥0.1289 |

The video shows the first 59 s at 4× of dou_control and dou_evidence. It counts audited film sheets, not merely list sightings. The cinemas and the Douban list are separate tasks.

- **Where time went.** From first to last action, the initial and fourth runs took 80.83 s and 52.41 s. Total foreground time between observation events and first output fell from 37.46 s to 18.40 s. This includes request setup and invalidations. It excludes the final answer. The two runs took 103.77 and 78.11 s including delivery, a 24.7% reduction. The earlier [m11](../live/fixed-pairs.json) already took about 89 s.
- **Why cadence improved.** The actor reserved visible row taps or one bounded page turn. After gathering a nested sheet, the executor checked the parent before a second Back and checked the returned list again before using the reservation. Six reservations executed in each of the last two runs. No app-specific coordinates or film data were supplied. The best run needed 15 actor responses for 35 gestures. Mean gap 1.54 s, p90 2.79 s. These intervals include verified continuations. They do not measure the time to infer a new action.
- **Regression and fix.** The third run revisited seven screens. The slow lane was missing locally executed observations. A full 15-frame evidence buffer could evict sheets available only as images. The final version records those observations and prioritizes those sheets when retaining evidence. A late planner checklist is advisory only and expires on a boundary. We observed no use of the historical fallback in the last two deliveries. No speedup is attributed to that fallback.
- **Controls.** The Android pointer-location overlay was temporarily off only for dou_evidence. Re-enabling it preserved the median speed in dou_pointer. That repeat paid for a rejected review and a second synthesis. One cancelled call had no usage receipt. One sample per condition, sequential runs, warm app, differing trajectories. There is no guarantee that this cadence applies to shopping, map forms or every device.

To rerun on a supervised public list, use the single-app harness in [twin/run.py](../live/twin/run.py) with the same flags as date_release. Prepare the correct list first. The dated prompt will eventually stop matching the live list. Updating its date creates a different comparison.

```bash
export PHONEDIVE_ENGINE=strategy PHONEDIVE_PARALLEL_REVIEW=1 PHONEDIVE_BRISK=1
export PYTHONPATH=src
out="$(mktemp -d)"
python -c 'import json,sys,pathlib; pathlib.Path(sys.argv[1]).write_text(json.load(open("bench/live/cases.json", encoding="utf8"))["double_feature"]["task"], encoding="utf8")' "$out/task"
python bench/live/twin/run.py --package com.douban.frodo --task "$out/task" --out "$out/run" --apply
python bench/life/gaps.py "$out/run/events"
```

The command transmits real screens to the configured API. Keep the generated directory private.

## Negative result

date_stage (90 points, 164.8 s) started local OCR during settling. All 51 candidate scans missed the subsequent exact frame and were discarded. We reverted the optimization. That trial also lost time on a relative date without a year. The subsequent Studio code supplies one validated, timezone-aware Android clock sample at task start. Its effect on cinema quality has not yet been isolated.

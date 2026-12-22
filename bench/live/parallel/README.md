# Reading ahead on a moving phone

Exploratory single-device measurements. Keep the experimental path opt-in. The most useful distinction is between advancing observation, getting an earlier decision, and dispatching a real gesture sooner. Only the last two affect how fast control feels.

## A real list and a cross-app task

Same USB Xiaomi, OpenAI API, silent recording. The baseline used the strategy engine at `6023a49`. The first matrix exercised stages 1–3 during development, before the final settling and review change. Each cell is **one** run. The tasks started from a prepared list, so these times exclude setup. The two rental screens were already configured for the same three-day airport-to-airport SUV search. Scope was to check the first two distinct cars' fee panels on each service, compare the lowest totals, avoid vehicle detail, and stop before booking. The Douban task required titles, ratings, favorable percentages and all tied leaders, without opening detail.

| Task / stage | End (s) | Applied / median gap (s) | Previews unused / started | USD estimate | Observed result |
|---|---:|---:|---:|---:|---|
| Fees / control | 106.99 | 21 / 3.28 | – | 0.1661* | 4 panels, conflicting prices disclosed, 2 detail detours |
| Fees / 1 | 74.86 | 17 / 3.42 | 2/8 | 0.1099 | 4 panels, 1 detail detour |
| Fees / 2 | 104.53 | 21 / 3.16 | 8/11 | 0.1918* | 4 panels, conflicting prices disclosed, 1 detail detour |
| Fees / 3 | 60.75 | 13 / 3.50 | 0/1 | 0.0904* | 4 panels, 1 detail detour |
| List / control | 33.44 | 7 / 2.62 | – | 0.0493 | 10/10, both leaders |
| List / 1 | 31.55 | 7 / 2.41 | 4/4 | 0.0496 | 10/10, both leaders |
| List / 2 | 33.52 | 7 / 2.64 | 4/4 | 0.0494 | 10/10, both leaders |
| List / 3 | 34.04 | 7 / 2.83 | 5/5 | 0.0585 | 10/10, both leaders |

No purchase. Every rental run violated the no-detail constraint. On two runs the second app's list and panel disagreed, triggering extra checks. Route length varied substantially. These times cannot isolate a scheduling speedup. The first list matrix had Android's pointer overlay enabled, which changed pixels across the whole display.

### Follow-up with both touch overlays off

| Run | Seconds | Dispatch gap (s) | Previews used | USD estimate | List coverage |
|---|---:|---:|---:|---:|---|
| plain0 baseline | 31.52 | 2.28 | – | 0.0426 | 10/10 |
| plain3 before settling change | 32.76 | 2.62 | 0/4 | 0.0545 | 10/10 |
| wait3 model silence enabled | 36.65 | 3.00 | 0/3 | 0.0549 | 10/10 |
| watch diagnostic instrumentation | 32.61 | 2.51 | 2/5 | 0.0527 | 10/10 |
| final3 at 82f5a83 | 20.01 | 2.67 | 1/3 | 0.0144* | protective stop, 6/10 |
| final3b same settings, retry | 28.18 | 2.53 | 3/4 | 0.0447 | 10/10 |
| lead3 earlier PNG check, discarded | 29.83 | 2.60 | 3/6 | 0.0530 | 10/10 |

The retry saved 3.34 s against plain0, with identical fields and no extra gestures. Review began **later** (20.78 vs 19.50 s), then took 7.41 vs 12.02 s to finish with drafting and verification overlapped. First actor delta rose from 1.25 to 1.57 s. The retry is evidence of feasibility, insufficient evidence of a repeatable overall gain or equal reliability. No model silence was observed in the successful retry. The aborted run remains in the denominator. We retained the protective check.

Example from final3b, seconds since task start:

```text
5.433  dispatch next page
5.558  motion detected
5.699  frame selected during braking
5.747  drag returned
5.927  audit finished
5.931  actor request sent
5.991  previous action marked applied
6.055  feedback
6.279  candidate adopted, 350 ms head start
7.499  next action ready
7.911  next dispatch
```

Six selections preceded the end of the drag. In the example transmission overlapped verification only. The three adopted previews started 350, 335 and 332 ms before adoption. Median selected frame to send was 226 ms for those three. Dispatch is serialized. A preview hit only establishes reuse. An unused preview can be interrupted before billing or after useful work. Avoid counting its entire lead as time saved.

## Reproduction and limits

Use `bench/live/twin/run.py --help`. For the parallel path set `PHONEDIVE_ENGINE=parallel PHONEDIVE_STAGE=3 PHONEDIVE_PIPELINE=1 PHONEDIVE_BRISK=1 PHONEDIVE_PARALLEL_REVIEW=1`. Set `PHONEDIVE_MODEL_WAIT=1` for explicit model silence. Stage 1 starts a bounded observer and executor, stage 2 adds motion compensation and reuse, stage 3 adds interruption and handoff support. Only one candidate can be outstanding alongside the active request. A unique local patch can correct a translated tap. Pixel noise or one-pixel settling alone cannot authorize a tap. A new goal version or scene change invalidates work. Audit and final acceptance remain required.

The separate prerecorded speech test fed the local recognizer silently during actual device control. Speech onset to receipt was 602 ms for stop and 1242 ms for a correction. The dispatch fence closed within 0.02 ms of receipt in both cases. A pending physical gesture can still finish. The task changed from ten movies to two and both were returned. A separate scripted Studio takeover inhibited dispatch, then resumed on explicit handback with a confirmed observation and fresh frame. No actions during pause. This does not measure a live microphone or a human driving the phone.

`python bench/live/parallel/report.py RUN_DIR ...` regenerates [numeric results](results.json) from private events. Gaps exclude W and are medians between successive events. Applied includes app switches where early versions lacked dispatch events. Preview misses cover only speculative requests. * marks incomplete usage receipts. Estimates use the repository benchmark assumption (input − 0.95 × cached + 0.25 × writes + 5 × output) / 1e6 USD. They exclude missing receipts and are not invoices.

[Separate cache and model-silence probes](CACHE.md)

[Voice interruption and provider comparisons](PROVIDERS.md)

[Shorter drags, list extraction and independent review on a real phone](LIST.md)

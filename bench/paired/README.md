# Can we both make the movie?

[English overview](../../README.md) · [中文结果](../../README.zh-CN.md) · [Eight runs](metrics.csv) · [Checkpoints and action times](checks.json) · [All adapter trials in this series](attempts.csv)

Two tasks on one USB-connected Xiaomi, 21 December 2026. Each controller had a 300 s limit, with a prompt to start wrapping up around 210 s. The film task started on the Beijing movie list. The one-way rental dates were prefilled in both apps. No bookings, account changes or payments were part of either task. Public recordings cover only selected screens. We keep full recordings, credentials, prompts with locations and unedited answers out of this repository.

## What actually happened

**Movie night.** Two people leave different offices at 18:00. For the next evening, compare two cinemas in Maoyan and check two commutes to the chosen screening in Amap. Compare transit and taxi estimates, include transfer details and add an explicit buffer. No dinner or trip home in this version.

| ID | What made the difference |
|---|---|
| pd2 | Checked a 19:50 and a 19:30 option. The 19:30 choice left 38 and 29 minutes after adding 10 minutes to each transit estimate. One transfer station was missing. The listing used a relative date, so the answer flagged the unverified year. |
| cd | Checked one cinema. Two transit alternatives per person, incomplete transfer details. |
| fd5 | Checked one cinema. The cinema and map branch names differed. The final answer acknowledged uncertainty. |
| ld1 | Earliest delivery. Flagged that a 19:00 option could leave one person arriving at 19:07 with its buffer. A later alternative was not fully verified. |

**Rental.** Five passengers, four 24-inch cases, three different SUVs, Yining Airport to Urumqi Airport, noon Jan 1–4, 2027. Compare Ctrip and Qunar. Meituan was excluded for everyone after a verification challenge. A labeled estimate could earn partial credit when the final quote required entering a booking flow.

| ID | What made the difference |
|---|---|
| pr3 | Saw five listings, examined one fee breakdown. A protected operation halted input at 91.5 s. The built-in summary used 13 notes and finished at 107.0 s. |
| cr | Best score. Identified listing vs detail price differences. Three high-coverage estimates still lacked complete fee and exclusion evidence. |
| fr2 | Two insurance estimates and one list price. Mixed delivery terms across vendors. |
| lr1 | Three models and two breakdowns. A fee screen seen earlier was absent from the answer. |

## Reading the data

- **One observation per cell.** PhoneDive and an isolated single Codex CLI session are same-day retained runs. Each port uses its last run after integration work. We reused those baselines. The short hashes identify the user brief, not the system prompt. Model recorded as `gpt-6.1-terra` through the OpenAI API. Sessions were sequential. No independent blind grading. Inventory, route estimates, ordering, history and network conditions could vary.
- **Development builds.** The tested controllers evolved independently of this release branch. These artifacts support checking the arithmetic and inspecting selected behavior. They do not pin every dependency or reproduce the original online inventory. This is a small case study, not a general success rate.
- **Controller boundary.** Our harness provided Android observations, input, transport and timing to [Freefall](https://github.com/walidboulanouar/freefall) 0.3.0 Brain and [Linger-Skydive](https://github.com/simplexai-labs/linger-skydive) core 0.1.0 PlannerLoop. These are port results. No stock desktop ranking or native-support failure rate can be inferred. Neither port used a separate rescue answer on the retained runs. Freefall produced its own answer in both cases with an unverified terminal state.
- **Integration trials.** In [attempts.csv](attempts.csv), fd2–fd4 and fr1 include a read-only rescue after the controller stopped. Compare native_grade with grade. Wall time and tokens include rescue. We fixed problems with app names, input focus metadata and post-action feedback. Linger's rental port included later search hints and usage collection changes. Development retries are excluded from per-run estimates. Do not pool attempts across versions. See [Android port troubleshooting](../life/android-port-notes.md) and [earlier, longer tasks](../life/legacy.md) separately.
- **Time.** Elapsed includes final synthesis. Action timestamps include waits. Compute consecutive gaps in seconds, round each to milliseconds, then take the median. The ratio of two median gaps describes cadence. It cannot be applied to task duration. The time from last action to answer also matters.
- **Cost.** Recorded estimate per million tokens used for this experiment, in USD. Ordinary input 1.00, cached reads 0.05, writes 1.25 and output 5.00. Subtract reads and writes from total input before applying rates. CLI usage is one session aggregate. fd5 has 75 of 76 receipts. Totals include cached reads, which explains why fewer tokens need not cost less. No hardware, human review or subscription cost is included. Estimates are not invoices or current price quotes.

## Scoring key

Each item in [checks.json](checks.json) contains delivered points, observed points and evidence times in seconds. Score 0 for missing, 1 for partial and 2 for supported and complete. Normalize the delivered total to 100. The study threshold is 80, with individual gaps still reported. An observed price that never reached the answer earns no delivery credit.

| # | Cinema · 20 possible | Rental · 24 possible |
|---|---|---|
| 1 | Two venues and compromise | Locations and same 72 h |
| 2 | Movie, date and branch | Two like-for-like platforms |
| 3 | Time and price terms | Three SUVs and suppliers |
| 4 | Origin A and destination | Guaranteed model and seats |
| 5 | Route A, transfers, duration | Luggage with all seats occupied |
| 6 | Origin B and destination | Winter tires, drive type and restrictions |
| 7 | Route B, transfers, duration | Top protection name and cost |
| 8 | Mode comparison | Deductible and exclusions |
| 9 | Both arrivals and buffers | One-way and mandatory fees |
| 10 | Choice, timing basis and risks | Three all-in prices and discount terms |
| 11 | | Deposit and mileage |
| 12 | | Ranking, gaps and questions for vendor |

Run `python3 bench/paired/verify.py` from the project root. It needs only Python 3.10+. It checks counts, time ranges, scores, cadence and costs. It cannot independently judge the withheld screens. The [interactive replay](../../demo.py) shows selected keyframes and a condensed Chinese delivery from pd2. The [clip](../../docs/media/cinema.mp4) samples each phone recording at 4 frames per source second and plays both at 4× for the first 74 seconds.

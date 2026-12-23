# PhoneDive · Skydive-style Phone Use for Android

**Continuous screen observation. Native Android gestures. Standard vision models.** Run on a Mac with a USB phone or emulator. Open source under MIT, independently built and inspired by [OpenAI Skydive](https://openai.com/index/meet-skydive/).

[简体中文](README.zh-CN.md) · [Offline demo](#try-the-replay) · [Connect Android](#connect-android) · [Speed data](bench/live/fixed-pairs.json) · [Four-agent scores](bench/paired/README.md) · [Native macOS app](docs/native.md)

## The app opens before the voice turn ends

[Watch the early launch · 28 s](docs/media/early-open.mp4) · [Take over and ask a follow-up · 58 s](docs/media/handover.mp4) · [Field notes](bench/field/README.md)

“Open Maoyan and tell me…” The movie app is visible at **8.94 s**. Local ASR marks the end of the utterance at **10.86 s**. Only an allowed app launch can start early. In the second clip, a person takes over between questions and picks another film. PhoneDive remembers the first film and correctly finds a tie at 151 minutes each.

Real phone, synthesized Mandarin streamed in real time, scripted gestures for the human turn. Microphone range was not tested.

## Can two commuters make the same movie?

[![Four controllers on one Xiaomi. Watch the first 32 seconds and compare full-task results.](docs/media/race.gif)](docs/media/race.mp4)

[Watch in HD · 14 s](docs/media/race.mp4) · First 32 seconds at 4×, then full-task results. The PhoneDive recording is the 163.7 s run with routes to both cinemas.

| PhoneDive on device | Score | End to end | Median action gap | Cached input | Est. USD |
|---|---:|---:|---:|---:|---:|
| Dec 21 reference | 95 | 205.9 s | 3.22 s | 77.1% | $0.2672 |
| Two showtimes, two routes to the winner | 95 | **125.1 s** | 2.90 s | 76.3% | **$0.1834** |
| Both routes to both cinemas | **100** | 163.7 s | **2.29 s** | **83.6%** | $0.2521 |

The two 95-point runs differed by **39.3%** in elapsed time. The reduction vs a post-merge 171.4 s control was **27.0%**. On the 100-point run the actor read 89.1% of input from cache. Whole-task share exceeded the two Android ports and trailed Codex CLI. Skydive scored 95 in **203.6 s of active time** via a separate desktop mirror. It set 18:00 departures. PhoneDive used night estimates plus explicit buffers as allowed. Clocks, routes and services differ. These examples do not establish a general speed ratio. Our best one-way rental attempt in this round scored 70.8, below the 80-point threshold.

[Scores, usage and misses](bench/field/README.md) · [Reference table](bench/paired/metrics.csv) · [Dual-track notes in Chinese](docs/dual-track.md)

## A second between gestures

[Watch the 21 s comparison, Chinese captions](docs/media/pace.zh-CN.mp4) · [All five runs](bench/field/README.md#how-long-between-gestures)

Eight films, two schedules, 52/52 on each attempt. The last two runs had median action gaps of **1.16 s and 1.14 s**. One delivered in 78.1 s with just 15 actor responses for 35 actions. The model can reserve visible targets. The executor rechecks the list and target before resuming. A development run spent 182.8 s revisiting evidence. Cross-app forms remain slower.

## Three earlier list tasks

| **3.62×** end-to-end speed vs Codex CLI | **95/100** for a separate cross-app task |
|---|---|
| Three selected real-phone task pairs. **901.7 → 248.9 seconds** total. Both scored 194/194. | Movie tickets + two commutes. **15 points higher, 36.7 seconds sooner** than Codex CLI. |

[![Synchronized Xiaomi recordings on Douban. At 80 seconds PhoneDive had reached all eight film detail checkpoints and Codex CLI had reached two.](docs/media/speed.gif)](docs/media/speed.mp4)

[Watch in HD · 32 s](docs/media/speed.mp4) · Both recordings play at 4× for the first 89 seconds. The counters follow reviewed film detail screens. The end card reports the full task including the answer.

## Speed · Eight films in 89 seconds

Start on Douban. Check the first eight films, then choose the highest-rated pair that fits between 7 PM and 11:30 PM with a 15-minute break. **At 80 seconds PhoneDive had reached 8/8 film details. Codex CLI had reached 2/8.** Both ultimately got the answer right.

| Selected Android tasks · Dec 18 | Codex CLI | PhoneDive | Time ratio | Score on each side |
|---|---:|---:|---:|---:|
| [Program a double feature from 8 films](docs/movies-fixed.svg) | 337.23 s | **89.17 s** | 3.78× | 52/52 |
| [Choose trains for a conference from 12 options](docs/conference-timeline.svg) | 265.66 s | **68.76 s** | 3.86× | 78/78 |
| [Select a book pair under budget from 10 titles](docs/reading-timeline.svg) | 298.81 s | **90.98 s** | 3.28× | 64/64 |
| **Combined** | **901.70 s** | **248.91 s** | **3.62×** | **194/194** |

One Xiaomi, same model, different service paths (Codex CLI account vs Responses API). Time starts on an open list and ends at delivery, excluding setup and reset. Only the film pair was explicitly committed to running both ways regardless of outcome. These three successful pairs illustrate speed on list-heavy tasks. Across [34 development runs](bench/live/android-results.json), PhoneDive passed 7/24 and CLI 6/10 on different mixes of tasks and versions. Those totals do not estimate comparative reliability.

[Run notes and limits](docs/live-results.md) · [Event times and checks](bench/live/fixed-pairs-events.json) · [Recalculate](bench/paired/README.md#reproduce-the-headlines)

## Dec 21 snapshot · Four agents, two apps, one movie night

Two people leave work at 6 PM. Check two cinemas in Maoyan and use Amap to pick a screening both can make. PhoneDive chose **19:30**, leaving **38 and 29 minutes** after transit buffers. It missed one transfer station. The fastest agent, Linger, flagged a 19:07 arrival for a 19:00 showing.

[Watch the separate cinema comparison](docs/media/cinema.mp4) · Dec 21, same Terra API and user brief. Each time and cost below belongs to the **last independent answer**. The first score shows the initial formal run. Freefall and Linger used our Android adapters.

| Controller | First score | Extra runs | Final score / 100 | Time | Tokens | Est. API cost |
|---|---:|---:|---:|---:|---:|---:|
| **PhoneDive** | **95** | 0 | **95** | 205.9 s | 753,579 | $0.2672 |
| Codex CLI | 80 | 0 | 80 | 242.6 s | 1,965,415 | **$0.1692** |
| [Freefall](https://github.com/walidboulanouar/freefall) port | 0 | 5 | 75 | 216.1 s | ≥236,058 | ≥$0.3116 |
| [Linger-Skydive](https://github.com/simplexai-labs/linger-skydive) port | 0 | 1 | 80 | **201.5 s** | 301,824 | $0.2888 |

**No credit for outside help.** Freefall stopped early. Linger never delivered its first answer after a missing frame. The adapter changed between runs. Extra runs include engineering retests, not manual steps in a single session. Three Freefall rescue summaries earned **zero** independent points. PhoneDive also had a separate 12.9 s permission interruption before scoring started. [See every port attempt and setup exclusions](bench/paired/README.md#independent-delivery).

On this task PhoneDive saved **15.1%** in elapsed time vs CLI and cost **$0.098 more**. Linger finished 4.4 seconds earlier. One Freefall usage receipt is missing. The [later mirror trial](bench/field/README.md) records Skydive separately.

<details>
<summary>Where it broke · No agent verified all three SUV prices</summary>

**One-way SUV rental** — compare three vehicles, winter equipment, insurance and the final 72-hour price across two apps. **Every answer was partial.**

| Controller | Score / 100 | Time to partial answer | Tokens | Est. API cost |
|---|---:|---:|---:|---:|
| PhoneDive | 58.3 | 107.0 s | 234,349 | **$0.1031** |
| Codex CLI | **66.7** | 205.2 s | 1,540,557 | $0.1437 |
| Freefall port | 58.3 | 217.4 s | 246,691 | $0.3416 |
| Linger-Skydive port | 58.3 | 217.5 s | 418,212 | $0.4218 |

PhoneDive hit a safety stop at 91.5 seconds and summarized its findings. At 58.3 points its estimated cost was **69.8% below Freefall** and **75.6% below Linger**. No controller verified all three all-in quotes. Codex earned the highest score.

[Audit the checks and retries](bench/paired/README.md) · [CSV](bench/paired/metrics.csv) · [Earlier experiments](bench/life/legacy.md) · Recalculate with `python3 bench/paired/verify.py`.

</details>

## Try the replay

Python 3.10+ and a browser. No packages, keys or phone needed.

```bash
git clone https://github.com/hl-yang96/PhoneDive.git
cd PhoneDive
python3 demo.py
```

Scrub to **00:50** for a cancelled plan, **01:11** for the evening showtimes and **02:55** for the second commute. Click **看结论** for the edited answer. The Chinese Studio replay uses selected public frames and recorded event times. The last image stays visible between keyframes. Export a standalone copy with `python3 demo.py --save replay.html`.

![PhoneDive Studio · replay](docs/media/cover.jpg)

## What makes it mobile native?

- **A phone-sized input.** The scrcpy stream carries Android pixels over USB. No surrounding desktop. Preserve portrait aspect ratio, resize the long edge and encode selected frames for the model.
- **A small gesture vocabulary.** The model can send `N;` for the next page or `T x y;` for a tap. The driver handles drag distance, deceleration and release. Actual overlap depends on the app.
- **Continuous observation.** Screen decoding continues while the model reasons. A candidate action can arrive while the previous check is running. A single executor checks the latest window and screen before dispatch. It can discard a stale tap.
- **Two decision rates.** A fast actor selects a gesture. A background planner tracks missing evidence. Both can use the same model. Ordinary model calls still take turns. [How it works](docs/dual-track.md) · [Planner memory](docs/planning.md)
- **One window.** Type a task, watch a read-only preview, inspect the timeline, then copy the answer. Optional [local Mandarin voice](docs/voice.md) supports push-to-talk, interruption and follow-up questions. The model still receives selected images and text.

## Connect Android

Live Studio is an **alpha for supervised browsing**. Use macOS, Python 3.12, Chrome, Swift command-line tools and [Android platform tools](https://developer.android.com/tools/releases/platform-tools). Start one emulator or authorize USB debugging on an unlocked test phone. Open Clock. Set `OPENAI_API_KEY` in your environment or sign in to the Codex CLI with access to the configured model.

```bash
# From the cloned repository
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install '.[bench]'
phonedive setup
phonedive doctor
phonedive-studio
```

Ask **“Read the time on screen. Do not tap.”** For multiple devices, add `--serial DEVICE` to doctor and Studio. Starting Studio on Xiaomi, Launcher3 or Pixel Home opens the local app picker. From inside an app, use `phonedive-studio --choose-apps` for multi-app tasks. Try “Find a train to Shanghai tomorrow” and let the model choose an app from your selection. [App selection and voice setup](docs/voice.md)

**Use public screens only.** Cloud calls can incur charges and reveal private content. Keep other controllers closed. Avoid logins, purchases and sensitive apps. Esc stops future actions. It cannot undo a gesture already sent.

[Operator guide](docs/guide.md) · [Security](SECURITY.md) · [Research notes](docs/skydive.md) · [Contribute](CONTRIBUTING.md)

**Help us break it.** Can you find a public list where a bounded swipe skips a row? [Report a reproducible case](https://github.com/hl-yang96/PhoneDive/issues/new?template=android.yml) with the Android version and expected overlap. Leave out personal data.

Inspired by [OpenAI Skydive](https://openai.com/index/meet-skydive/) and the open-source projects above. Independent project. Code is MIT-licensed. Third-party app content belongs to its respective owners.

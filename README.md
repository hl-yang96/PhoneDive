# PhoneDive

**Give your agent a phone.** Skydive-inspired visual control for Android. A standard vision model watches selected frames, chooses gestures and checks the result across apps. Run it on a Mac with a USB phone or Android emulator.

[简体中文](README.zh-CN.md) · [Try the replay](#try-the-replay) · [Connect Android](#connect-android) · [Benchmark data](bench/paired/README.md) · [MIT](LICENSE)

![PhoneDive Studio replaying a real cinema search with a phone preview, task and action timeline](docs/media/cover.jpg)

> Two people leave work at six, across town from each other. Find a movie they can both make. Check two cinemas, compare ticket conditions and verify both commutes on a map.

**95/100 in 205.9 seconds.** In one paired Xiaomi run, PhoneDive checked a second cinema and answered **36.7 seconds earlier** than Codex CLI. It also cost **$0.098 more**. Both missed transfer details.

[![Selected frames of the same task on PhoneDive and Codex CLI with synchronized clocks and full-run scores](docs/media/cinema.gif)](docs/media/cinema.mp4)

[Watch the 30-second comparison](docs/media/cinema.mp4) · First 74 seconds at 4×, then full-task results. The ticks include waits. The two sessions ran separately.

## Try the replay

Python 3.10+ and a browser. No packages, keys or phone needed.

```bash
git clone https://github.com/hl-yang96/PhoneDive.git
cd PhoneDive
python3 demo.py
```

Scrub to **00:50** for a cancelled plan, **01:11** for the evening showtimes and **02:55** for the second commute. Click **看结论** for the edited answer. The Chinese Studio replay uses selected public frames and recorded event times. The last image stays visible between keyframes. Export a standalone copy with `python3 demo.py --save replay.html`.

## One phone, four controllers

One retained run per controller and task on the same Xiaomi with the same user brief and Terra API. These are development snapshots. The public checkout can replay the examples. Live results will vary. Freefall and Linger used our Android ports. We did not benchmark OpenAI Skydive.

**01 · Movie night** — showtimes in Maoyan, two routes in Amap. Higher scores mean more of the requested evidence made it into the answer.

| Controller | Score / 100 | Time to answer | Median action gap | Tokens | Est. API cost |
|---|---:|---:|---:|---:|---:|
| **PhoneDive** | **95** | 205.9 s | **3.224 s** | 753,579 | $0.2672 |
| Codex CLI | 80 | 242.6 s | 6.540 s | 1,965,415 | **$0.1692** |
| [Freefall](https://github.com/walidboulanouar/freefall) port | 75 | 216.1 s | 5.014 s | ≥236,058 | ≥$0.3116 |
| [Linger-Skydive](https://github.com/simplexai-labs/linger-skydive) port | 80 | **201.5 s** | 3.248 s | 301,824 | $0.2888 |

**2.03× the action cadence** of Codex CLI (6.540 ÷ 3.224). PhoneDive took 47 actions versus 28. End-to-end time fell **15.1%**. Linger finished 4.4 seconds earlier than PhoneDive, but one arrival fell after its chosen showtime with its own buffer. One Freefall receipt is missing.

**02 · One-way SUV rental** — compare three vehicles, winter equipment, insurance and the final 72-hour price across two apps. **Every answer was partial.**

| Controller | Score / 100 | Time to partial answer | Tokens | Est. API cost |
|---|---:|---:|---:|---:|
| PhoneDive | 58.3 | 107.0 s | 234,349 | **$0.1031** |
| Codex CLI | **66.7** | 205.2 s | 1,540,557 | $0.1437 |
| Freefall port | 58.3 | 217.4 s | 246,691 | $0.3416 |
| Linger-Skydive port | 58.3 | 217.5 s | 418,212 | $0.4218 |

PhoneDive hit a safety stop at 91.5 seconds and summarized its findings. At 58.3 points its estimated cost was **69.8% below Freefall** and **75.6% below Linger**. No controller verified all three all-in quotes. Codex earned the highest score.

[Audit the checks and retries](bench/paired/README.md) · [CSV](bench/paired/metrics.csv) · [Earlier experiments](bench/life/legacy.md) · Recalculate with `python3 bench/paired/verify.py`.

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

Ask **“Read the time on screen. Do not tap.”** For multiple devices, add `--serial DEVICE` to doctor and Studio. To allow two apps, open the first one and launch with `phonedive-studio --package com.sankuai.movie --companion com.autonavi.minimap`.

**Use public screens only.** Cloud calls can incur charges and reveal private content. Keep other controllers closed. Avoid logins, purchases and sensitive apps. Esc stops future actions. It cannot undo a gesture already sent.

[Operator guide](docs/guide.md) · [Security](SECURITY.md) · [Research notes](docs/skydive.md) · [Contribute](CONTRIBUTING.md)

**Help us break it.** Can you find a public list where a bounded swipe skips a row? [Report a reproducible case](https://github.com/hl-yang96/PhoneDive/issues/new?template=android.yml) with the Android version and expected overlap. Leave out personal data.

Inspired by [OpenAI Skydive](https://openai.com/index/meet-skydive/) and the open-source projects above. Independent project. Code is MIT-licensed. Third-party app content belongs to its respective owners.

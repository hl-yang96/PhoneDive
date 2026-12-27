# PhoneDive

## 0.4 preview

[Android 0.4.14 APK](https://github.com/hl-yang96/PhoneDive/releases/download/v0.4.14-preview/Doujie-PhoneDive-0.4.14-arm64.apk) · [Desktop downloads](https://github.com/hl-yang96/PhoneDive/releases/tag/v0.4.0-preview) · [Desktop guide](desktop/README.md) · [Doujie for Android](https://github.com/hl-yang96/open-doubao-phonedive)

This preview shares one visual controller across the Android app and the macOS, Windows and Linux desktop builds. Microphone use is optional. The experimental iPhone Mirroring mode requires a compatible Mac, a paired iPhone and user-granted system permissions. It has not been verified on a physical iPhone. For background tasks, choose a [secondary display](android/docs/background.zh-CN.md) via scrcpy or experimental on-device Shizuku. Android 0.4.14 supports follow-up voice commands without repeating the wake phrase. Some apps disallow additional displays. This is an independent project. The code license does not grant rights to third-party characters, trademarks or brand assets.

**A phone-native alternative to OpenAI Skydive.**

Talk naturally. Watch it act. Take over anytime.

[简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Documentation](docs/native.md) · [Roadmap](#roadmap)

![PhoneDive operating a real phone, 1× real time, muted](docs/media/ctrip-live.gif)

**1× real time · No speedup · Muted** · [Watch MP4](docs/media/ctrip-live.mp4). A historical voice-driven phone run; macOS presentation and action cues are composited from the same recording. [Source and measurements](bench/live/native-ctrip.md).

## Built for phone use

- **Streaming input.** Start acting on partial transcripts; keep adding conditions and corrections as you speak.
- **Parallel actor and planner.** The actor drives the phone while background planning tracks evidence and reviews results.
- **Incremental visual context.** Append observations within context segments, reuse supported model continuations, and summarize history in the background.
- **Your model, your account.** Use local Codex CLI with your ChatGPT login, or connect OpenAI / DeepSeek APIs.

## Quick start

Currently: **Mac app + USB-connected Android phone**. Requires macOS 14+, Python 3.12, Swift command-line tools and [ADB](https://developer.android.com/tools/releases/platform-tools).

```bash
git clone https://github.com/hl-yang96/PhoneDive.git
cd PhoneDive
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install .
phonedive setup
PYTHON="$VIRTUAL_ENV/bin/python" bash mac/build.sh
open build/PhoneDive.app
```

Enable USB debugging on your phone, unlock it and authorize this computer. Close other phone controllers. On first launch, choose **local Codex → sign in and use Codex**, or configure an API provider. Model access, limits and charges depend on your account.

Try **“Read the time on screen. Do not tap.”** For voice, install `python -m pip install '.[voice]'`, configure Bailian transcription and allow microphone access. Click, drag or scroll the mirror to take over; × stops actions and listening.

[Setup, authorization and USB troubleshooting](docs/native.md) · [Model and voice configuration](docs/native.md#openai-api-双轨模式). This source build depends on its Python environment; rebuild after moving it.

## Benchmarks

### Historical equal-score task pairs · Dec 18, 2026

| Task | Score, both controllers | PhoneDive | Codex CLI |
|---|---:|---:|---:|
| Eight-film Douban comparison | 52/52 | 89.17 s | 337.23 s |
| Conference trains | 78/78 | 68.76 s | 265.66 s |
| Reading-group selection | 64/64 | 90.98 s | 298.81 s |

Selected historical pairs with final answers included. Same requested model; PhoneDive used the Responses API, Codex CLI its account service. Prepared list pages, different contexts and service paths: not a general speed claim. [Traces and verification](bench/paired/README.md#reproduce-the-headlines).

### Historical cinema + two commutes · Dec 21–22, 2026

| Controller | Delivery time | Score |
|---|---:|---:|
| PhoneDive · date_release | 125.1 s | 95/100 |
| Freefall · Android port | 216.1 s | 75/100 |
| Linger · Android port | 201.5 s | 80/100 |
| Codex CLI | 242.6 s | 80/100 |
| OpenAI Skydive · desktop mirror | 203.6 s active; recall +9.9 s | 95/100 |

One selected run per row, across development versions. Ports do not represent the official desktop products. Skydive used a different activity clock; its model and usage were unavailable, and a later text-only recall recovered the original answer. These are not matched API timings or a ranking. [Evidence and limitations](bench/field/README.md).

### Latest rental-task development snapshot · Dec 24, 2026

| Controller | Delivery / stop | Score |
|---|---:|---:|
| PhoneDive dev snapshot | Answer at 110.2 s | 8/10 |
| Linger · core + Android transport | No answer; stopped at 178.5 s | Not delivered |
| Codex Desktop · Terra · ADB | Answer at 437.0 s | 9/10 |

The Codex answer covered more requirements and exceeded the five-minute limit. Linger inspected both platforms but stopped on a post-action frame error. Different starting screens, contexts and interfaces; sequential single runs, not interleaved A/B. The PhoneDive experimental snapshot is not published on `main`. No same-task rental run of Skydive or Freefall is included. [Methods, coverage, latency, cache and cost estimates](bench/field/2026-12-24-phone-native.md).

## Roadmap

Bring phone use closer to the phone itself:

- **Android app — in development.** Run the agent directly on the phone; not a published stable release.
- **iOS device support — planned.** Bring connected iPhones into the workflow.
- **iOS app — planned.** Explore a native on-phone experience within platform capabilities.

## Evidence and contributing

[Demo measurements](bench/live/native-ctrip.md) · [Historical runs and failures](bench/field/README.md) · [Scoring](bench/paired/README.md) · [Architecture](docs/native.md) · [Contributing](CONTRIBUTING.md)

Supervised alpha. Screens and conversation go to your selected model; voice goes to ASR. Privacy checks can miss sensitive content. Handle login, verification, permissions and transactions yourself. Already-dispatched actions cannot be recalled. [Security](SECURITY.md).

Independent implementation inspired by [OpenAI Skydive](https://openai.com/index/meet-skydive/). MIT-licensed code; third-party services and content retain their own terms.

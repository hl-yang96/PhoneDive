# PhoneDive · Use your Android phone with AI

**Say “open Ctrip,” and PhoneDive taps the icon 1.04 seconds later.** Measured from the first actionable transcript. Keep talking about your destination, change the date, or take over the phone yourself.

[简体中文](README.zh-CN.md) · [Get started](#connect-android) · [Native app and configuration](docs/native.md)

![Full Ctrip replay with a macOS presentation, 88.93 seconds, 1× real time, muted](docs/media/ctrip-live.gif)

Full demo · **88.93 s** · **1× real time, no speedup** · Muted · [MP4](docs/media/ctrip-live.mp4). Original replay: 85.93 s + 3 s final hold. macOS chrome and action cues are added for presentation; cues send no phone input. [Source and measurements](bench/live/native-ctrip.md). The blue waveform shows local input volume, not transcription completion.

## From opening Ctrip to trains and two hotels

The user adds requirements while speaking about a weekend trip. PhoneDive opens Ctrip from Home, looks up outbound and return trains, checks rooms at two hotels and delivers a summary.

| Dec 23, 2026 · Terra Fast · Physical Xiaomi phone | Observed |
|---|---:|
| Actionable transcript → first relevant tap | **1.04 s** |
| Median interval between phone operations | **2.05 s** (25 operations, 24 intervals) |
| Original speech begins → final answer | **81.38 s**, including **60.67 s** of speech |

One saved human recording replayed at 1× through the real model and phone executor. Operations are timed when input is sent. [Method, limits, 93.1% actor cache reads and redacted calculations](bench/live/native-ctrip.md).

## How it works while you speak

- **Native phone interaction.** Connect a physical phone over USB or an emulator over local ADB. Click, drag and scroll the Mac mirror. Manual takeover revokes old actions that have not entered the transport.
- **Ordinary vision models with streaming speech.** Transcripts keep updating, so the controller can act once enough information arrives while you add conditions, correct yourself or ask a follow-up. The model still receives selected images and text in separate requests.
- **Two concurrent decision tracks.** A fast actor picks the next action while a background planner tracks evidence and reviews results. Append-only segments and background summaries bound history. A late planner does not freeze phone operation.

Inspired by [OpenAI Skydive](https://openai.com/index/meet-skydive/)'s continuous human–AI interaction. PhoneDive is an independent, MIT-licensed implementation with continuity managed by the client. [Earlier public voice demo](docs/media/early-open.mp4) · [Earlier handover demo](docs/media/handover.mp4)

## Connect Android

You need **macOS 14+, Python 3.12, Swift command-line tools and [ADB](https://developer.android.com/tools/releases/platform-tools)**. Reuse the ChatGPT login in your local [official Codex CLI](https://developers.openai.com/codex/cli/) without entering another API key, or choose OpenAI / DeepSeek API.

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

On first launch, choose **local Codex → sign in and use Codex**. Confirm an existing ChatGPT login, or authorize through the official CLI. Available models, usage limits and charges depend on your account and service terms. Existing configurations open directly into the workspace. The settings button at the top right lets you change providers or refresh detection.

On your phone, enable **Developer options → USB debugging**, connect a data cable to your Mac, unlock the phone and allow this computer to debug it. The window shows specific steps and a refresh button for missing, unauthorized or offline devices. Emulators connect through local ADB. Close other phone controllers.

Start with **“Read the time on screen. Do not tap.”** Text needs no speech key. Microphone input is optional: install `python -m pip install '.[voice]'`, configure Bailian transcription and grant macOS microphone access. × stops the operation and listening. See [native configuration](docs/native.md) for API key files, login recovery, Codex version requirements and multiple devices. This development build depends on the current source directory and Python environment. Rebuild after moving them.

Without a phone or account, run `python3 demo.py` for a browser replay of existing public frames. No dependencies required. It is a historical Studio demo, separate from the Ctrip run above.

## Selected historical runs on the same tasks

Each cell is **score / full-task seconds**, including the final answer. Each column uses its own shared task brief.

| Controller | Cinemas and two commutes | Three SUVs across rental apps |
|---|---:|---:|
| PhoneDive | **95 / 125.1** | **70.8 / 175.3** |
| [Freefall](https://github.com/walidboulanouar/freefall), Android port | 75 / 216.1 | 58.3 / 217.4 |
| [Linger](https://github.com/simplexai-labs/linger-skydive), Android port | 80 / 201.5 | 58.3 / 217.5 |
| Codex CLI | 80 / 242.6 | 66.7 / 205.2 |

PhoneDive entries are later development selections. Freefall and Linger entries are independent runs after fixes to our Android adapters. These single runs span versions and do not rank the original desktop products. No controller verified all three final all-in rental quotes. PhoneDive also missed the 80-point threshold. [Runs, failures and usage](bench/field/README.md) · [Frozen comparison and scoring](bench/paired/README.md)

## Limits and further reading

This is a supervised alpha. Screen images, app names and conversation go to the selected model. Microphone audio goes to the transcription service. Calls can incur charges. Redaction and visual checks can miss sensitive content: try only public pages you authorize. Handle login, verification, permissions and transactions yourself. Actions already inside the device transport cannot be undone, and new speech cannot always change an action in time.

[Native architecture, context and takeover](docs/native.md) · [Historical dual-track experiments](docs/dual-track.md) · [Earlier planner implementation](docs/planning.md) · [Browser Studio guide](docs/guide.md) · [Measurement boundaries](docs/measurement.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md)

Code is MIT-licensed. Third-party services, models and app content retain their own terms. Reproducible issues are welcome. Leave out private screens, recordings and credentials.

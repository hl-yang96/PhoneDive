# PhoneDive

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

## Roadmap

Bring phone use closer to the phone itself:

- **Android app — in development.** Run the agent directly on the phone; not a published stable release.
- **iOS device support — planned.** Bring connected iPhones into the workflow.
- **iOS app — planned.** Explore a native on-phone experience within platform capabilities.

## Evidence and contributing

[Demo measurements](bench/live/native-ctrip.md) · [Historical runs and failures](bench/field/README.md) · [Scoring](bench/paired/README.md) · [Architecture](docs/native.md) · [Contributing](CONTRIBUTING.md)

Supervised alpha. Screens and conversation go to your selected model; voice goes to ASR. Privacy checks can miss sensitive content. Handle login, verification, permissions and transactions yourself. Already-dispatched actions cannot be recalled. [Security](SECURITY.md).

Independent implementation inspired by [OpenAI Skydive](https://openai.com/index/meet-skydive/). MIT-licensed code; third-party services and content retain their own terms.

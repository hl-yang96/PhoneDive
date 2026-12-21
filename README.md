# PhoneDive

**One instruction. A live Android screen. Watch the task unfold.** A Mobile Native take on Skydive and Freefall using ordinary vision models. Type or speak in Mandarin on your Mac. Follow live progress in Studio. Independent MIT project · Alpha · Supervised public browsing.

[简体中文](README.zh-CN.md) · [Start Studio](#live-desktop-console) · [Life Bench](bench/life/README.md) · [Design](docs/design.md)

![PhoneDive Studio showing a live Android emulator with task input, progress and results](docs/studio-android.png)

### 01 · Traditional Codex vs PhoneDive

|End-to-end task|Codex CLI|PhoneDive|Paired speedup|
|---|---|---|---|
|A movie date from two offices, dinner and the last train|1200.0s failed|180.3s failed / 219.9s failed|—|
|Two New Year leave options, flights, hotels and a snow fallback|Pending|383.0s failed|—|
|Community reviews, noise and three verified soy milk makers in the cart|Pending|Pending|—|

### 02 · Desktop and mobile controllers

|Controller|Integration|Tasks passed|Elapsed to stop|Reported tokens|
|---|---|---|---|---|
|[Skydive](https://openai.com/index/meet-skydive/)|Mac mirror|—|—|Plan usage pending|
|[Freefall](https://github.com/walidboulanouar/freefall)|Android port|0/2 tested|Date 5.2s / 22.6s<br>Trip 16.9s / 16.6s|Date 13,693 / 70,061<br>Trip 55,502 / 55,948|
|[Linger-Skydive](https://github.com/simplexai-labs/linger-skydive)|Android port|0/1 tested|Date 65.3s / 254.5s|Date 259,683 / 1,112,998|
|PhoneDive|Native Android|0/2 tested|Date 180.3s / 219.9s<br>Trip 383.0s|Date ≥765,467 / ≥908,025<br>Trip ≥1,496,437|

[Per-attempt data and failure analysis](bench/life/runs.json) · Development runs, 2026-12-21 Beijing time. Times include failed stops, separated by trial order. Speedup requires paired passes. The 3–5× figure is a target. Cost shows reported input plus output tokens, including cache hits. ≥ means partial receipts. Subscription cost is unknown. Ports share direct phone frames. Skydive uses a separate Mac mirror.

Evaluation in progress. Dashes mean unavailable. Direct capture avoids carrying unrelated desktop pixels. Window cropping can also remove this overhead. Actual costs depend on image history, retries, caching and usage receipts.

## Highlights

- **Mobile Native.** Stream portrait video over USB at up to 1280 px on the long edge. Use JPEG quality 89 for model frames. Short commands like `T x y;`, `N;` and `P;` drive taps and bounded paging with controlled release. Recheck list positions before resuming.
- **Continuous visual interaction.** Observe during execution and pre-read while verification runs. Ordinary vision calls remain turn-based. Only selected frames go to the model.
- **Two decision rates.** Terra chooses the next action. An asynchronous planner checks outstanding evidence and constraints. Earlier notes remain available during long navigation. At a repeat stop, Studio labels partial notes as unverified. Both default to Terra. Set `PHONEDIVE_PLANNER_MODEL` to a Responses model supporting low reasoning effort to change the planner.
- **Cross-turn repeat protection.** One writer. Withhold repeated gestures on unchanged screens, even across waits, and stop on a second refusal. Small legitimate changes can trigger a conservative stop.
- **Streaming Mandarin voice.** Push to talk or detect the end of one utterance. Optionally switch to an approved app before speech ends. Full queries wait for the final transcript. [Setup and tests](docs/voice.md)

[Research diary](docs/skydive.md) · [Failure cases](docs/live-results.md)

## Offline demo

Try stale-action cancellation using synthetic screens and scripted decisions, without a phone or API key.

```bash
# From this source directory, Python 3.12 recommended
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
phonedive demo
phonedive demo --interrupt --trace demo.jsonl
phonedive replay demo.jsonl
```

On Windows, activate with `.venv\Scripts\Activate.ps1` in PowerShell. The offline demo needs neither an API key nor ADB. For a fresh trace choose an unused path.

## Live desktop console

On macOS, install Python 3.12, Chrome, Swift CLI tools and Android Platform Tools. Start an emulator or authorize a USB phone. Unlock it and open a public app page. Sign in to Codex or set OPENAI_API_KEY.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install '.[bench]'
phonedive-studio
```

For a first check, open Android Clock before launch. The left pane should match the device. Select your configured provider and ask “Read the current time without tapping.” Run `adb devices` and specify `--serial DEVICE` with multiple devices. For custom SDK and virtual device paths, set ANDROID_HOME to the SDK and ANDROID_AVD_HOME to the directory containing the AVD files.
Studio auto-detects a single device and its foreground app. Repeat `--companion PACKAGE` to allow switching. First launch downloads and verifies the scrcpy server.

Optional Mandarin voice requires `python -m pip install ".[bench,voice]"` and `phonedive-voice setup` before launching Studio. [Voice guide](docs/voice.md)

Use `phonedive-studio --package com.douban.frodo` to pin an app. Acquire exclusive device access first. The preview is view-only. Enter a text task, follow progress and press Escape to stop future actions. Close the window to release the local lock. The desktop console has a Chinese interface.

For a supervised two-app task, start on the public movie list and run `phonedive-studio --package com.sankuai.movie --companion com.autonavi.minimap`. Only these two apps are in scope. Omit the companion to stay in one app. A package switch uses the Android launcher and requires a new foreground check.

Choose API streaming with OPENAI_API_KEY, experimental Codex streaming (CLI 0.179.0-alpha.5.1, local app-server stdio), or a separate CLI process per turn. All three send task data and images to the selected model. Use only supervised public browsing. System bars are masked but private content inside apps can still appear. Do not use a second controller concurrently.

## Bring your own phone

Install [Android platform tools](https://developer.android.com/tools/releases/platform-tools), put adb on PATH, enable USB debugging and authorize your computer on an unlocked test phone. Keep the device awake. Close other controllers. Some OEMs separately gate simulated input. A preview can work even if gestures are unavailable.

```bash
phonedive setup
phonedive doctor
```

Setup downloads the [official scrcpy 5.0.1 Android server](https://github.com/Genymobile/scrcpy/releases/tag/v5.0.1), verifies SHA-256 and caches it under ~/.phonedive. Doctor checks the artifact and device authorization. With multiple devices pass --serial DEVICE to each device command. The runtime holds a local file lock per device, which only coordinates cooperating PhoneDive instances.

### Find text on a real list, locally

Apple Silicon, Python 3.12. Open a public scrollable list. Supply the exact foreground package. The first inference downloads [Qwen3-VL 2B 4-bit](https://huggingface.co/mlx-community/Qwen3-VL-2B-Instruct-4bit). Use --weights /path/to/local/model and HF_HUB_OFFLINE=1 for offline use. Use trusted weights only.

```bash
python -m pip install '.[mlx]'
# Optional public fixture on compatible phones. Wait for the list to finish loading.
adb shell am start -a android.settings.LICENSE
phonedive find 'Android IMS' --package com.android.htmlviewer
phonedive find 'Android IMS' --package com.android.htmlviewer --apply --steps 3 --trace find.jsonl
```

Preview stops before input. With --apply the local model can only suggest scrolling down until it sees a candidate. It cannot tap. Verify the candidate on the phone. Package, license viewer and list contents vary by device. For a different public list, replace the package and target. Scrolling can still affect app state.

### Run a visual task with streamed model actions

The cloud adapter accepts a single text request. It is deliberately scoped to the system license viewer identified in [the device policy](src/phonedive/device.py). Set OPENAI_API_KEY securely in your environment. Check model access and charges before running.

```bash
phonedive run --cloud 'Find Android IMS, tap its link and read the two file names under used by.'
# From the top of the same list, enable real gestures
phonedive run --cloud --apply --steps 6 'Find Android IMS, tap its link and read the two file names under used by.'
```

Default model is gpt-6.1-terra. Use --model for a compatible Responses API model supporting image input and reasoning effort none. Even preview with --cloud sends selected JPEG frames, the task and action history to OpenAI with store=false. System bar masking cannot remove notifications and all personal data. Only use a public test screen. Ctrl+C stops the runner. A dispatched gesture cannot be undone.

## How it works

```text
Android ── scrcpy H.264 ──► latest frame ──► visual planner
   ▲                           │                │
   │                    change detector     short command
   └── ADB input ◄── focus, age and target checks ◄┘
```

Video stays local. The API receives selected frames and streams action text. Local find uses one binary decision per observed page. No microphone, root, accessibility service or private Skydive endpoint. The legacy demo is restricted to a viewer. The official desktop product and these Android measurements have different tasks and clocks.

See [design notes](docs/design.md) for timing limitations, failed runs and how the project draws on Freefall, Opensky and Opendyv. PhoneDive is unaffiliated with OpenAI or those projects.

[Run the on-device list benchmark](bench/README.md) · On the five-version Xiaomi fixture, median task time was 16.023 s with per-page screenshots and 3.760 s with moving-frame collection (3 trials each). The benchmark uses a specialized list reader and scripted navigation.

### Streaming Android agent on macOS

Open a non-sensitive app first. Install the package and run phonedive setup. Set PKG to the foreground package, and OPENAI_API_KEY in your environment. This command sends selected screenshots, task and history to the model and incurs API charges. Use only under supervision. It can affect your search history and clipboard.

```bash
phonedive-agent --apply --cloud --refresh-idle --review --synthesize --resume-list --record --package "$PKG" --steps 110 'Open three items from this list and compare prices and conditions. Browse only.'
```

This example uses the book and rail trial settings, including HTTP/2 negotiation and ADB paging. With --synthesize the reviewer also writes the final answer. Only enable --resume-list for read-only lists with independent targets. It allows the model to reserve follow-up actions, each conditional on a verified return to the same list.

The optional --review flag sends the task, notes, proposed answer and up to 16 observed images to a separate cloud request for a completeness check. This adds latency and cost. Missing source evidence cannot be verified.

Alternatively, start the local MLX server as described in the [research diary](docs/skydive.md). The current agent has no app-specific routes. The task starts in the specified foreground app.

```bash
phonedive-agent --apply --scroll-only --local --model "$MODEL" --package com.android.htmlviewer 'Scroll one page and report a visible library and version.'
```

Use --mode base for PNG observations, video for one decision per selected frame, or duplex (default) for interruptible streaming with guarded same-screen taps. Use --cloud instead of --local and --model to send selected frames and task history to OpenAI. Removing --scroll-only enables taps, Back and clipboard replacement. Run supervised. Text safety checks can miss targets. --record saves private video. REPORT means unverified evidence, exit 3. See the [Chinese guide](README.zh-CN.md) for details.

### Optional latency experiments

With cloud duplex, `--review` sends an independent read-only request containing the task, evidence notes, draft and up to 16 previously observed screenshots. Adding `--synthesize` delegates the final answer and calculations to that read-only request. Only a completed answer is delivered. Review can ask for more evidence or stop the task. It cannot dispatch device commands. Extra image requests increase cost and exposure.

`--hedge-after 2.6` starts at most one extra inference for a step if the primary has produced no output in 2.6 seconds. The controller consumes one output stream and cancels the other. Cancellation may not stop billing. Both options are off by default. The development trials and their failed attempts are documented in [live results](docs/live-results.md).


On a supervised read-only list, add `--resume-list` to `--review --synthesize` to allow up to three explicit continuations. Each visit can reserve further entries on the original screen, with an optional page turn at the end. The window, screen and target must match again after returning. A mismatch drops the reservation. See [benchmark instructions](bench/live/README.md).

# PhoneDive

**Continuous visual control for real Android phones. Ordinary vision API, native gestures, live progress.**

[简体中文](README.zh-CN.md) · [Start Studio](#live-desktop-console) · [Architecture](docs/design.md) · [Benchmarks](bench/live/README.md) · [Contributing](CONTRIBUTING.md)

Give one instruction by text or voice. Watch your phone compare listings, check details and work out a movie schedule. PhoneDive brings ideas from Skydive and Freefall to Android over USB. Independent MIT project, alpha, tested on Apple Silicon and one Xiaomi Android 15 phone. Supervised public browsing only.

## 01 · PhoneDive vs a traditional Codex agent

**3.62× faster across three paired tasks, with both paths passing all 194 checks.** Same phone and GPT-6.1 Terra. Times start at task submission on a prepared list and end at the final answer, including observation, reasoning, actions, waits and recovery.

|Task|Fresh Codex CLI session|PhoneDive|Speedup|Checks per side|
|---|---:|---:|---:|---:|
|[Schedule two films from eight](docs/movies-fixed.svg)|337.23 s|89.17 s|3.78×|52/52|
|[Compare twelve trains for a meeting](docs/conference-timeline.svg)|265.66 s|68.76 s|3.86×|78/78|
|[Choose a pair from ten books](docs/reading-timeline.svg)|298.81 s|90.98 s|3.28×|64/64|
|**Mean time**|**300.57 s**|**82.97 s**|**3.62×**|**194/194 total**|

All three fell within our 3–5× target. Observed range 3.28–3.86×, 72.4% less time overall. One historical pair per task across two apps, different service routes, predating the new voice and repeat checks. Broader success parity is unproven. [Failures and limitations](docs/live-results.md) · [Evidence](bench/live/fixed-pairs-events.json) · Recompute using `python bench/live/recheck.py fixed-pairs`.

## 02 · Desktop agents and Mobile Native

For the measured column, pick two of the top three movies on Douban and fit both into a specified time window. Mean time for successful runs and strict passes are shown. Freefall and Linger used upstream loops ported to the same phone driver. Desktop emulator pairings are listed separately for future trials.

|Configuration|Stock product + Android emulator|Same task on Xiaomi|Cost evidence|
|---|---|---|---|
|[Skydive](https://openai.com/index/meet-skydive/) + emulator|Unmeasured|Unmeasured|Plan usage unavailable|
|[Freefall](https://github.com/walidboulanouar/freefall) + emulator|Unmeasured|Port 29.13 s · 2/2|ff3 had 13 requests, bill unavailable|
|[Linger-Skydive](https://github.com/simplexai-labs/linger-skydive) + emulator|Unmeasured|Port 28.98 s · 1/2|lg3 had 14 requests, bill unavailable|
|**PhoneDive · native Android**|Direct USB|**19.47 s · 2/2**|r2 had 5 navigation first outputs + 1 multi-image review, incomplete billing data|

Same Terra model across phone runs. Request counts alone cannot show billed cost. A separate four-task Studio sample had about **$0.128** in reported usage combined, including planning and review. Some cancellations lack receipts. [Traces and harder tasks](bench/live/phone-compare/README.md) · [Cost methodology](docs/measurement.md)

Full-desktop capture can spend pixels on unrelated windows and shrink text after resizing. Across 11 real phone frames, direct capture kept the same 576×1280 phone pixels while using **21.65% fewer JPEG bytes** than embedding each in a flat 2048×1280 canvas. The phone occupied 100% vs 28.1% of the frame. Window cropping can close this gap. End-to-end cost also depends on image billing, caching and retries.

## Highlights

- **Mobile Native.** Stream portrait video over USB at up to 1280 px on the long edge. Use JPEG quality 89 for model frames. Short commands like `T x y;`, `N;` and `P;` drive taps and bounded paging with controlled release. Recheck list positions before resuming.
- **Continuous visual interaction.** Observe during execution and pre-read while verification runs. In one cinema query, a request started at 4.15 s, its first token arrived at 5.33 s, and the previous input check finished at 6.13 s. Ordinary vision calls remain turn-based. Only selected frames go to the model.
- **Two decision rates.** Terra chooses the next action. An asynchronous planner checks outstanding evidence and constraints. Both default to Terra. Set `PHONEDIVE_PLANNER_MODEL` to a Responses model supporting low reasoning effort to change the planner.
- **Cross-turn repeat protection.** One writer. Withhold repeated gestures on unchanged screens, even across waits, and stop on a second refusal. Small legitimate changes can trigger a conservative stop.
- **Streaming Mandarin voice.** Push to talk or detect the end of one utterance. Optionally switch to an approved app before speech ends. Full queries wait for the final transcript. [Setup and tests](docs/voice.md)

[Studio timing diagram](docs/dual-track.md) · [Research diary](docs/skydive.md) · [Failure cases](docs/live-results.md)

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

Optional Mandarin voice requires `python -m pip install ".[bench,voice]"` and `phonedive-voice setup` before launching Studio. [Voice guide](docs/voice.md)

With Chrome, Swift, ADB and an authorized Android phone on macOS, install with `python -m pip install '.[bench]'`, run `phonedive setup`, then `phonedive-studio --package com.douban.frodo` or substitute your foreground app's package. Acquire exclusive device access first. The preview is view-only. Enter a text task, follow progress and press Escape to stop future actions. Close the window to release the local lock. The desktop console has a Chinese interface.

For a supervised two-app task, start on the public movie list and run `phonedive-studio --package com.sankuai.movie --companion com.autonavi.minimap`. Only these two apps are in scope. Omit the companion to stay in one app. A package switch uses the Android launcher and requires a new foreground check.

Use OPENAI_API_KEY for streaming or a signed-in Codex CLI for slower, turn-based operation. Both send task data and images to the selected model. Use only supervised public browsing. System bars are masked but private content inside apps can still appear. Do not use a second controller concurrently.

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

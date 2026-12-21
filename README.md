# PhoneDive

**One instruction. A live Android screen. Watch the task unfold.** A Mobile Native take on Skydive and Freefall using ordinary vision models. Type or speak in Mandarin on your Mac. Follow live progress in Studio. Independent MIT project · Alpha · Supervised public browsing.

[简体中文](README.zh-CN.md) · [Start Studio](#live-desktop-console) · [Life Bench](bench/life/README.md) · [Design](docs/design.md)

![PhoneDive Studio showing a live Android emulator with task input, progress and results](docs/studio-android.png)

### 01 · Traditional Codex vs PhoneDive

**Time and quality side by side.** The pass mark is 80/100. Both drafts and passing answers are shown. Matched comparisons are labeled. The 3–5× figure remains a goal.

|End-to-end task|Codex CLI|PhoneDive|Elapsed time comparison|
|---|---|---|---|
|Movie date and last train|**629.2s** · 86.4/100 (c1c)|**528.2s** · 86.4/100 (p1c)|1.191× matched|
|One-way SUV rental|—|165.3s setup interrupted (pr3)|—|
|Soy milk makers and cart|241.7s setup interrupted (c3b)|306.9s setup interrupted (p3d)|—|
|Sayram trip (archive)|**1134.3s** · 65.4/100 (c2c)|**602.8s** · 73.1/100 (p2c)<br>369.3s setup interrupted (p2d)|1.88× observed ratio, unmatched|

Latest scored answer per task, plus the latest attempt if interrupted. Trip p2c retained two time filters. Both drafts lacked daily weather and a total budget. A later run p2d stopped at a carousel. Three cart additions were verified separately after intervention and excluded from automation scores.

### 02 · Desktop and mobile controllers

|Controller|Integration|Passed / tested|Delivery (date / rental / shop)|Elapsed (s)|Matched latency score|Reported tokens (M)|
|---|---|---|---|---|---|---|
|Codex CLI|CLI|1/1|86.4 / — / —|Date 629.2<br>Shop 241.7 stop|Date vs PhoneDive 83.9|c1c 8.684<br>c3b 1.998|
|[Skydive](https://openai.com/index/meet-skydive/)|Mac mirror|—|— / — / —|—|—|—|
|[Freefall](https://github.com/walidboulanouar/freefall)|Android port|0/1|— / — / 0|Date 57.3 stop<br>Rental 48.8 stop<br>Shop 10.3 stop|—|f1d 0.257<br>fr1 0.149<br>f3 0.028|
|[Linger-Skydive](https://github.com/simplexai-labs/linger-skydive)|Android port|0/1|— / 33.3 / —|Date 274.8 stop<br>Rental 108.3<br>Shop 165.9 stop|—|l1d ≥1.124<br>lr1 0.367<br>l3 0.548|
|PhoneDive|Native Android|1/1|86.4 / — / —|Date 528.2<br>Rental 165.3 stop<br>Shop 306.9 stop|Date vs Codex CLI 100|p1c ≥2.305<br>pr3 ≥0.657<br>p3d ≥1.472|

Usage includes cached input, output and work before interruptions. ≥ indicates a lower bound. Incomplete receipts prevent a cost ranking. Latency scores require matched conditions and two passes within five points, with 100 for the faster run. A dash means no eligible result or pair. Mobile capture avoids unrelated desktop pixels. Window cropping can help too. Bills depend on retries, caching and model pricing.

[528-second audit](bench/life/latency.md) · [Scoring](bench/life/README.md) · [Per-check records](bench/life/runs.json)

<details><summary>Development trials and interruptions, including the original brief</summary>

|Run|Case|Time|Coverage / delivery|Uncached / cached / output|Review|
|---|---|---|---|---|---|
|c1 · Codex CLI|Date|1200.0s|59.1 / 0|—|Timed out while checking the last connection. No itinerary delivered.|
|p1 · PhoneDive|Date|180.3s|27.3 / 0|≥ 202,829 / 560,709 / 1,929|Repeat guard stopped a valid local change in a time picker.|
|f1 · Freefall|Date|5.2s|0 / 0|3,443 / 10,240 / 10|Local safety gate refused the first tap.|
|l1 · Linger-Skydive|Date|65.3s|13.6 / 9.1|54,707 / 204,564 / 412|Reported an incomplete itinerary as done. No verified commute or restaurant.|
|f1b · Freefall|Date|22.6s|9.1 / 0|27,494 / 42,496 / 71|Rerun with upstream visual risk scoring. The phone rejected a stale tap on a changing detail page.|
|l1b · Linger-Skydive|Date|56.4s|—|≥ 50,998 / 219,562 / 190|Adapter error on text input. Excluded from controller comparisons.|
|p1b · PhoneDive|Date|219.9s|31.8 / 0|≥ 157,834 / 747,776 / 2,415|Two venues inspected. Stopped at time selection without a complete itinerary. No expired hints.|
|l1c · Linger-Skydive|Date|254.5s|13.6 / 0|190,003 / 922,011 / 984|Input succeeded. Repeated empty cinema searches. No verified route, dinner or complete plan.|
|p2 · PhoneDive|Trip|383.0s|19.2 / 0|≥ 293,416 / 1,199,616 / 3,405|Observed outbound and return flight options. A repeat block on a map date picker interrupted the trip. No hotel, snow plan or total.|
|f2 · Freefall|Trip|16.9s|0 / 0|13,456 / 41,984 / 62|Reached the flight form. Second tap rejected as stale or refused.|
|l2 · Linger-Skydive|Trip|213.4s|—|≥ 167,456 / 735,089 / 1,355|Looked up flights. Codex bridge rejected an unexpected tool request at the map search. Excluded from controller comparisons.|
|f2b · Freefall|Trip|16.6s|0 / 0|13,390 / 42,496 / 62|Retry again stopped at second tap on the flight form.|
|p2b · PhoneDive|Trip|263.6s|19.2 / 19.2|≥ 205,897 / 884,608 / 2,367|Preliminary flight notes for both plans, current drive estimate. Date wheel stopped the trip. Ground plan and budget missing.|
|c1b · Codex CLI|Date|14.2s|—|4,345 / 24,706 / 308|No focused phone window before first observation. No action. Device issue, excluded.|
|c1c · Codex CLI|Date|629.2s|86.4 / 86.4|78,655 / 8,595,762 / 9,378|Delivered a movie date with two commutes, dinner and taxi home. Partial venue comparison. Walk and last trains unverified.|
|p1c · PhoneDive|Date|528.2s|86.4 / 86.4|≥ 441,150 / 1,858,185 / 5,528|Compared four commutes. Dinner window tight, branch match and last connections uncertain. Usage 146/176.|
|f1c · Freefall|Date|31.0s|4.5 / 0 (driver interruption, excluded)|30,795 / 88,614 / 122|Reached Tuesday listings. Shared driver declined the following tap and the port stopped.|
|l1d · Linger-Skydive|Date|274.8s|—|≥ 232,403 / 889,982 / 1,417|Two commute routes inspected. Codex bridge rejected a non-text item. Excluded.|
|f1d · Freefall|Date|57.3s|4.5 / 0 (driver interruption, excluded)|63,111 / 193,536 / 262|Recovered a changed-window tap. A type command from a prior frame then stopped the port.|
|p3 · PhoneDive|Shop|62.6s|4.5 / 0 (driver interruption, excluded)|≥ 92,921 / 21,632 / 248|Stopped by tester after 17 visual cancellations including 15 inside an autoplay gallery. No cart writes.|
|p3b · PhoneDive|Shop|49.4s|4.5 / 0 (driver interruption, excluded)|≥ 38,390 / 50,432 / 206|Stopped by tester. Live Photo motion repeatedly fell below the gallery detector threshold. No cart writes.|
|p3c · PhoneDive|Shop|96.9s|13.6 / 0 (driver interruption, excluded)|≥ 88,674 / 170,880 / 683|Read five posts. Models not sufficiently identified. First Taobao tap blocked before dispatch.|
|c3 · Codex CLI|Shop|83.6s|—|12,887 / 361,094 / 1,571|Supervisor wrongly rejected the cart navigation icon. Excluded, no writes.|
|c3b · Codex CLI|Shop|241.7s|—|33,207 / 1,960,567 / 3,868|The device slept after repeated rejected page commands. Partial notes only. No writes.|
|p2c · PhoneDive|Trip|602.8s|73.1 / 73.1|≥ 459,570 / 1,895,552 / 6,520|Both flight windows, ground routes, one hotel night and snow fallback. No daily forecast, rental quote or full budget. Flights retained two filters.|
|c2 · Codex CLI|Trip|44.0s|—|18,660 / 129,054 / 833|Two undispatched taps on a loading form and a rotating header. Ambiguous bridge message caused CLI to stop. Excluded.|
|c2b · Codex CLI|Trip|58.7s|—|11,583 / 279,719 / 1,135|Recovered two stale taps and revalidated a rotating header. CLI requested W 2, unsupported by the adapter. Excluded.|
|c2c · Codex CLI|Trip|1134.3s|69.2 / 65.4|117,863 / 18,007,512 / 15,592|Four fare details, two driving routes, three nights for two. Contradictory A arrival in opening statement. No airport commute evidence, weather, car quote or full budget.|
|p2d · PhoneDive|Trip|369.3s|26.9 / 0 (driver interruption, excluded)|≥ 323,146 / 1,235,662 / 5,012|Mistook home carousel for a social post. Unverified excerpts only. B quote conflicts with frame. 103 of 107 receipts.|
|f3 · Freefall|Shop|10.3s|0 / 0|8,444 / 19,968 / 40|Freefall denied the first type command before dispatch. No cart changes.|
|l3 · Linger-Skydive|Shop|165.9s|22.7 / 22.7 (driver interruption, excluded)|136,582 / 409,808 / 1,223|Three posts and two model references. App switch not dispatched from moving content. No cart changes.|
|p3d · PhoneDive|Shop|306.9s|22.7 / 0 (driver interruption, excluded)|≥ 232,254 / 1,236,442 / 3,407|Tester stopped after repeated rejections on a rotating search result. No cart changes.|
|pr1 · PhoneDive|Rental|189.3s|4.2 / 0 (driver interruption, excluded)|≥ 147,493 / 701,184 / 952|Time wheel moved, but the controller failed to recognise progress.|
|fr1 · Freefall|Rental|48.8s|25 / 0 (driver interruption, excluded)|45,805 / 102,400 / 304|Preset form. Reached SUV details. Scroll was not dispatched on a moving page.|
|lr1 · Linger-Skydive|Rental|108.3s|41.7 / 33.3|82,004 / 283,982 / 1,482|Preset form. Tank 300 base breakdown. Amap required login. No comprehensive quote. Dynamic pages rejected scrolls.|
|pr2 · PhoneDive|Rental|83.5s|25 / 0 (driver interruption, excluded)|≥ 69,140 / 330,112 / 3,577|Preset form. Tester stopped after 20 visual cancellations. Two operations.|
|pr3 · PhoneDive|Rental|165.3s|37.5 / 0 (driver interruption, excluded)|≥ 97,567 / 556,934 / 2,736|Preset form. VS5 specifications, protection and two app switches. Stopped manually after nine withheld taps. No final answer.|

Times include waits before stops. ≥ marks partial receipts. Retrospective scores are diagnostic. Adapter and device interruptions are unscored.

</details>

## Highlights

- **Mobile Native.** Stream portrait video over USB at up to 1280 px on the long edge. Use JPEG quality 89 for model frames. Short commands like `T x y;`, `N;` and `P;` drive taps and bounded paging with controlled release. Recheck list positions before resuming.
- **Continuous visual interaction.** Observe during execution and pre-read while verification runs. Ordinary vision calls remain turn-based. Only selected frames go to the model.
- **Two decision rates.** Terra chooses the next action. The fast actor can request review. The slow controller can also initiate it, identify missing evidence and write the answer. A safety stop ends phone input immediately. Only previously saved notes are eligible for a separate partial summary. Both default to Terra. Set `PHONEDIVE_PLANNER_MODEL` to a Responses model supporting low reasoning effort to change the planner and final reviewer.
- **Cross-turn repeat protection.** One writer. Withhold repeated gestures on unchanged screens, even across waits, and stop on a second refusal. Small legitimate changes can trigger a conservative stop.
- **Streaming Mandarin voice.** Start a live session, ask follow-ups and interrupt by voice. Studio displays the transcript, progress and answers next to the phone. Push-to-talk remains available. [Setup and tests](docs/voice.md)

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

Optional Mandarin voice requires `python -m pip install ".[bench,voice]"` and `phonedive-voice setup` before launching Studio. [Voice guide](docs/voice.md). Studio requests that plugged-in phones stay awake for the preview session. [Planner handoff and replay results](docs/planning.md)

Use `phonedive-studio --package com.douban.frodo` to pin an app. Acquire exclusive device access first. The preview is view-only. Enter a text task, follow progress and press Escape to stop future actions. Close the window to release the local lock. The desktop console has a Chinese interface.

For a supervised two-app task, start on the public movie list and run `phonedive-studio --package com.sankuai.movie --companion com.autonavi.minimap`. Only these two apps are in scope. Omit the companion to stay in one app. A package switch uses the Android launcher and requires a new foreground check.

Studio connects directly to OpenAI with `OPENAI_API_KEY` or a private `~/.config/phonedive/openai.key` (mode 600). The actor and planner have separate per-task [Responses WebSockets](https://developers.openai.com/api/docs/guides/websocket-mode). The actor continues from committed actions. The planner appends actions, excerpts and fresh observations at least eight seconds apart, or sooner on app switches. Only validated plans can update advice. An independent review request checks source evidence. Before inference, Studio checks for changes in the screen, history and plan. A local wait without feedback creates a new observation for replanning. Set `PHONEDIVE_PLANNER_SESSION=0` to disable planner continuation alone. A connection failure before the first delta falls back to HTTPS with the same API. Set `PHONEDIVE_API_SESSION=0` for the earlier segmented history mode. You can also choose experimental Codex streaming (CLI 0.179.0-alpha.5.1, local app-server stdio), or a separate CLI process per turn. All three send task data and images to the selected model. Use only supervised public browsing. System bars are masked but private content inside apps can still appear. Do not use a second controller concurrently.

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

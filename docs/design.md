# Design notes and measurements

These notes describe the earlier CLI/Studio experiments below. The current native macOS application has a separate conversation and memory controller; see [native architecture and configuration](native.md) for streaming speech, background planning, segmented history and manual takeover.

## Current streaming agent

The [live trials](live-results.md) use the same Android driver and duplex scheduler as `phonedive-agent`. The benchmark also starts its own recorder, checks a reset manifest and runs the Codex baseline in a separate process. The sections below on `phonedive run`, the 10-second limit and the original single-action parser describe earlier experiments only.

1. A persistent scrcpy stream feeds a latest-frame buffer. H.264 capture is capped at 30 fps with the long edge at 1280 px. A private 15 fps recording is a separate consumer. Static pages may supply no new frames. The optional encoder refresh falls back to a fresh screenshot.
2. The actor receives the latest masked image and task context. Studio can also replay earlier images in its configured context window. The asynchronous planner uses up to three prior observations and the current image, labeled with app and frame identifiers. Its historical progress can survive a change of app. Action advice expires independently. See [the two-track design](dual-track.md). The host polls for drift while waiting for output, typically every 45 ms. A new screen can cancel a pending proposal. It cannot update the visual input of a running model call. The diagram in [the research log](skydive.md) distinguishes host concurrency from native model duplex.
3. Short text commands are parsed incrementally over SSE. A complete navigation prefix can run while the model is still writing evidence. N and P request bounded pages. B2 asks for two returns with a new parent check between them. V reserves up to four visible independent targets, including the first one. A later target requires explicit completion of the previous visit, matching window, new frame, unchanged list, local target checks for taps and a fresh safety check. All reservations expire with the original 22-second observation. An answer can take up to 75 seconds. X stops the run.
4. In synthesis mode a separate read-only call receives up to 16 observed images and notes. Missing evidence can trigger at most two further collection rounds. Output parsing errors can retry synthesis once without replaying device actions. The reviewer cannot issue touches. Field scoring is a separate pass over recorded evidence. The published runs were reviewed by the supervising agent, without an independent human panel.
5. The remaining race between checking and dispatching a touch cannot be eliminated by ADB. An OCR guard can miss an icon or misread text. Use an unlocked supervised test phone on non-sensitive screens. Neither logs nor videos should be published without review.

## Earlier experiments and design sources

* [Skydive](https://openai.com/index/meet-skydive/) motivated continuous observation while actions run. PhoneDive decodes video on the host and sends selected stills to the cloud. It does not reproduce the native streaming inference engine.
* [Freefall FrameGate](https://github.com/walidboulanouar/freefall/blob/6557f210e3569c6496ae322391da630d515460d6/app/Sources/FreefallClient/FrameGate.swift) highlights small changes missed by sparse grids. We use a portrait luminance grid, compare against an accepted anchor and measure a changed box. The planner still receives the full masked frame for context. Tiny changes alone cannot establish progress.
* [Freefall StreamGuard](https://github.com/walidboulanouar/freefall/blob/6557f210e3569c6496ae322391da630d515460d6/src/freefall/brain/stream_guard.py) covers replay hazards. Our one-action parser drops identical numbered SSE events and aborts on conflicts or gaps. It never resumes a partial plan or executes a second action on the same response. Unnumbered streams cannot provide the same replay guarantees.
* [Opensky timing experiments](https://github.com/saadkamal/opensky/blob/e94a0f1e2f2aa6c7d9f093c74700654db13e12df/docs/latency.md) distinguish local shortcuts, connection time and action readiness. Our local path narrows visual inference to a binary question. It has no permission to tap. Preview is the default.
* [Opendyv protocol notes](https://github.com/OttoOps/opendyv/blob/bac884c64ee23ce208a03a011053bdeb8433de5d/docs/protocol.md) describe stale command rejection. We bind proposals to the source image and window instance and re-observe before dispatch. No private service protocol is used.

## Timing contract

A single run begins after argument parsing and trace creation. It ends after resource cleanup. Python process start, initial dependency installation, manually opening the app and human verification are excluded. Setup spans can overlap. Proposal timing covers API streaming from HTTP call to first delta and complete command. Local classification only measures full generation, so both fields are equal. First change is observed after the blocking ADB call returns. This is an upper bound on when a change first became visible. The settle timer requires a quiet interval and a material visual effect. A model answer is not a success certificate.

On 2026-12-18, Apple M6, 16 GB, Xiaomi Android 15 over USB, scrcpy 5.0.1, 486 × 1080, MLX Qwen3-VL 2B 4-bit with local weights. Starting at the top of the open-source license list, find Android IMS and stop when visible. Each completed search below issued one scroll, and the target was visually checked.

| Trial | Setup notes | First / second local inference | Total |
|---|---|---:|---:|
| Initial sequential implementation | PyAV 19.1.0 | 393 / 342 ms | 7.831 s |
| First parallel run after changing PyAV to 16.1.0 | Stream setup 12.317 s, model setup 12.330 s | 328 / 317 ms | 15.500 s |
| Subsequent parallel run | Stream setup 813 ms, model setup 812 ms | 344 / 328 ms | 4.296 s |

One additional attempt stopped before inference with a sleeping phone. A separate already-visible test took 2.299 s without scrolling. These are single observations with different cache and library conditions. No general speedup, accuracy rate or parity with Skydive is established. Repeat from the same scroll position, retain failures and compare medians and tails across many trials. The earlier cloud prototype used a different task including a tap and file extraction. The packaged cloud path has a mocked SSE test and needs fresh end-to-end validation.

## Boundaries

The screen can change after the last check. Android input and focus inspection are not atomic. The age limit is 10 seconds from host observation, not a phone capture timestamp. Quiet video can trigger an on-demand PNG. Thresholds can miss small label changes, and animation can prevent stabilization. No final payment or content-sending surface should be enabled by relaxing package checks. ADB controls the foreground display. Other desktop tools and physical input do not participate in the local lock.

The model emits T x y; D; U; F answer; or X reason; using image pixels and a semicolon terminator. The transport uses provider JSON and server-sent events. Only complete validated actions may reach the executor. Traces contain timing, gesture type and grid metadata. Keep them private until reviewed. A cloud task leaves the machine. MLX inference runs on the host, and weight retrieval can use the network.

# How quickly can the phone change course?

For the follow-up Home-screen runs with partial speech, see [Voice Delta](VOICE_DELTA.md).

One Xiaomi over USB. Each pair used consecutive runs with the same start screen and the same two synthetic Mandarin clips, fed in real time as 16 kHz PCM through the local streaming recognizer and LiveSession. No speaker or microphone round trip. The app list was warm, its banners and network timing varied. The user interrupted the first task. Only the revised request was graded. No purchase, seat selection or public upload of phone data.

These are single exploratory trials of **two complete configurations**. DeepSeek Flash used a stateless compact vision actor and the same provider for strategy, audit and synthesis. Terra used incremental Responses sessions with an actor that can also write notes. Both used the stage 3 read-only executor. A local wrapper injected microphone blocks, recorded traces and limited app access. The Maoyan trial allowed opening public showtimes and blocked seat selection. The chart trial allowed paging only. Timings include real device and network waits. They cannot isolate model weights or establish a general success rate.

## Ask for nearby cinemas while the hot list is being read

At 0.8 s ask to open Maoyan and report the first five hot films and ratings. At 10 s interrupt with a request to open the Avengers 5 ticket listing and read three nearby cinemas and distances without selecting seats. The local recognizer triggered the app launch before the first utterance ended. Both agents read three correct cinema names and distances. Both marked a clipped branch suffix as incomplete. The list was sorted by recommendation. We did not verify the three closest cinemas in the entire city.

| From recording start unless indicated | DeepSeek Flash | Terra |
|---|---:|---:|
| Launch dispatch | 5.40 s | 5.68 s |
| Second clip start to dispatch hold | 131 ms | 139 ms |
| Second ASR final | 17.56 s | 17.55 s |
| Second ASR final to first tap | 1.67 s | 4.99 s |
| First video frame with all three rows | 21.87 s | 23.33 s |
| Second ASR final to all three rows | 4.30 s | 5.78 s |
| Non-wait actions in second turn | 5 | 3 |
| Median gap between those actions | 1.90 s (4 gaps) | 4.16 s (2 gaps) |
| Second ASR final to delivered reply | 17.08 s | 25.71 s |
| Delivered reply | 34.64 s | 43.26 s |
| Usage receipts / requests | 15/17 | 9/12 |
| Reported input + output tokens | 25,782 + 2,518 | 35,835 + 595 |

Manual frame checks at 15 fps put all three rows on screen approximately 1.47 s earlier with DeepSeek. The delivered answer came 8.62 s earlier. DeepSeek spent 12.78 s after the rows appeared and Terra spent 19.92 s. Both explored extra screens. DeepSeek opened a filter and Terra inspected a clipped name. Both ran a coverage check and final synthesis. Terra's console also took about a second to close its connections. The gap between taps overstates the gain a viewer sees. Missing usage receipts include interrupted work, so reported counts are lower bounds and cannot support a billing comparison.

**Development failures.** An earlier cold start met a location prompt. Two Terra attempts stopped on an unreadable transition and one DeepSeek run outlasted the first fixed retry. The revised observer waits for changed content on blank frames with two bounded re-audits. A vague follow-up led Terra to the general cinema list and a malformed review. An alternate first instruction scrolled the item off screen and the read-only harness rejected text entry. The displayed pair used the same explicit second request, a prepared hot-list tab and identical interruption timing. It does not represent all attempts.

## Change a ten-film request to five while scrolling

From the top of a Douban ranking, ask for ten titles and ratings. At 11.2 s say “改成只看前五名，告诉我评分最高的是哪几部，并列的都要说。” The answer requires both titles tied at 8.5. Time is measured from recording start to the second result.

| Configuration | Before visual carry | After visual carry | Historical pages in review | Extra gestures after revision |
|---|---:|---:|---:|---:|
| DeepSeek Flash | 46.55 s, incomplete | 30.10 s, both correct | 2 | 12 → 0 |
| Terra | 35.24 s, both correct | 35.81 s, both correct | 1 | 3 → 2 |

The first DeepSeek run lost the first two rows on interruption. The fast actor did not write notes. On the rerun the reviewer received two previously committed pages plus the current one. It requested more evidence twice before accepting those three frames. Terra recovered by scrolling back even in the first run. Its total time did not improve. The change bundles a short revision reminder with the retained pictures, so an isolated causal effect for either component is unknown.

Carry is restricted to an interrupted follow-up in a single-app, paging-only visual session. The review window must match. At most six previous pages go to review, with the new observation last. Old coordinates and proposals do not transfer. Speech detection can temporarily veto input before ASR resolves the new intent. A veto does not cancel an already injected gesture or all model traffic.

## Uninterrupted ten-row extraction

Same list and identical task text across the four successful trials. Start at the first row and report ten full titles, ten scores, ten favorable percentages and all ties for the highest score. End is the runner's stop event. The films and ties agreed across all four retained runs.

| Actor / reviewer | Total | Page gestures | Median dispatch gap | Receipts / requests |
|---|---:|---:|---:|---:|
| DeepSeek Flash / DeepSeek Flash | 14.94 s | 7 | 1.16 s | 14/15 |
| DeepSeek Flash / Terra | 22.57 s | 8 | 1.33 s | 15/15 |
| Qwen3.8 Flash / Terra | 22.87 s | 7 | 1.73 s | 15/15 |
| Terra / Terra | 28.30 s | 7 | 2.52 s | 16/16 |

Earlier attempts included an off-list DeepSeek navigation stopped at 20.34 s, a nine-row partial at 30.37 s, a protected-action halt for Qwen at 8.32 s and a DeepSeek syntax failure at 4.02 s. Paging scope, terminal-row instructions and protocol wording were refined during development. Repeated success on unseen tasks remains untested.

## Audit

[Numeric records](providers.json) come from [the extractor](provider_report.py). Run `python bench/live/parallel/provider_report.py RUN_DIR ...` on private trace directories. For voice, dispatch timestamps and gaps cover only the final turn. Other clips include the whole task. Screen visibility was independently checked on the recordings. Files with audio, recognizer text, location and phone screens remain private.

The catalog CLI supports `--parallel --pages-only --actor deepseek-flash --deepseek-planner` for a public list. The current console still checks for an OpenAI configuration on startup. The all-DeepSeek traces logged zero OpenAI requests. Do not enable escalation when measuring a single provider. Voice comparison used a separate test runner, not a model selector in the default UI.

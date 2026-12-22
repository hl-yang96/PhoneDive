# Can a phone respond before the sentence ends?

Two consecutive trials on the same USB Xiaomi, 22 December 2026. Both started at Android Home, with Maoyan warmed to its public film list and foreground location permission enabled. The local recognizer received identical synthetic PCM at real-time speed. The benchmark runner allowed only Maoyan after a component-only launch. No seat selection or purchase. The initial task was intentionally interrupted, so the success criterion is the second task only.

* At 0.8 s the speaker asks for the first five hot movies and their ratings.
* At 8.2 s the speaker interrupts with “帮我点开复仇者联盟五的购票页，看看附近三家影院的名字和距离，不要选座。”

| Recording clock, seconds | DeepSeek Flash | Terra |
|---|---:|---:|
| Launch intent | 5.39 | 5.65 |
| Partial actor requests before ASR final | 4 | 2 |
| Tap sent to Android | 12.64 | 14.38 |
| Three rows and distances legible | 13.33 | 15.13 |
| ASR final | 15.76 | 15.77 |
| Independent review starts | 17.23 | 17.49 |
| Final answer delivered | 18.18 | 21.81 |
| From ASR final to answer | 2.42 | 6.04 |
| From visible rows to answer | 4.85 | 6.67 |
| Actor cached / input tokens, second task | 5,888 / 9,497 (62.0%) | 3,177 / 8,295 (38.3%) |

The recording timestamps are relative to capture start. Visibility was checked on 15 fps recordings using the first legible sampled frame with all three rows and distances. Both answers matched all three visible names and distances. Both flagged a clipped branch suffix. Cache fractions sum provider-reported hits and input tokens for the second actor only, including cold starts and partial requests. They exclude planning, verification and writing. A hit fraction alone cannot establish cost or speed.

## What changed

In Studio with the local voice pack installed and a public app open, use an API session and enable the early-open checkbox in continuous conversation. The feature is off by default.

```sh
PHONEDIVE_ENGINE=parallel PHONEDIVE_STAGE=3 PHONEDIVE_PIPELINE=1 \
PHONEDIVE_VOICE_DELTA=1 PHONEDIVE_LIVE_READOUT=1 \
PHONEDIVE_PARALLEL_REVIEW=1 phonedive-studio
```

Studio uses its normal OpenAI actor. The dual-provider Home recordings used a separate harness injecting PCM and selecting the provider. The new path covers Mandarin “帮我点开…” requests with a uniquely visible title. A single writer coalesces ASR extensions, serializes up to six model requests with at least 900 ms between starts, and permits one early read-only tap. The model can wait, select a title, select a named list entrance or halt. Local OCR binds the selection to a unique target. Only a few named page links are eligible. The ticket-list entrance requires an explicit page request and local screening-list context. No recorded coordinates or per-task trajectory. Generic speech still uses the final transcript.

Each new user message contains the cumulative text and the suffix since the previous accepted proposal. Exact same-screen repeats omit the new image. DeepSeek replays an immutable message prefix over HTTP. Terra continues completed responses on one socket using previous_response_id. An interrupted transport can require a fresh request. Earlier model proposals carry no execution authority. Corrections, interruptions, focus changes and stale targets invalidate pending actions. A tap already sent cannot be undone by later speech.

For short spoken lookups the evaluator and writer use the same frozen evidence concurrently. The evaluator can veto the entire answer. This mode avoids requesting a new date or additional fields absent from the question and requires the writer to mark clipped names. Complex comparison and planning tasks keep the general reviewer.

## Controls and limitations

The earlier [movie trial](PROVIDERS.md) interrupted at 10 s from a different starting app. DeepSeek took 12.78 s from legible rows to delivery. That is historical context only. A Home control using revision 8bb1596 and the same 8.2 s interruption tapped at 16.94 s and showed all three rows at 17.73 s. It stopped at 29.89 s on an invalid review format without an answer. The 4.40 s difference concerns screen visibility only. No paired completion speedup is available for that control.

Development runs included a title scrolled out of view before interruption, a stale tap veto, off-target coordinates, and an unrecognized single-letter response at provider EOS. Moving interruption earlier preserves the visible target for this test. Off-screen recovery and long conversations need separate evaluation. These are individual runs, not success rates. Private recordings, locations, prompts and raw traces stay out of Git.

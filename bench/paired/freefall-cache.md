# Why the Freefall Android port recorded zero cached reads

The recorded zeros belong to a specific port, prompt and model. Freefall does not shuffle the whole prompt. A matching string can end in the middle of a message, with no eligible cache lookup there.

In [the historical pairs](metrics.csv), fd5 has 46/46 actor receipts and 29/29 safety receipts. Its one verifier request lacks a receipt. Reads were 0 of 231,625 input tokens in the observed subset, with 231,400 writes. The exact whole-task fraction is unknown. The rental run fr2 has 62/62 receipts (39 actor, 20 safety, three verifier), with 0 of 237,819 read and 237,633 written. [Our meter](../../src/phonedive/tracks.py#L21-L32) reads the two fields separately on completed responses. A missing field stays missing.

## What the code sends

We checked the installed 0.3.0 Python files against walidboulanouar/freefall at 67d3757. This concerns its OpenAI Responses path only.

- [Brain](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/brain/loop.py#L1756-L1800) makes a new system and user message each turn. [Context](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/brain/prompt.py#L326-L379) starts with the task, then optional transcript, task list, notes, screen dimensions, capture time, feedback and turn number. Notes and status can change before the timestamp.
- [OpenAI provider](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/providers/openai_responses.py#L18-L56) puts images **inside the final user message**, after the text. No explicit breakpoints or prior response reference. Its own [timing object](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/providers/openai_responses.py#L89-L94) keeps total input and output. Our adapter reads the API events directly.
- [Our port](../live/phone-compare/ffwrap.py#L227-L259) disables drawing, uses pixel coordinates and has no desktop app client. [Our clock](../live/phone-compare/mobile_input.py#L22-L40) appends mobile rules and a countdown **after** the current image. The [safety classifier](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/decide/structured.py#L106-L130) has a separate short system message and a dynamic user payload.
- [Server](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/server/session.py#L1013-L1031) and [Mac client](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/app/Sources/FreefallClient/ClientSession.swift#L262-L271) can enable both drawing and visible annotations. [Prompt selection](https://github.com/walidboulanouar/freefall/blob/67d375713405aab12cea4bc5eadab121d822af71/src/freefall/brain/prompt.py#L284-L300) changes the prefix under those flags.

For GPT-6.1 Terra, the [API guide](https://developers.openai.com/api/docs/guides/prompt-caching) specifies a minimum of 1,024 eligible tokens and lookup at selected boundaries, including eligible message endings. Counts from the [input count endpoint](https://developers.openai.com/api/reference/resources/responses/subresources/input_tokens/methods/count/) include message framing. The port's system-only request counted 790, the safety system 93 and the Mac-style system with app, draw and draw.visible enabled 1,211. The first two are too short by themselves. A longer exact prefix inside a changing user message does not automatically get a breakpoint. store=false did not prevent reads.

## Controlled replay · 22 December 2026

[56 completed receipts](cache-replay.csv) on the Responses API. These are short input tests, not new scorecards. We used the paired rental brief, public [replay frames](../../docs/media/replay.json) and a mock wait action to collect requests in memory from the real Brain and Android adapter. The screens show movies, not rental inventory. No model command reached a device. We added a read-only test instruction and a per-experiment label to the task, and limited output. Each row below lists four calls in sequence. Earlier truncated-output diagnostics and warm-ups are excluded. Cache state was shared, so the first call need not be cold.

| Series | Change | Cached tokens, calls 1–4 |
|---|---|---|
| clock | One frozen screen, only capture seconds 1, 2, 3, 3. No appended clock or mobile rule messages. | 0 / 0 / 0 / 2597 |
| taskplain → taskmark | Same two text blocks. Add an explicit breakpoint after the stable task only. | all zero → 0 / 1453 / 1453 / 1453 |
| blocks → marked | Same two blocks. Mark after the longer common prefix through display dimensions. | all zero → 0 / 2115 / 2115 / 2115 |
| plain | Reuse blocks inputs as single text blocks after warming. | 2835 / 2839 / 2845 / 2851 |
| nodraw → macapp | Upstream provider request construction, same replay context, change from port system to Mac-style system with visible drawing. | all zero → 0 / 1208 / 1208 / 1208 |
| port → pure | Remove both appended Android messages. | all zero in both |
| explicit → split | Explicit-only marked prefix, then a separate stable user message with a warm prefix. | 0 / 2132 / 2132 / 2132 → 2132 each |
| draw → visible | Desktop-style prompt variants with and without visible annotation note, no Android tail. | 1155 each → 0 / 1208 / 1208 / 1208 |

The clock control had 2,600 input tokens and seven output tokens in every call. The text through the displayed dimensions plus system counted about 2,115 tokens before the timestamp. The fourth request repeated the third exactly and read 2,597 tokens. For taskmark the four-turn share was 4,359 / 11,366 = 38.35%. For macapp it was 3,624 / 12,142 = 29.85%. These are **actor-only replays**, not the cache share of a desktop product. Transport was the same HTTP client. The last four no-tail prompt variants do not use the full desktop session. Outputs differed in some groups. No speedup, historical price correction or quality conclusion follows.

To test an improved adapter, preserve roles, mark the invariant task before the mutable turn state and keep screenshots after that boundary. Check safety calls separately. Compare fresh, equally budgeted end-to-end runs before revising any ranking.

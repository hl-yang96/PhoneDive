# What does a silent model turn cost?

The 1.4 s figure is the time for a **decision**, including the round trip, after preparing a JPEG. It does not measure just the extra vision work. The model is given the choice to act or end with empty text. Observations sampled 200 ms apart from real Android recordings were replayed serially. This experiment does not demonstrate five independent decisions per second.

## What was cached?

The first replay (two scenes) produced 11 empty turns, median 1.418 s. Seven had a positive cached-token count, median 1.370 s, weighted read share 79.3%. Six of those added 886 uncached input tokens, one added 891. Across three prompt variants, 16 silent turns with positive cache reads and a normal new-frame input (886–891 uncached tokens) had median **1.401 s**, aggregate read share **80.2%**. Two near-exact replays with only three uncached tokens and eleven zero-read turns are excluded from that 16. No text delta was emitted. Even on empty turns the API reported 4 output tokens.

The first prompt missed a ready film rating. Requiring task-relevant content to settle, while ignoring unrelated placeholders, produced the expected back and tap on two short clips, with seven other frames silent. These clips were used while tuning. They are not an independent accuracy test. A separate unconditionally requested prefill cannot make this decision.

## Three controlled probes

[Numeric receipts](receipts.json) include the silent subsets and all three probes, including priming requests. All probes used the direct OpenAI Responses WebSocket, gpt-6.1-terra, no reasoning effort, no action execution. Each probe kept one connection open. Timers start immediately before serializing and sending the prepared request and stop at response.completed. Local capture, JPEG processing and connection setup are excluded. The cache fraction is total cached_tokens / total input_tokens. Uncached tokens include the new turn's text and framing. Data are from repeated loading screens. All measured responses were empty.

| Single continuation, six balanced blocks | Uncached input per request | Read share | Median created | Median complete |
|---|---:|---:|---:|---:|
| Text only | 17 | 99.7% | 441 ms | 1.024 s |
| Text + 216×480 | 144 | 97.5% | 451 ms | 1.163 s |
| Text + 576×1280 | 882 | 85.8% | 499 ms | 1.248 s |

The 224 ms difference between the last and first medians includes upload, queueing, task differences and random variation. It is not a measurement of image encoder latency.

| Six matched pairs per experiment | Input sent | Read share | Median created | Median complete |
|---|---|---:|---:|---:|
| A cold prefix | Six frames | 0% | 1.575 s | 2.763 s |
| A primed prefix | Six frames | 83.5% | 1.439 s | 2.295 s |
| B primed prefix | Six frames | 83.5% | 1.096 s | 1.966 s |
| B continuation | Last frame only | 83.4% | 0.413 s | 1.372 s |

A alternated order, changing an initial sequence label to miss the primed prefix. Six images were transmitted in both cases. Cache reads won 4/6 pairs, median paired saving 421 ms. B compared two ways of supplying the same visual history. The continuation used previous_response_id immediately after priming the first five frames. Its input includes an extra empty assistant turn, hence 882 vs 876 uncached tokens. It won 6/6 pairs, median paired saving 530 ms. Most separation was visible by response.created. That event includes server and network work. WebSocket ping medians were 123 and 138 ms in A and B. Costs and latency can diverge even when cache reads match. Do not add these savings across experiments. Sample sizes and order effects preclude a universal speed claim.

## Reproduce with public, non-sensitive frames

Install the project, configure an API key, then supply 576×1280 JPEG frames ending on a film detail skeleton with no visible rating. Paired and delta modes send original JPEG bytes, including any metadata. Use non-sensitive captures without EXIF. Each command below sends paid requests. Redirection captures numeric telemetry only.

```sh
python bench/live/parallel/probe.py contrast --apply 3.jpg 4.jpg 5.jpg 6.jpg
python bench/live/parallel/probe.py paired --apply 1.jpg 2.jpg 3.jpg 4.jpg 5.jpg 6.jpg
python bench/live/parallel/probe.py delta --apply 1.jpg 2.jpg 3.jpg 4.jpg 5.jpg 6.jpg
```

Check quiet, cached and inp on each row before interpreting the timings. Any nonempty response or unexpected cache behavior changes the comparison. Contrast uses three priming turns then all six orders of three conditions. Paired uses a prime and two requests per block. Delta uses an extra prime when necessary so the continuation always follows the latest response. Exclude prime and reprime from speed comparisons but include them in total experiment cost.

Run `python bench/live/parallel/summarize.py` to verify the bundled probe medians or add `delta FILE.jsonl` to analyze a fresh capture. The checker rejects incomplete pairs, unexpected cache states and nonempty responses.

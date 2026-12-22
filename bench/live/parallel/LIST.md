# Ten movies on a real Android list

On one Xiaomi over USB, **mean end-to-end time fell from 16.44 to 11.07 seconds**. Both final runs and both controls returned ten correct rows and both tied leaders. These are two runs per configuration, on the same public Douban chart on 22 December 2026. A different chart or model could change the result.

The task started on the first row. Read the first ten names in order, their ratings and favorable percentages, then name all highest-rated entries. No taps, details, login or account actions. Both tracks used DeepSeek Flash. The control already had stage 3 parallel observation and independent review. The comparison measures incremental changes to that system. No model saw an answer key or a prerecorded trajectory.

| Run in execution order | End s | Median dispatch gap s | Preview used / sent | No-motion drags | Final review to end s | Correct rows | Usage receipts / requests | Reported USD estimate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| control36 | 15.34 | 1.376 | 2/4 | 0 | 4.52 | 10 | 13/14 | 0.00796 |
| pipe36, first transport | 17.44 | 1.253 | 5/7 | 1 | 3.75 | 10 | 14/15 | 0.00834 |
| pace36, shorter drag | 15.67 | 1.338 | 3/5 | 0 | 4.58 | 10 | 13/14 | 0.00738 |
| brake36, later sample and builtin echo | 15.48 | 1.153 | 6/7 | 1 | 4.72 | 10 | 13/14 | 0.00850 |
| write36, first low-effort writer | 11.17 | 1.201 | 4/7 | 0 | 1.25 | No delivery | 13/15 | 0.00581 |
| full36, format retry available | 11.07 | 1.177 | 5/7 | 0 | 1.65 | 10 | 13/14 | 0.00611 |
| full36b, same configuration | 13.60 | 1.356 | 5/7 | 0 | 1.59 | 9 | 13/14 | 0.00690 |
| control36b | 17.54 | 1.514 | 0/4 | 0 | 3.95 | 10 | 17/19 | 0.00775 |
| labels36, final | 10.81 | 1.114 | 7/7 | 0 | 1.47 | 10 | 11/12 | 0.00629 |
| labels36b, final | 11.32 | 1.237 | 5/7 | 0 | 1.34 | 10 | 13/14 | 0.00709 |

Setup is excluded. Time runs from catalog start to the end event including delivery. The invalid first audit in write36 cancelled the draft. Only a malformed verdict may prompt one more formatting attempt on the frozen evidence. A valid veto remains binding. In full36b the delivered answer confused 土 and 士 in the eighth film title. The final configuration supplied untrusted, visible short Chinese OCR labels keyed to image number to the writer alongside the original frames. The independent reviewer still sees the images. No OCR labels from masked or extract-only pages are sent. Two correct runs cannot establish that similar mistakes are eliminated.

## Where the time went

- Mean first review to end fell from 5.28 to 1.40 seconds. The second control asked for more evidence before final review. Counting only each last review gives 4.24 to 1.40 seconds. The shorter writing phase accounts for much of the improvement.
- Each main run made seven forward gestures. Across twelve gaps per arm the median fell from 1.447 to 1.177 seconds. The actor's median first text delay went from 425 to 457 ms. Model speed alone does not explain the result.
- Reuse rose from 2/8 to 12/14 preview requests. Three of the twelve reused requests started before feedback, two before the applied marker and zero before finger release. The other nine overlapped preparation for the next observation. The median selected-frame to local request start across all sent previews rose from 213 to 228 ms. Both include foreground checks and OCR. The request timestamp precedes HTTP serialization. Server receipt is unobserved.
- A concrete sequence in labels36, in seconds from task start, was dispatch 6.0294, select 6.2392, release 6.2609, request 6.4656, applied 6.4990, feedback 6.5440, reuse 6.7314, next dispatch 7.1027. Selecting during a drag does not establish inference before release.
- The controls and final runs are interleaved with development runs, not a blinded randomized trial. The final configuration followed both controls. The 0.9 s median gap and 150 ms selection-to-request targets remain open. Cross-app tasks were not rerun in this list experiment.

## Reproduce

Use the read-only catalog runner on a public list. Obtain the device lease, prepare the first row, and set the provider credentials as described in [the provider notes](PROVIDERS.md). Set these three opt-in flags together for the final configuration. Unset all three for control.

```sh
PHONEDIVE_AUDIT_PIPE=1 PHONEDIVE_PACED_DRAG=1 PHONEDIVE_LIST_WRITER=1 \
phonedive-catalog --parallel --pages-only --actor deepseek-flash --deepseek-planner \
  --serial "$SERIAL" --package com.douban.frodo --apply --task "$TASK" --out "$OUT"
python bench/live/parallel/list_report.py "$OUT"
```

The leased POSIX transport sends a new fixed foreground query on every check. It never stores a prior response for reuse. Paced dragging requires brisk, scroll-only mode and a bounded drag. It preserves the endpoint and four stationary holds. The list writer is opt-in for short single-app extraction, with independent approval. Leave it off for complex planning.

[Numeric report](list_results.json) includes all ten runs. Usage is incomplete in every run. Estimates use the [DeepSeek Flash peak rates](https://api-docs.deepseek.com/quick_start/pricing/) of USD 0.30 per million uncached input tokens, 0.006 cached and 1.20 output, only on returned receipts. Missing or cancelled requests can still incur charges. No invoice or total saving is inferred. Private device videos and unredacted traces remain outside the repository.

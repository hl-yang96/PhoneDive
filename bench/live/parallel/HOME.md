# Voice lookups from Android Home

22 December 2026, one USB Xiaomi, DeepSeek Flash on both tracks. This is an exploratory set of eight attempts on seven requests with five apps. A local synthetic voice was fed to the live recognizer in real time. The phone started at Home. Apps resumed their previous state. The runner restricted interactions to the requested app after launch and guarded transactional controls. These trials used label anchors, parallel review and short live readout at 597fd8d.

| Request | Speech to reply or stop (s) | In-app gap p50 (s) | First review to reply (s) | Complete fields |
|---|---:|---:|---:|---:|
| Ctrip, default rail stations and date | 11.74 | — | 0.54 | 3/3 |
| Bilibili, top three titles and plays | 12.55 | 2.28 | 0.79 | 6/6 |
| Douban, new books and authors | 40.84 stopped | 1.81 | — | 0/6 |
| Dianping, three hotpot places and prices, restored category | 11.86 | — | 0.75 | 5/6 |
| Maoyan, upcoming titles and dates | 52.90 stopped | 1.39 | — | 0/6 |
| Dianping, identical hotpot request from app home | 14.87 | 1.84 | 2.15 | 4/6 |
| Maoyan, three cinema names and distances | 15.50 | 1.83 | 7.09 | 5/6 |
| Douban, new book titles only | 21.47 stopped | 1.36 | — | 0/3 |

Five replies, two complete. All 27 returned fields agreed with the visible text, but four names were explicitly truncated. Counting missing and truncated fields as incomplete gives 23/42. Six earlier debugging attempts produced no reply. Prompts, launch state and popups varied across trials, so no speedup can be inferred.

* The median time to first visible change was 4.89 s. At 15 fps, resize to 36 by 80, drop six rows at each end and compare with the first frame. The first mean absolute RGB difference above 9 on an 8-bit scale defines visible change here. The median delay from the first complete app name in the transcript to launch dispatch was 2.96 s.
* Median speech onset to reply was 12.55 s for the five replies. Median final transcript to reply was 6.08 s. Median first review to reply was 0.79 s, including any subsequent actions. The cinema lookup spent 7.09 s in that span, including a detail-page round trip. Its final review took only 0.87 s.
* Pooled within-run dispatch gaps exclude waits. With launch included the median was 1.87 s across 41 gaps, or 2.55 s across the ten gaps on runs with replies. Dropping launch gives 1.81 s across 33 gaps and 1.84 s across five gaps respectively. Single in-app actions have no in-app interval.
* Rapid backtracking can lower the median. The two book requests lost track of the first items while paging. The movie request reopened the same details. Track evidence across scrolls and detect repeated visits before optimizing the time between taps.

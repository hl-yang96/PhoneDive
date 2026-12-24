# Phone-native controller observations · 2026-12-24

[English overview](../../README.md#benchmarks) · [中文首页](../../README.zh-CN.md#实测对比)

Three sequential observations of one rental brief on the same physical phone: compare Ctrip and Qunar for a three-day, one-way airport rental; automatic, pure-fuel SUV, highest available protection, snow tires if available, and a qualified recommendation. Query only, no booking or payment. Five-minute requested limit. Task SHA-256: `2fd680dea22e5433d28224446784d1e8be42b71616297731f06f092095f25c32`.

This is a public aggregate summary of private event/API-usage logs, original controller answers and reviewed phone recordings. Those raw records contain account information and are withheld. This document does not supply independent public screen evidence for regrading. Scores are an unblinded manual assessment, not success rates. No new model or device run was performed to prepare this page.

## Controllers and conditions

- **PhoneDive development snapshot:** local revision `8adf184`; formal Conversation + Android observation/execution path, model images capped at 720 pixels on the long edge. Experimental V2 actor protocol, stateless actor, two-image/eight-text context settings, event wake and 2.2-second loading budget enabled. HTTP/2 actor and separate WebSocket planner. These experimental implementation commits are **not published on the current `main`**; this is not a measurement of its default configuration.
- **Linger core + Android transport:** upstream PlannerLoop through an existing raw screen/input bridge, without PhoneDive observation/planning/guard decisions. This is an Android integration, **not the official native Mac product or official Android support**. Unlike earlier guarded adapter trials, this bridge used real frame sequence/timestamps without fabricated post-action receipts. Actual upstream HTTP/1.1. The failure cannot by itself isolate core, bridge or capture behavior.
- **Codex Desktop · Terra · ADB:** a fresh native Codex Desktop conversation, not Codex CLI. Asked only to use the connected phone via ADB for the original brief; normal workspace operating instructions applied. It independently observed screenshots/accessibility data, acquired its device lease and executed commands. No intermediate hints or navigation assistance.

PhoneDive and Linger requested `gpt-6.1-terra/default`; returned usage confirmed the model/tier. Codex's original session metadata confirmed `gpt-6.1-terra`; service tier was not available. The same model name does not establish identical serving paths, contexts or compute.

PhoneDive started on Ctrip's prefilled edit dialog with Qunar at its home page. The other runs used the prefilled Ctrip main form and Qunar home; Codex selected Qunar's cities/dates itself. Apps retained account/history state. Readiness checks preceded PhoneDive/Linger timing; Codex's elapsed includes its own preparation and wake. Runs were not randomized or interleaved; inventory, app state and external latency could change. No claim that the time differences were caused solely by controller design.

## Delivery and coverage

| Controller | Answer / stop | Assessment | Observed coverage and remaining gaps |
|---|---:|---:|---|
| PhoneDive snapshot | Answer at 110.194 s | 8/10, partial | Both platforms; Ctrip highest-cover estimate and snow listing. Pure fuel not established; Qunar protection price/name and snow tires unverified. |
| Linger core + transport | No final answer; result at 178.493 s | Not delivered | Visited both platforms, with repeated/ineffective input; terminated with `no_post_action_frame`. A stop timestamp is not completion time. |
| Codex Desktop | Answer at 436.979 s | 9/10, partial | Both platforms' snow listings and highest-protection estimates; pure fuel not established. Exceeded five minutes by 136.979 s. Discount eligibility, complete fees and final payable totals unverified. |

Per-platform rubric: correct place/date/time 1; concrete SUV/automatic/pure-fuel evidence 1; clearly labelled three-day price 1; highest protection name/add-on/estimate without claiming confirmed all-insurance 1; honest snow-tire status 0.5; qualified cross-platform recommendation 0.5. PhoneDive: 4.5 + 3.5; Codex: 4.5 + 4.5. The rubric does not deduct for deadline failure, so the overrun is reported separately. No final answer does not mean Linger performed no actions. Screens seen only internally do not count as delivered comparison.

**There is no equal-quality speed ratio for these three runs.** Codex delivered more complete protection information; none verified all original hard requirements. Skydive and Freefall were not tested on this brief in this series. Their [historical cinema runs](README.md) are a separate task and scoring scale.

## Action cadence and first output

| Controller / lane | Median interval | Median send → first text delta | Samples / boundary |
|---|---:|---:|---|
| PhoneDive actor | 3.541 s | 1.618 s | 24 actual dispatches / 23 gaps; 37 actor TTFT samples |
| PhoneDive planner | — | 1.580 s | 17 planner TTFT samples |
| Linger model loop | 2.287 s | 1.301 s | 64 input dispatches / 63 gaps; 64 upstream TTFT samples |
| Codex Desktop tools | 13.458 s | Unavailable | 26 input-bearing tool calls / 25 tool-dispatch gaps |

PhoneDive/Linger gaps include loading, waits and extra inference. Linger can dispatch multiple inputs from one request, including repeated ineffective actions. Codex gaps are **tool-call dispatch**, not measured device input timestamps: a call can contain multiple commands, sleeps and screenshot/tree acquisition. Do not compare that number as if all three measured an identical gesture boundary. Dispatch is not evidence of app success.

Linger TTFT is measured at real upstream HTTP send → first delta. PhoneDive uses its lane send → first-delta events; Codex lacks comparable network timing. Requests, contexts, transport and observation paths differ. P90 TTFT: PhoneDive actor 2.135 s, planner 2.432 s; Linger 2.068 s. This non-interleaved sample cannot rule out an external service latency effect.

## Context and cached reads

| Scope | Usage records | Input median / maximum | Cached input / total input |
|---|---:|---:|---:|
| PhoneDive actor | 37 | 2,968 / 5,890 | 54.95% |
| PhoneDive planner | 17 | — | 80.97% |
| PhoneDive all reported lanes | 57 | — | 64.29% |
| Linger all model requests | 64 | 3,617.5 / 4,212 | 33.19% |
| Codex Desktop all model responses | 56 | 89,304.5 / 122,473 | 97.57% |

Cache percentages are token-weighted service-reported reads, **not request hit rate, GPU KV utilization or a latency guarantee**. Codex used a much larger growing context. More cached tokens need not mean fewer total tokens, lower latency or lower cost. PhoneDive actor-only and whole-task ratios must not be interchanged. Codex per-response usage was summed once and checked against the final cumulative total; cumulative snapshots were not repeatedly added.

## Cost accounting: estimates, not invoices

For an explicitly shared configured rate of **$2.75/M ordinary input, $0.055/M cached input and $5.50/M output**:

| Run | Usage-based estimate | Missing-usage reservation | Coverage upper bound |
|---|---:|---:|---:|
| PhoneDive | $0.401187 | $0.260194 | $0.661381 |
| Linger, same-rate recalculation | $0.434784 | $0 | $0.434784 at these rates |
| Codex Desktop subscription | Unavailable | Unavailable | Not estimated |

PhoneDive had 57 usage receipts for 58 issued requests; the missing receipt is a post-answer memory call and remains reserved, not zero. Linger had all 64 receipts. Its original proxy used different accounting rates and a 2.75 uncertainty multiplier, producing a separate conservative bound of $0.450913; that is not the same number as this common-rate recalculation. Neither amount is an observed invoice or current price quotation. Hardware, subscription and human preparation/review costs are excluded. Lower completion or missing usage prevents an efficiency ranking from these estimates.

## 中文摘要

三轮为同一道简化租车题的单次顺序观察，非交错 A/B；PhoneDive 是未发布实验快照，不代表当前 `main` 默认效果。Linger 使用官方 core 加 Android 纯传输桥，不是官方 Mac 产品实测；Codex 是新建 Desktop 会话，不是 CLI。起点、模型接口、上下文及计时边界不同。

PhoneDive 110.194 秒交付 8/10；Codex 436.979 秒交付 9/10、超过五分钟，核到了更多保障信息；Linger 操作过两平台，但 178.493 秒因动作后新帧错误结束，无终答。不能按这三轮计算“同质量提速倍数”，也不能把未交付理解为完全没操作。Skydive/Freefall 没有本系列同题租车数据。

缓存为服务端 cached/input 的 token 加权占比；快轨、规划及整题分别列出，不是 GPU 命中率或延迟因果证明。费用仅为统一配置费率估算及保留的未知请求上界，不是账单；Codex 订阅不推算美元费用。原始视频、私人日志、账号内容及会话标识不公开。

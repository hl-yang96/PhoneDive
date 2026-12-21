# Recovering from a refused action

This path is available to supervised, read-only dual-track sessions. A plan can veto a gesture or ask for review. It cannot authorize a gesture, change the allowed apps, grant permissions, or certify the answer.

## How the planner tracks progress

The slow controller maintains a compact MAP alongside DONE, NOW, OPEN, RISK, WHY and NEXT. Each comparison group can carry a checked/required count and remaining subjects. Incomplete and inaccessible cells are separate. The planner sees recent action types, confirmed activity by app, previous coverage, and time remaining at the observed action cadence. After two unchanged updates the operator gets a prompt to pursue another gap or request review. Counts are estimates from model output. Numeric ratios can change order or be ambiguous. They never grant credit or trigger completion on their own.

The planner receives committed frames and records, with a separate current image. Stale progress cannot replace newer progress. After a rejection the new route must come from a fresh plan. A prior safety stop retains veto power. Final review uses evidence, excluding rejected proposals and their notes.

## What happens when an action is blocked

| Event | Effect |
|---|---|
| Local protected tap refused before input | Clear previews, reservations and cached guidance. Reobserve, wait for a replacement objective or review, then reobserve again. Allow only system Back or an authorized app switch on this page. |
| First repeated ineffective action, two successive precondition misses or a stuck scroll | Seek a different objective. Normal validation, repeat limits and failure caps continue to apply. |
| Verification, risk, uncertain write, explicit stop | Stop device work. No automatic retry or switch. |
| No valid slow decision during recovery | Stop. The host may summarize previously committed public notes only. |

Recovery is bounded to three redirections per task and a 12-second wait for each decision within the task timeout. A failed action never becomes a committed step or a parent for speculative execution. The same protected screen remains restricted until the window changes or a successful exit is followed by a broad visual transition. The supervised cart flow stays outside this recovery path.

## Verification

Run the offline tests from an installed checkout.

```sh
python -m unittest discover -s tests -p 'test_coverage_recovery.py'
```

Look for coverage_updated, replan_requested, replan_result and protected_route_veto in a private trace. These events carry counts and fixed reason labels. They omit screen contents, raw coordinates and model output. Count all attempts and time to final output. Report whether a real refusal actually occurred separately from test coverage.

## Handoff to review

The latest accepted MAP travels separately as an unverified checklist for ordinary coverage review and synthesis. The auditor must check the original task and observed evidence even when a field is missing from the checklist. A STOP ends all device access. The terminal summary after a stop receives only committed notes and the original task. Its answer stays partial. Comparison summaries should give a justified preference order, a conditional choice, or explain why ordering cannot be supported.

Look for `coverage_handoff` in new traces. `audit_veto` may carry a coarse category from a fixed vocabulary. Unsupported free text is discarded. This category is diagnostic only. It never changes how a stop is handled.

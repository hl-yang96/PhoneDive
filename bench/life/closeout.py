"""Optional, separately metered read-only rescue for desktop controller ports."""

import asyncio
import time

from phonedive.review import check_answer


def sample(frames, limit=16):
    """Stratify by observed app, then return the chosen images in time order."""
    groups = {}
    for i, (app, _) in enumerate(frames):
        groups.setdefault(app, []).append(i)
    if not groups:
        return []
    chosen = []
    per_app = max(2, limit // len(groups))
    for ids in groups.values():
        if len(ids) <= per_app:
            chosen.extend(ids)
        else:
            chosen.extend(
                ids[round(i * (len(ids) - 1) / (per_app - 1))] for i in range(per_app)
            )
    return [frames[i][1] for i in sorted(chosen)[:limit]]


async def run_with_closeout(
    controller, dev, client, model, prompt, task, log, deadline, path
):
    # Only collect frames observed by the controller during this task.
    # Don't run more actions after a denial, unsafe screen or timeout.
    observations = []
    original = dev.observe

    async def observe(base):
        f = await original(base)
        observations.append((dev.p.package, f.image))
        return f

    dev.observe = observe
    try:
        try:
            async with asyncio.timeout(max(0, deadline - time.monotonic() - 40)):
                raw = await controller(
                    dev, client, model, prompt, log, life=True, deadline=deadline
                )
        except TimeoutError:
            raw = "timeout"
        except RuntimeError as exc:
            if str(exc) not in {
                "protected action",
                "protected action near metric",
                "two pages without progress",
                "bounds",
                "safety stop",
                "input focus changed",
                "search input unconfirmed, do not submit",
            }:
                raise
            raw = "stopped " + str(exc)
    finally:
        dev.observe = original
    # No model or extra cost on a normal answer. Keep the original stop separate.
    (path / "native.txt").write_text(raw)
    if raw.startswith(("True ", "done ", "unverified ")) and raw.split(" ", 1)[
        1
    ].strip() not in ("", "Done", "None", "done"):
        return raw
    images = sample(observations)
    if not images:
        return raw
    log("closeout", frames=len(images))
    return await check_answer(
        client, model, task, [], "", images, synthesize=True, closeout=True, event=log
    )

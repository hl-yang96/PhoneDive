"""At most one extra read-only inference. No device access, no mixed token streams."""

import asyncio


async def hedged(factory, delay, event):
    sources = []
    pending = []

    def start():
        source = factory()
        sources.append(source)
        pending.append(asyncio.create_task(anext(source)))

    try:
        start()
        ready, _ = await asyncio.wait(pending, timeout=delay)
        if not ready:
            event("hedge_start")
            start()
            ready, _ = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
        # If both completed in the same scheduler tick, a stop has priority.
        winner = next(
            (
                i
                for i, task in enumerate(pending)
                if task in ready and task.result().lstrip().startswith("X")
            ),
            next(i for i, task in enumerate(pending) if task in ready),
        )
        for i, other in enumerate(pending):
            if i != winner:
                other.cancel()
        if len(pending) > 1:
            event("hedge_winner", backup=bool(winner))
        yield pending[winner].result()
        async for token in sources[winner]:
            yield token
    finally:
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        await asyncio.gather(*(s.aclose() for s in sources), return_exceptions=True)

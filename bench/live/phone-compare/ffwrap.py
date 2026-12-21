import asyncio
import io
import json
import time

from freefall.act.events import HeldState
from freefall.act.executor import ExecResult
from freefall.brain import Brain, BrainConfig
from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.decide.structured import StructuredDecider
from freefall.providers.base import StreamTiming
from freefall.providers.openai_responses import inputs
from freefall.safety.gate import SafetyGate
from freefall.safety.killswitch import KillSwitch
from freefall.types import DisplayGeometry, Frame

from phonedive.duplex import changed


async def runff(dev, client, model, task, log, *, life=False, deadline=None):
    from mobile_input import ActionFence, with_clock

    from phonedive.tracks import usage

    clock = SessionClock()
    ring = FrameRing()
    ks = KillSwitch()
    frame = None
    key = None

    async def observe():
        nonlocal frame, key
        old = frame
        frame = await dev.observe(False)
        b = io.BytesIO()
        frame.image.save(b, "JPEG", quality=89)
        w, h = frame.image.size
        key = ring.push(
            Frame(
                b.getvalue(),
                w,
                h,
                clock.now(),
                display=DisplayGeometry(1, 0, 0, w, h, 1),
                changed=not old or changed(old, frame),
            )
        )

    class Provider:
        name = "openai:" + model
        lane = "actor"
        supports_images = True
        supports_audio_in = False

        async def stream(self, messages, *, images=(), tools=(), max_tokens=800):
            fence = ActionFence() if deadline and self.lane == "actor" else None
            self.timing = StreamTiming()
            log("request", lane=self.lane)
            data = {
                "model": model,
                "reasoning": {"effort": "none"},
                "store": False,
                "stream": True,
                "max_output_tokens": max_tokens,
                "input": with_clock(
                    inputs(messages, images), deadline if self.lane == "actor" else None
                ),
            }
            async with client.stream(
                "POST", "https://api.openai.com/v1/responses", json=data
            ) as resp:
                self.timing.mark_headers()
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.startswith("data: {"):
                        continue
                    e = json.loads(line[6:])
                    if e["type"] == "response.output_text.delta":
                        if not self.timing.first_token_at:
                            log("first_token")
                        self.timing.mark_token()
                        delta = fence.feed(e["delta"]) if fence else e["delta"]
                        if delta:
                            yield delta
                    elif e["type"] == "response.completed":
                        usage(log, self.lane, e.get("response", {}))
                        if fence and fence.discarded:
                            log("stale_tail_dropped")
                        self.timing.mark_done()
                        return
                raise RuntimeError("incomplete provider response")

    class PhoneBrain(Brain):
        async def _finalize(self, cmd, assessed):
            initial = assessed.action
            verdict = await super()._finalize(cmd, assessed)
            if verdict.action != "allow":
                log("ff_refusal", op=cmd.verb, initial=initial, risk=verdict.risk)
            return verdict

        async def _verify_done(self, summary):
            # A single last frame cannot attest to the entire cross-app report.
            # Keep the final response explicitly unverified at the write deadline.
            if deadline and deadline - time.monotonic() <= 90:
                self._verify_held = None
                return None
            return await super()._verify_done(summary)

        def _stop_on_refused(self, cmd, why):
            # Match server/dispatch.py for an unposted stale_target only.
            # The sink already pushed a new audited observation. Drop the
            # remainder of this turn, including any premature done.
            if (
                life
                and why
                in (f"{cmd.verb} failed: stale_target", "open failed: unknown app")
                and cmd.verb in ("click", "type", "press", "scroll", "open")
            ):
                self._done_summary = None
                self._refused_turn = True
                self.interrupt("command rejected")
                self.feedback.append(
                    "Command not posted. Use open with one of these exact packages: "
                    + ", ".join(dev.apps)
                    if why == "open failed: unknown app"
                    else "Command not posted. Decide again on the new frame."
                )
                log("ff_reobserve")
                return
            return super()._stop_on_refused(cmd, why)

    class Sink:
        held = HeldState()
        killswitch = ks

        def release_all(self):
            return []

        async def execute(self, cmd, ref):
            v, a = cmd.verb, cmd.args
            log("ff_op", op=v)
            if v in ["note", "done", "say", "task", "inspect"]:
                return ExecResult(cmd, posted_t=clock.now())
            if ref is not key:
                if (
                    life
                    and not dev.supervised_cart
                    and ref is not None
                    and ref.seq < key.seq
                ):
                    log("ff_old_frame", op=v)
                    return ExecResult(cmd, error="stale_target")
                return ExecResult(cmd, error="screen changed; observe again")
            if v == "click" and a["button"] == "left" and a["count"] == 1:
                c = f"T {a['x']} {a['y']}"
            elif v == "press" and list(a["keys"]) in (["escape"], ["esc"]):
                c = "B"
            elif v == "scroll" and not a["dx"] and a["dy"]:
                c = "N" if a["dy"] > 0 else "P"
            elif life and v in ("type", "open"):
                from mobile_input import convert

                try:
                    c = convert(v, a["text"], dev.apps)
                except ValueError:
                    if v != "open" or not deadline:
                        raise
                    log("ff_unknown_app")
                    await observe()
                    return ExecResult(cmd, error="unknown app")
            elif v == "wait":
                c = "W"
                await asyncio.sleep(min(2, a["ms"] / 1000))
            else:
                return ExecResult(cmd, error="unsupported phone input")
            ok = await dev.act(frame, c)
            stamp = clock.now()
            if ok:
                log("applied", op=c[0])
                await dev.settle()
            before = frame
            await observe()
            stale = (
                not ok
                and life
                and v in ("click", "scroll", "press")
                and dev.stale_before_dispatch
                and not dev.supervised_cart
                and frame.stamp > before.stamp
            )
            return ExecResult(
                cmd,
                posted_t=stamp,
                injected=ok,
                error=None if ok else "stale_target" if stale else "refused",
            )

    await observe()

    # The offline keyword decider cannot see what a pixel tap targets.
    # Use the upstream visual classifier for live life tasks. Preserve
    # upstream thresholds and denials, including all confirmation stops.
    class PhoneGate(SafetyGate):
        async def assess(self, cmd, ref=None, context="", **kw):
            # Upstream asks for focus metadata when typing a space. Supply
            # actual Android focus, never a synthetic permission or verdict.
            if (
                deadline
                and cmd.verb == "type"
                and " " in cmd.args["text"]
                and cmd.args["text"].isprintable()
                and not kw.get("targets")
                and ref is key
            ):
                from mobile_input import search_focus

                raw = await asyncio.to_thread(
                    dev.p.adb, "exec-out", "uiautomator", "dump", "/dev/tty"
                )
                target = search_focus(raw, dev.p.package, dev.p.display[1])
                if target and await asyncio.to_thread(dev.focus) == frame.window:
                    kw["targets"] = [target]
                    log("ff_focus_verified")
            return await super().assess(cmd, ref, context, **kw)

    safety = Provider()
    safety.lane = "safety"
    gate = (
        PhoneGate(StructuredDecider(safety), live=True, timeout_s=16)
        if life
        else SafetyGate(live=True)
    )
    verifier = Provider()
    verifier.lane = "verifier"
    brain = PhoneBrain(
        provider=Provider(),
        ring=ring,
        executor=Sink(),
        decider=StructuredDecider(verifier) if deadline else None,
        clock=clock,
        gate=gate,
        killswitch=ks,
        config=BrainConfig(
            dry_run=False,
            draw=False,
            max_tokens=3200 if life else 1200,
            coordinate_space="pixels",
            max_turns=100 if life else 32,
            max_seconds=1200 if life else 155,
            verify_done=bool(deadline),
            early_done_threshold=None,
        ),
        printer=lambda msg: None,
    )
    result = await brain.run(
        task
        + '\nYou control the Android phone image directly. Use click X Y, press escape for Android Back, scroll X Y 0 DY for one page, wait, note "facts" before leaving details, and done "full final answer". Only the specified phone inputs. Output only one mobile command per turn. Never combine a tap with typing. Reobserve after each navigation. Coordinates are screenshot pixels.'
    )
    if result.status == "error":
        safe_errors = (
            "protected action",
            "verification required",
            "input focus changed",
            "bounds",
            "unexpected app or overlay",
            "two pages without progress",
            "search input unconfirmed",
            "screen did not settle",
            "not an authorized input",
            "invalid command",
        )
        reason = next((k for k in safe_errors if k in str(result.error)), "unknown")
        log("ff_error", reason=reason)
        if reason == "verification required":
            raise RuntimeError(reason)
    log("ff_result", status=result.status, turns=result.turns)
    return result.status + " " + result.summary

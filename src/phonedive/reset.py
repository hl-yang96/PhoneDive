"""Paired-run environment checks. Snapshots stay private, diagnostics contain field names only."""

import hashlib
import json
import os
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from .runtime import grid, mask
from .scan import delta


@dataclass(frozen=True)
class Surface:
    package: str
    activity: str
    version: str
    size: tuple
    vpn: bool
    proxy_digest: str
    network: str
    filters: dict
    history: tuple
    account_digest: str


def connectivity_state(raw):
    """Read transports, never capability flags such as NOT_VPN or NOT_METERED."""
    net = re.search(r"Active default network:\s*(\d+)", raw)
    if not net:
        raise RuntimeError("default network unknown")
    active = set()
    vpn = False
    for row in raw.splitlines():
        if "NetworkAgentInfo" not in row:
            continue
        if re.search(r"\b(DISCONNECTED|DISCONNECTING|CONNECTING)\b", row):
            continue
        ident = re.search(
            r"network\{(\d+)\}| - (\d+)\]|NetworkAgentInfo\{network=(\d+)", row
        )
        if not ident:
            continue
        segment = re.search(
            r"Transports?:\s*([A-Z_&| ]+?)(?=\s+[A-Z][a-z]+:|\]|$)", row
        )
        labels = segment[1] if segment else row.split("Capabilities:")[0]
        names = set(re.findall(r"\b(VPN|WIFI|CELLULAR|ETHERNET)\b", labels.upper()))
        vpn |= "VPN" in names
        if net[1] in ident.groups():
            active.update(names)
    if not active:
        raise RuntimeError("cannot identify active transport")
    return "+".join(sorted(active)), vpn


def snapshot(phone, folder, filters, history, account, *, prehashed=False):
    folder = Path(folder)
    if folder.exists():
        raise FileExistsError(folder)
    phone.window = None
    phone.check()
    image = phone.png()

    def command(*args):
        return phone.adb("shell", *args).decode(errors="replace")

    transport, vpn = connectivity_state(command("dumpsys", "connectivity"))
    version = re.search(
        r"versionCode=(\d+)", command("dumpsys", "package", phone.package)
    )
    if not version:
        raise RuntimeError("package version unknown")

    def digest(text):
        return hashlib.sha256(text.encode()).hexdigest()

    proxy = command("settings", "get", "global", "http_proxy")
    phone.check()
    state = Surface(
        phone.package,
        phone.window.split()[-1],
        version[1],
        image.size,
        vpn,
        digest(proxy),
        transport,
        filters,
        tuple(history),
        account if prehashed else digest(account),
    )
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    image.save(folder / "screen.png")
    path = folder / "surface.json"
    path.write_text(json.dumps(asdict(state), ensure_ascii=False))
    os.chmod(path, 0o600)
    return state, image


def removable(before, after, entered):
    """Only new, uniquely attributable terms qualify for individual removal."""
    return tuple(
        t
        for t in after.history
        if t
        and t in entered
        and t not in before.history
        and after.history.count(t) == 1
    )


def compare(before, after):
    a, im = before
    b, current = after
    diff = [k for k in asdict(a) if getattr(a, k) != getattr(b, k)]
    drift = delta(grid(mask(im)), grid(mask(current)))
    # Optional pre-registered content band for pages with rotating promotions.
    # Always expose full drift. A cropped comparison is exploratory only.
    band = a.filters.get("_review_band")
    full = drift
    if band is not None:
        if (
            not isinstance(band, list)
            or len(band) != 2
            or not all(type(n) is int for n in band)
            or not 0 <= band[0] < band[1] <= 100
            or band[1] - band[0] < 20
        ):
            raise ValueError("invalid review band")

        def region(image):
            return grid(
                mask(image).crop(
                    (
                        0,
                        image.height * band[0] // 100,
                        image.width,
                        image.height * band[1] // 100,
                    )
                )
            )

        drift = delta(region(im), region(current))
    return {
        "full_visual_delta": round(full, 5),
        "review_band": band,
        "mismatch": diff,
        "visual_delta": round(drift, 5),
        "needs_review": bool(diff or drift > 0.012),
    }


def load(folder):
    from PIL import Image

    values = json.loads((folder / "surface.json").read_text())
    for key in ("size", "history"):
        values[key] = tuple(values[key])
    with Image.open(folder / "screen.png") as image:
        return Surface(**values), image.convert("RGB")


def pages(root):
    paths = {p.parent.parent.name for p in root.glob("*/before/surface.json")}
    if "start" not in paths:
        raise RuntimeError("missing start page")
    return sorted(paths)


def verify_run(root, reference=None):
    if (root / "excluded.json").exists():
        raise RuntimeError("excluded trial: incomplete restoration")
    names = pages(root)
    if reference and names != pages(reference):
        raise RuntimeError("reviewed page set changed")
    for name in names:
        before = load(root / name / "before")
        after = load(root / name / "after")
        restored = load(root / name / "restored")
        if (
            after[0].account_digest != before[0].account_digest
            or after[0].package != before[0].package
        ):
            raise RuntimeError("identity mismatch during reset")
        if compare(before, restored)["needs_review"]:
            raise RuntimeError("unresolved reset difference on " + name)
        if (
            reference
            and compare(load(reference / name / "before"), before)["needs_review"]
        ):
            raise RuntimeError("inconsistent starting surface on " + name)
    return names


def exclude_history_drift(root, reason):
    """Fail this series permanently if only the history cannot be restored."""
    if reason != "no-individual-delete":
        raise ValueError("unsupported exclusion reason")
    names = pages(root)
    drift = False
    for name in names:
        before = load(root / name / "before")
        after = load(root / name / "after")
        restored = load(root / name / "restored")
        result = compare(before, restored)
        if (
            result["mismatch"] not in ([], ["history"])
            or result["visual_delta"] > 0.012
            or before[0].account_digest != after[0].account_digest
            or before[0].package != after[0].package
        ):
            raise RuntimeError("unresolved non-history change")
        if "history" in result["mismatch"]:
            # Every original entry must remain in order, including duplicates.
            it = iter(restored[0].history)
            if not all(word in it for word in before[0].history):
                raise RuntimeError("original history missing or reordered")
            drift = True
    if not drift:
        raise RuntimeError("no history drift")
    with (root / "excluded.json").open("x") as fp:
        json.dump({"reason": reason, "time": time.time()}, fp)


def acquire_trial(phone, root, series, registry):
    """Under the device lock, make an interrupted run block the next one."""
    root, series = root.resolve(), series.resolve()
    if root == series:
        raise ValueError("run and series must be distinct")
    series.mkdir(mode=0o700, parents=True, exist_ok=True)
    registry.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if registry.exists():
        previous = json.loads(registry.read_text())
        old_root = Path(previous["root"])
        if (old_root / "excluded.json").exists():
            if (
                series == Path(previous.get("series", old_root.parent))
                or (series / "reference.json").exists()
            ):
                raise RuntimeError("new series required after exclusion")
            for name in pages(old_root):
                if name not in pages(root):
                    raise RuntimeError("review the same pages after exclusion")
                last = load(old_root / name / "restored")
                current = load(root / name / "before")
                if (
                    last[0].package == current[0].package
                    and compare(last, current)["needs_review"]
                ):
                    raise RuntimeError("unreviewed changes after exclusion")
        else:
            verify_run(old_root, Path(previous["reference"]))
    baseline = series / "reference.json"
    reference = (
        Path(json.loads(baseline.read_text())["root"]) if baseline.exists() else root
    )
    if pages(root) != pages(reference):
        raise RuntimeError("reviewed page set changed")
    for name in pages(root):
        if (root / name / "after").exists() or (root / name / "restored").exists():
            raise RuntimeError("reuse of pre-existing trial")
        if compare(load(reference / name / "before"), load(root / name / "before"))[
            "needs_review"
        ]:
            raise RuntimeError("inconsistent starting surface on " + name)
    old = load(root / "start" / "before")
    base = old[0]
    if phone.package != base.package:
        raise RuntimeError("wrong foreground package")
    if time.time() - (root / "start/before/surface.json").stat().st_mtime > 180:
        raise RuntimeError("review start screen again")
    alias = base.account_digest
    check = snapshot(
        phone, root / "preflight", base.filters, base.history, alias, prehashed=True
    )
    if compare(old, check)["needs_review"]:
        raise RuntimeError("live start differs from reviewed start")
    if not baseline.exists():
        with baseline.open("x") as f:
            json.dump({"root": str(root)}, f)
    pending = registry.with_suffix(".tmp")
    pending.write_text(
        json.dumps(
            {
                "root": str(root),
                "series": str(series),
                "reference": str(reference),
                "started": time.time(),
            }
        )
    )
    pending.replace(registry)


def main():
    """Use separately reviewed, private manifests to avoid guessing history ownership."""
    import argparse

    from .device import Phone, select

    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["before", "after", "restored", "gate"])
    parser.add_argument("root", type=Path)
    parser.add_argument("--serial")
    parser.add_argument("--package")
    parser.add_argument("--manifest", type=Path)
    a = parser.parse_args()
    if a.phase == "gate" and not (a.root / "before").exists():
        print(json.dumps({"verified_pages": len(verify_run(a.root))}))
        return
    if a.phase == "gate":
        result = compare(load(a.root / "before"), load(a.root / "restored"))
        print(json.dumps(result))
        if result["needs_review"]:
            raise SystemExit(2)
        return
    if not (a.package and a.manifest):
        parser.error("package and reviewed manifest required")
    m = json.loads(a.manifest.read_text())
    if (
        not m.get("account")
        or not isinstance(m.get("history"), list)
        or not isinstance(m.get("filters"), dict)
    ):
        parser.error(
            "manifest requires reviewed account alias, history list and filters"
        )
    if a.phase != "before":
        required = "after" if a.phase == "restored" else "before"
        if not (a.root / required / "surface.json").exists():
            parser.error("missing earlier phase")
    if not all(isinstance(t, str) and t for t in m["history"]) or not isinstance(
        m.get("entered", []), list
    ):
        parser.error("invalid history or entered list")
    p = Phone(select(a.serial), a.package)
    with p.lease():
        dest = a.root / a.phase
        if a.phase == "restored" and dest.exists():
            if not compare(load(a.root / "before"), load(dest))["needs_review"]:
                raise SystemExit("already restored")
            dest.rename(a.root / ("review-" + str(time.time_ns())))
        now = snapshot(p, dest, m["filters"], m["history"], m["account"])
    if a.phase == "before":
        return
    original = load(a.root / "before")
    result = compare(original, now)
    if a.phase == "after":
        if (
            original[0].account_digest != now[0].account_digest
            or original[0].package != now[0].package
        ):
            raise SystemExit("identity changed, do not modify history")
        candidates = removable(original[0], now[0], m.get("entered", []))
        path = a.root / "after" / "review.json"
        path.write_text(
            json.dumps(
                {"individual_only": candidates, "restore": original[0].filters},
                ensure_ascii=False,
            )
        )
        result["candidate_count"] = len(candidates)
    print(json.dumps(result))
    if a.phase == "restored" and result["needs_review"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

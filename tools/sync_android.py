"""Export the Android distribution from the canonical PhoneDive checkout.

Run from PhoneDive. A previously modified destination is never silently replaced.
The Android checkout can also verify its tracked core without its sibling.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
LOCK = "phonedive-source.json"
TESTS = {
    "test_android_adapter", "test_android_call", "test_doujie_standby",
    "test_audio_meter", "test_target_match", "test_unified_engine",
    "test_visual_cadence", "test_inflight_abort", "test_display_route",
}


def contents(root):
    files = {}
    for line in subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root,
    ).decode().split("\0"):
        if not line:
            continue
        rel = Path(line)
        if not (
            line in {"LICENSE", ".gitattributes", ".gitignore", "tools/sync_android.py", "tools/secondary_display.py", "android/docs/background.zh-CN.md", "android/res/drawable-nodpi/doujie_atlas.png",
                     "android/build.gradle", "android/gradle.properties", "android/settings.gradle", "android/gradlew",
                     "android/gradlew.bat", "android/build.py", "android/AndroidManifest.xml",
                     "android/README.zh-CN.md", "android/docs/shared-engine.zh-CN.md", "android/tests/AndroidManifest.xml"}
            or (line.startswith("src/phonedive/") and rel.suffix in {".py", ".html", ".swift"})
            or (line.startswith(("android/python/", "android/src/", "android/res/",
                                 "android/tests/java/", "android/gradle/wrapper/"))
                and rel.suffix in {".py", ".java", ".xml", ".webp", ".jar", ".properties"})
            or (rel.parent == Path("tests") and rel.stem in TESTS and rel.suffix == ".py")
        ):
            continue
        path = root / rel
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError(f"Unexpected symlink: {rel}")
        if path.is_file():
            files[line] = digest(path)
    if "src/phonedive/native_session.py" not in files:
        raise SystemExit("Missing PhoneDive source")
    return dict(sorted(files.items()))


def digest(path):
    data = path.read_bytes()
    if path.name == "gradlew.bat":
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def verify(root):
    lock = json.loads((root / LOCK).read_text())["files"]
    actual = contents(root)
    changed = [k for k in set(lock) | set(actual) if lock.get(k) != actual.get(k)]
    if changed:
        raise SystemExit("Source drift: " + ", ".join(sorted(changed)))
    print(f"Verified {len(lock)} files including {sum(k.startswith('src/') for k in lock)} shared engine files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, default=ROOT.parent / "open-doubao-phonedive")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--verify-local", action="store_true")
    args = parser.parse_args()
    if args.verify_local:
        return verify(ROOT)
    dest = args.target.resolve()
    if dest == ROOT or not (dest / ".git").exists():
        raise SystemExit("Select a separate Git checkout")
    files = contents(ROOT)
    manifest = dest / LOCK
    if args.write:
        previous = json.loads(manifest.read_text())["files"] if manifest.exists() else {}
        for rel in sorted(set(previous) | set(files)):
            target = dest / rel
            if target.is_symlink() or not target.resolve().is_relative_to(dest):
                raise SystemExit("Unexpected link: " + rel)
            if target.exists() and digest(target) not in (previous.get(rel), files.get(rel)):
                raise SystemExit("Local edits need review: " + rel)
        for rel in previous.keys() - files.keys():
            (dest / rel).unlink(missing_ok=True)
        for rel in files:
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists() or digest(target) != files[rel]:
                shutil.copy2(ROOT / rel, target)
        manifest.write_text(json.dumps({"source": "hl-yang96/PhoneDive", "files": files}, indent=2) + "\n")
    verify(dest)
    if contents(dest) != files:
        raise SystemExit("PhoneDive has newer sources. Run tools/sync_android.py --write")


if __name__ == "__main__":
    main()

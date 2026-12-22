"""Resolve display names locally. Device metadata never grants launch permission."""

import contextlib
import re
import secrets
import subprocess

from .device import server
from .voice import LABELS, launcher_apps

PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:[.][A-Za-z][A-Za-z0-9_]*)+")
NAME = re.compile(r"[一-龥A-Za-z0-9_·.+-]{1,48}")


def label_key(label):
    return re.sub(r"[^一-龥A-Za-z0-9]", "", label).lower()


def parse_labels(raw):
    """Parse only full scrcpy app rows. Drop incomplete or conflicting names."""
    names = {}
    for line in raw.decode(errors="replace").split("\n"):
        match = re.fullmatch(r" [*-] ([^\r\n]+?) +([A-Za-z0-9_.]+) *", line)
        if not match:
            continue
        label, package = match.groups()
        label = label.replace(" ", "")
        if not PACKAGE.fullmatch(package):
            continue
        if (
            not NAME.fullmatch(label)
            or not label_key(label)
            or names.get(package, label) != label
        ):
            names[package] = None
        else:
            names[package] = label
    return {p: name for p, name in names.items() if name}


def device_labels(phone):
    """Use a separate, short-lived copy of the pinned server inside the lease."""
    jar = server()
    path = "/data/local/tmp/phonedive-query-" + secrets.token_hex(12) + ".jar"
    try:
        phone.adb("push", str(jar), path)
        raw = phone.adb(
            "shell",
            "CLASSPATH=" + path,
            "app_process",
            "/",
            "com.genymobile.scrcpy.Server",
            "5.0.1",
            "list_apps=true",
            "cleanup=false",
        )
    finally:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            phone.adb("shell", "rm", "-f", path)
    names = parse_labels(raw)
    if not names:
        raise RuntimeError("No Android display names found")
    return names


def inventory(phone):
    names = device_labels(phone)
    return {p: names[p] for p in launcher_apps(phone, names)}


def session_labels(phone, grants, *, found=None):
    """Resolve only missing names, once before audio capture. Keep grants separate."""
    names = {p: LABELS[p] for p in grants if p in LABELS}
    if len(names) == len(grants):
        return names
    if found is None:
        try:
            found = device_labels(phone)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            return names
    reserved = {label_key(label) for label in LABELS.values()}
    missing = {p: found[p] for p in grants if p not in names and p in found}
    keys = [label_key(n) for n in missing.values()]
    for p, label in missing.items():
        key = label_key(label)
        if key not in reserved and keys.count(key) == 1:
            names[p] = label
    return names

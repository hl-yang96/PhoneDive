"""Shared translations for opted-in, multi-app Android comparisons."""

from phonedive.duplex import parse
from phonedive.voice import LABELS


def convert(verb, text, apps):
    if verb == "open":
        for index, package in enumerate(apps):
            if text == package or text == LABELS.get(package, package):
                return f"A {index}"
    if verb == "type":
        cmd, note = parse("I " + text)
        if not note and cmd == "I " + text:
            return cmd
    raise ValueError("not an authorized input")

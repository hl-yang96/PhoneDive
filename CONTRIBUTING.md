# Contributing

Use Python 3.12 and install with `python -m pip install -e .`. Run `python -m unittest discover -s tests`, `phonedive demo` and `phonedive demo --interrupt`. No phone or credentials are required.

For a new device adapter, test interrupted input, stale window identity, coordinate mapping, and ambiguous effects using synthetic images. For a planner, test truncated replies and duplicates. Keep device input opt-in. Include the timing boundaries, cold and warm runs, failures and independently checked results for performance claims. Avoid submitting raw screenshots, tokens, device identifiers, package histories or chat logs.

The code is under MIT. External scrcpy, model weights and provider services retain their own licenses and terms. They are not included in the distribution.

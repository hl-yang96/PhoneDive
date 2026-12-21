# Contributing

Use Python 3.12 and install with `python -m pip install -e .`. Run `python -m unittest discover -s tests`, `phonedive demo` and `phonedive demo --interrupt`. No phone or credentials are required.

For a new device adapter, test interrupted input, stale window identity, coordinate mapping, and ambiguous effects using synthetic images. For a planner, test truncated replies and duplicates. Keep device input opt-in. Include the timing boundaries, cold and warm runs, failures and independently checked results for performance claims. Avoid submitting raw screenshots, tokens, device identifiers, package histories or chat logs.

The code is under MIT. External scrcpy, model weights and provider services retain their own licenses and terms. They are not included in the distribution.

## Help with Android and Studio

- Pick a public page and a task with a checkable answer. For scrolling, record which list item should overlap. Use the [Android issue form](.github/ISSUE_TEMPLATE/android.yml).
- Keep app-specific coordinates, search shortcuts and task answers out of the agent. Report the result users got, time through delivery, model usage and interruptions together.
- Run `python bench/paired/verify.py` to check the case study. Run `python demo.py` for the offline Studio replay. Changes to the UI can be tested with installed Chrome, `pip install '.[bench]'` and `PHONEDIVE_UI_TEST=1 python -m unittest discover -s tests -p test_studio_ui.py`. These checks use a local browser and do not touch your phone.

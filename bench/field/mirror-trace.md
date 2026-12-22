# Supervised mirror recording on macOS

Run from the checkout with Python 3.10+, scrcpy 5 and an authorized, exclusively held Android device. Use an unlocked desktop. Keep the output in a new, private directory outside the checkout.

```sh
python bench/field/mirror_trace.py "$HOME/.local-trial-01" --serial "$ANDROID_SERIAL"
```

This opens a silent Android Mirror window and samples Skydive process traffic with macOS nettop. It sends no task. Check the live preview, supervise the trial and stop with Ctrl+C after the answer. The eight-minute recording cap includes setup. Stop the controller separately before closing the mirror.

- Treat capture.mp4 and events.jsonl as private. The recording includes visible screen content. The trace preserves mirror coordinates and timings, omitting text, key codes, device IDs and network endpoints. Never record login flows.
- Each event carries host receipt time (unix) and seconds since recorder start (t). The video has its own clock. Align a visible transition before joining streams. Measure task duration separately.
- Touch down/move/up and scroll are scrcpy client input logs. Check visible effects on video. A drag has multiple events, and a single text edit can yield many keystrokes. Missing events may indicate incompatible logging.
- Network rows are delta samples. Discard the initial sample before the trial. Sum process rows for totals or tcp4/tcp6/udp4/udp6 rows for a breakdown, never both. Use local_time for sampling time. Nulls mean unavailable. Other traffic in the same process may be included. Counts give no application messages, inference frequency or billable tokens.

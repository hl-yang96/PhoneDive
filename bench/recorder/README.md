# Voice benchmark recorder

Run `python3 bench/recorder/server.py ~/.phonedive/voice-cases` on macOS and open the loopback URL it prints in Chrome. Keep this process running during recording. The URL is private to that instance. Nothing is submitted to a model.

Select live interaction or a complex request. Record with real pauses, mark useful moments if desired, then save. Save also stops the microphone. Each entry has an original mono PCM WAV at the browser's sample rate, a mono 16 kHz replay WAV (macOS afconvert), and case.json with marker offsets in seconds. Keep personal recordings outside the repository. The tab holds unsaved audio in memory. Foreground recording is recommended. Never refresh before saving.

For a live test measure each independently actionable phrase to its first matching device dispatch. Keep ASR delay separate. For a complex request compare verified outcomes, end-to-end elapsed time and consecutive dispatch gaps after the request. Preserve pauses in both. A manual marker is a reference for review, not proof of semantic completion.

## Audit a recorded trace

Run `python bench/recorder/intervals.py original.wav log.jsonl` for native events (one ASR ready timestamp, then actual dispatch events with timestamps in seconds), or pass a CSV with voice_s, event, mac_x and mac_y for mouse events already aligned to audio. The report does not contain transcripts or coordinates. Keep the source files private.

The native unit includes launch, navigation, text and gestures. The pointer unit counts button downs, including drag starts, excluding scrolling and keystrokes. An additional sensitivity calculation merges consecutive presses less than 650 ms apart with less than 8 points of movement per axis. Neither unit measures model calls or success. Post-audio statistics require both endpoints to follow the original audio. A single point has no interval. Use screen evidence to mark the first relevant action and verify outcomes independently.

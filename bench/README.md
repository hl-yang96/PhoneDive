# Android license-list benchmark

On a Xiaomi Android 15 phone, read the versions of ANGLE, Cronet, SQLite, TensorFlow and ZXing across multiple viewports. Only an exact five-field match passes. The score function contains reference labels, never sent to the model. Different OS builds require independently checked labels. The script only supports the specified license viewer on a 1080 × 2400 display. It scrolls, records masked evidence locally and sends selected public images to the paid OpenAI Responses API. Review the screen before proceeding. No purchases or account interactions.

Use macOS with Xcode command-line tools, Python 3.12, an installed copy of this checkout, adb, and OPENAI_API_KEY. Run phonedive setup, open the system license list, wait for Libraries, keep the device awake, and close competing controllers. Use unique private output paths. From the repository root:

```bash
umask 077
mkdir -p .runtime
swiftc -O bench/lines.swift -o .runtime/lines
PHONEDIVE_RECORD=1 python bench/versions.py "$ANDROID_SERIAL" .runtime/lines .runtime/trials png sweep sweep png png sweep
python bench/versions.py "$ANDROID_SERIAL" .runtime/lines .runtime/control stream stream stream
```

The device lock is shared with PhoneDive. Each trial resets to the top and checks the header, outside the timer. Do not publish recordings without reviewing all frames. Recording is silent at 15 fps, sampling the latest host frame with top and bottom bars masked. Host timing includes screen capture, checks, gestures, model requests, parsing and exact scoring. Excludes setup, reset, encoding drain and human review. The original main series used a shared 0.670 s stream setup, the separate video control used 0.583 s. Both main paths recorded video. Model and API settings are shared. The model extracts values, Python controls navigation. This is not an independent Codex agent benchmark.

| Method | Seconds in order | Median | Exact | Terra calls / swipes |
|---|---|---:|---:|---:|
| png, ADB PNG at each settled page | 17.001, 14.849, 16.023 | 16.023 | 3/3 | 4 / 3 |
| stream, settled scrcpy frame per page | 14.039, 14.385, 17.943 | 14.385 | 3/3 | 4 / 3 |
| sweep, moving-frame row collection | 3.760, 3.451, 4.168 | 3.760 | 3/3 | 1 / 1 |

The main series used PNG, sweep, sweep, PNG, PNG, sweep. Median ratio 4.26×. The stream series ran separately without recording. A pilot with static row batching took 7.700 s against 21.422 s for PNG. One reset failed before timing and was corrected. After moving sweep into phonedive.scan, an additional smoke run took 3.769 s. No failed timed trials were dropped. Only this fixture has been tested. Different gestures are intentional: the collector can sample intermediate frames during one long fling. Local Vision OCR locates labels, original image crops supply the versions. No claim about general app speed or end-to-end autonomous planning.

[USB 真机分页与往返组合评测](pages.md) · [事件数据](pages.json)

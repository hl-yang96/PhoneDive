"""Fixed-rate MP4 from host frames. No audio, system bars masked."""

import threading
import time
from fractions import Fraction

from phonedive.runtime import mask


class Recording:
    def __init__(self, v, path):
        self.v = v
        self.path = path
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.capture, daemon=True)
        self.error = None

    def __enter__(self):
        self.start = time.monotonic()
        self.thread.start()
        return self

    def capture(self):
        try:
            import av

            with av.open(str(self.path), "w") as out:
                stream = out.add_stream("libx264", rate=15)
                stream.width, stream.height = self.v.latest()[2].size
                stream.pix_fmt = "yuv420p"
                stream.options = {"crf": "18", "preset": "veryfast", "threads": "2"}
                i = 0
                while not self.stop.is_set():
                    self.stop.wait(max(0, self.start + i / 15 - time.monotonic()))
                    frame = av.VideoFrame.from_image(mask(self.v.latest()[2]))
                    frame.pts = i
                    frame.time_base = Fraction(1, 15)
                    for packet in stream.encode(frame):
                        out.mux(packet)
                    i += 1
                for packet in stream.encode():
                    out.mux(packet)
        except Exception as e:
            self.error = e

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join()
        if self.error:
            raise self.error

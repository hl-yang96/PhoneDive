"""Local input-volume telemetry. No audio storage, ASR or model dependency."""

from collections import deque
from contextlib import asynccontextmanager
import math
import threading
import time

import numpy as np

WINDOW_SECONDS = 0.05
FLOOR_DB = -55.0
CEILING_DB = -12.0
RELEASE_SECONDS = 0.18


@asynccontextmanager
async def meter_scope(meter):
    try:
        yield
    finally:
        if meter is not None:
            meter.close()


class PCMEnvelope:
    """Causal 50 ms RMS windows over normalized mono PCM, independent of chunks.

    Values use fixed dB limits, immediate attack and a 180 ms release. Only
    sums/counts are retained; unfinished PCM is never buffered or persisted.
    Each returned value belongs to a window ending at (index + 1) * 0.05 s.
    """

    def __init__(self, sample_rate=16000):
        if sample_rate <= 0:
            raise ValueError("sample rate must be positive")
        self.window = max(1, round(sample_rate * WINDOW_SECONDS))
        self.release = math.exp(-WINDOW_SECONDS / RELEASE_SECONDS)
        self.reset()

    def reset(self):
        self.count = 0
        self.energy = self.value = 0.0

    def push(self, pcm):
        data = np.asarray(pcm, dtype=np.float32)
        if data.ndim != 1:
            raise ValueError("expected normalized mono PCM")
        data = np.clip(np.nan_to_num(data, copy=True, nan=0, posinf=0, neginf=0), -1, 1)
        values = []
        pos = 0
        while pos < len(data):
            size = min(self.window - self.count, len(data) - pos)
            part = data[pos:pos + size].astype(np.float64)
            self.energy += float(np.dot(part, part))
            self.count += size
            pos += size
            if self.count == self.window:
                rms = math.sqrt(self.energy / self.count)
                db = 20 * math.log10(max(rms, 1e-12))
                level = min(1.0, max(0.0, (db - FLOOR_DB) / (CEILING_DB - FLOOR_DB)))
                self.value = max(level, self.value * self.release)
                if self.value < 0.02:
                    self.value = 0.0
                values.append(self.value)
                self.count = 0
                self.energy = 0.0
        return values


class AudioLevelFeed:
    """One capture generation, with a bounded latest-values mailbox.

    push may run on a capture consumer thread. It does no I/O or event-loop
    scheduling. close permanently rejects late callbacks. A stalled input
    becomes quiet after 150 ms rather than animating the last volume forever.
    """

    def __init__(self, sample_rate=16000, clock=time.monotonic):
        self.meter = PCMEnvelope(sample_rate)
        self.clock = clock
        self.lock = threading.Lock()
        self.pending = deque(maxlen=4)
        self.ready = False
        self.closed = False
        self.changed = True
        self.last_pcm = None

    def push(self, pcm, *, not_before=None):
        with self.lock:
            if self.closed or not len(pcm):
                return
            if not self.ready:
                self.meter.reset()
                self.ready = self.changed = True
            now = self.clock()
            self.last_pcm = max(now, not_before or now)
            due = max(now, not_before or now)
            for value in self.meter.push(pcm):
                self.pending.append((due, value))

    def take(self):
        with self.lock:
            now = self.clock()
            if self.ready and self.last_pcm is not None and now - self.last_pcm > 0.15:
                self.ready = False
                self.changed = True
                self.pending.clear()
                self.meter.reset()
            values = []
            while self.pending and self.pending[0][0] <= now:
                values.append(self.pending.popleft()[1])
            changed, self.changed = self.changed, False
            return self.ready, values, changed

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self.ready = False
            self.pending.clear()
            self.meter.reset()
            self.changed = True

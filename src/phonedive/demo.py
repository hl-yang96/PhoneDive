"""Deterministic in-memory device. No model weights, API or Android required."""

import time

from PIL import Image, ImageDraw

from .runtime import Loop


class Fixture:
    error = None

    def __init__(self, interrupt=False):
        self.page = 0
        self.interrupt = interrupt
        self.actions = []

    def check(self):
        pass

    def png(self):
        im = Image.new("RGB", (360, 720), "white")
        draw = ImageDraw.Draw(im)
        draw.rectangle((10, 80, 350, 145), fill=["navy", "teal", "purple"][self.page])
        draw.text(
            (30, 100), ["Library", "Android IMS", "Details"][self.page], fill="white"
        )
        return im

    def latest(self):
        return self.page, time.monotonic(), self.png()

    def wait(self, n, timeout):
        time.sleep(0.02)

    def send(self, op, arg, size):
        if (self.page, op) not in [(0, "D"), (1, "T")]:
            raise RuntimeError("unexpected dispatch")
        self.actions.append(op)
        self.page += 1

    def decide(self, im, task, history):
        op = {
            (0, 0, 128): ("D", ""),
            (0, 128, 128): ("T", (70, 110)),
            (128, 0, 128): ("F", "Details visible"),
        }[im.getpixel((40, 90))]
        if self.interrupt and op[0] == "T":
            self.page = 2
        return op, 0, 0


def demo(trace, interrupt):
    fixture = Fixture(interrupt)
    result = Loop(fixture, fixture, fixture, trace, True).run("Find Android IMS", 5)
    if fixture.actions != (["D"] if interrupt else ["D", "T"]):
        raise RuntimeError("unexpected actions")
    return result

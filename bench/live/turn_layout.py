"""Scale both private recordings uniformly, including landscape devices."""

from PIL import Image, ImageOps


def layout(size):
    w, h = size
    if w <= 0 or h <= 0:
        raise ValueError("invalid recording dimensions")
    if w > h:
        pane_width = 924
        pane_height = round(pane_width * h / w)
        # Summary cards still need space for their labels.
        return (1920, max(900, (pane_height + 200 + 1) // 2 * 2)), [
            (24, 101, pane_width, pane_height),
            (972, 101, pane_width, pane_height),
        ]
    return (880, 1040), [(24, 101, 396, 880), (450, 101, 396, 880)]


def fit(image, box):
    return ImageOps.pad(image, box, method=Image.Resampling.LANCZOS, color="#101b2b")
